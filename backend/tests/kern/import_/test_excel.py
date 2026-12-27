# SPDX-License-Identifier: AGPL-3.0-or-later
"""Excel-Dateien lesen (Fachkonzept Kap. 8, 11.1, 12; E-79). Alle Zeilen sind erfunden."""

import subprocess
import sys
import time
import zlib
from collections.abc import Callable
from dataclasses import replace
from pathlib import Path

import pytest

from app.kern.import_ import (
    CsvProfil,
    ImportUngueltigError,
    Tabellenzeile,
    excel,
    excelprozess,
    lies_blaetter,
    lies_csv,
    lies_tabelle,
    lies_vorlagentabelle,
    oeffne,
    pruefe_schreibweise,
)
from app.kern.import_.excel import Excelgrenzen, ExcelNichtLesbarError, Lesefehler
from tests.exceldatei import (
    ALT,
    MIT_PASSWORT,
    Blatt,
    Roh,
    Zelle,
    aufgeteilt,
    falsch_gelesen,
    mappe,
    nicht_aufgeteilt,
    packe,
    tabelle,
    teile_der_mappe,
)
from tests.kern.import_.test_csv import CSV, PROFIL

KOPF = ("Tag", "Text", "Zahl", "Gebühr")
VORLAGE = "\n".join((",".join(KOPF), "2025-03-03,Müller,1.5,0", "2025-03-04,Bär,2,0.25")).encode()


def lies(daten: bytes, blatt: int | None = None) -> list[Tabellenzeile]:
    return lies_vorlagentabelle(
        oeffne(daten, blatt), kopf=KOPF, bank="Musterbank", zeilen_hoechstens=10
    )


def werte(zeilen: list[Tabellenzeile]) -> list[tuple[int, str, str, str, str]]:
    return [
        (
            z.nummer,
            z.datum("Tag", "%Y-%m-%d"),
            z.text("Text"),
            z.zahl("Zahl", stellen=8),
            z.zahl("Gebühr", stellen=4),
        )
        for z in zeilen
    ]


def eine(zelle: Zelle) -> Tabellenzeile:
    """Eine Zeile mit der Zelle in der Spalte „Wert“."""
    _, [zeile] = lies_tabelle(
        tabelle(("Nr", "Wert"), ("a", zelle)), kodierung="utf-8", trennzeichen=","
    )
    return zeile


def grund(lesen: Callable[[], object]) -> str:
    with pytest.raises(ImportUngueltigError) as fehler:
        lesen()
    return str(fehler.value)


# --- Die zwei Fälle -----------------------------------------------------------------------------


ERWARTET = [(2, "2025-03-03", "Müller", "1.5", "0"), (3, "2025-03-04", "Bär", "2", "0.25")]


def test_csv_und_beide_faelle_ergeben_dieselbe_tabelle() -> None:
    def wandle(spalte: str, text: str) -> Zelle:
        return Roh(text) if spalte in ("Zahl", "Gebühr") else text

    for daten in (VORLAGE, nicht_aufgeteilt(VORLAGE), aufgeteilt(VORLAGE, wandle=wandle)):
        assert werte(lies(daten)) == ERWARTET


def test_nicht_aufgeteilt_mit_anfuehrungszeichen_und_dem_trennzeichen_von_excel() -> None:
    """Excel teilt am Semikolon; ein Komma in Anführungszeichen bleibt eins."""
    zeile = '2025-03-03,"Müller; Söhne, Erben",1.5,0'
    datei = nicht_aufgeteilt(f"{','.join(KOPF)}\n{zeile}\n".encode())
    assert werte(lies(datei)) == [(2, "2025-03-03", "Müller; Söhne, Erben", "1.5", "0")]


def test_nicht_aufgeteilt_mit_semikolon_und_geteilt_am_komma() -> None:
    """Englisches Excel öffnet eine deutsche CSV: Teile ohne Text sind nicht wiederherzustellen."""
    zeilen = [
        ["Buchungstag;Valuta;Empfänger;IBAN;Verwendungszweck;Betrag"],
        ["03.02.2025;03.02.2025;Muster", " Maier;;Rate;-150"],
    ]
    [umsatz] = lies_csv(tabelle(*zeilen), PROFIL)
    assert umsatz.gegen_name == "Muster, Maier"
    zeilen.append(["04.02.2025;04.02.2025;Muster;;Rate;-150", Roh("5")])  # type: ignore[list-item]
    assert grund(lambda: lies_csv(tabelle(*zeilen), PROFIL)).startswith("Zeile 3: ")


def test_verlorene_anfuehrungszeichen_fallen_an_der_spaltenzahl_auf() -> None:
    daten = tabelle((",".join(KOPF),), ("Müller, Söhne,x,1.5,0",))
    [zeile] = lies(daten)
    assert zeile.ueberzaehlig


def test_nummer_ist_die_zeile_in_der_datei() -> None:
    zeilen = (KOPF, ("2025-03-03", "Eins", "1", "0"), ("2025-03-04", "Zwei", "2", "0"))
    getrennt = mappe(Blatt(zeilen, nummern=(2, 5, 9)))
    assert [z.nummer for z in lies(getrennt)] == [5, 9]
    zusammen = mappe(Blatt([[",".join(z)] for z in zeilen], nummern=(2, 5, 9)))
    assert [z.nummer for z in lies(zusammen)] == [5, 9]


def test_kopfzeilen_ueberspringen_und_profil() -> None:
    profil = replace(PROFIL, kopfzeilen_ueberspringen=2)
    csv = f"Konto;Muster\n\n{CSV}".encode()
    erwartet = lies_csv(CSV.encode(), PROFIL)
    geteilt = mappe(Blatt([["Konto", "Muster"], [], *(z.split(";") for z in CSV.splitlines())]))
    assert lies_csv(csv, profil) == erwartet
    assert lies_csv(nicht_aufgeteilt(csv, trennzeichen=","), replace(profil)) != []
    assert lies_csv(geteilt, profil) == erwartet


def test_deutsche_schreibweise_mit_umgewandelten_zellen() -> None:
    def wandle(spalte: str, text: str) -> Zelle:
        if spalte in ("Buchungstag", "Valuta"):
            return Roh({"03": "45691", "04": "45692", "05": "45693"}[text[:2]], "dd/mm/yyyy")
        return (
            Roh(text.replace(".", "").replace(",", "."), "#,##0.00") if spalte == "Betrag" else text
        )

    assert lies_csv(aufgeteilt(CSV.encode(), trennzeichen=";", wandle=wandle), PROFIL) == lies_csv(
        CSV.encode(), PROFIL
    )


def test_fehler_bei_csv_mit_profil_nennt_zeile_und_spalte() -> None:
    daten = aufgeteilt(
        CSV.encode(),
        trennzeichen=";",
        wandle=lambda spalte, text: Roh("4711") if spalte == "Verwendungszweck" else text,
    )
    meldung = grund(lambda: lies_csv(daten, PROFIL))
    assert meldung.startswith("Zeile 2: Spalte „Verwendungszweck“: ")
    assert "4711" not in meldung


# --- Zellen -------------------------------------------------------------------------------------


def test_text_gilt_woertlich() -> None:
    for text in ("007", " 1,50 ", "1.234,56", "2025-03-03", "=1+1", "MAR1"):
        assert eine(text).text("Wert") == text.strip()
        assert eine(text).zahl("Wert", stellen=4) == text.strip()
        assert not eine(text).umgewandelt("Wert")
    assert eine(Roh("innen", typ="inlineStr")).text("Wert") == "innen"
    assert eine("a_x000D__x005F_x0041_").text("Wert") == "a\r_x0041_"


@pytest.mark.parametrize(
    ("zelle", "text"),
    [
        (Roh("12.5"), "12,5"),
        (Roh("1234.5600000000001", "#,##0.00"), "1234,56"),
        (Roh("-0.1", "0.00"), "-0,1"),
        (Roh("12.34", '#,##0.00\\ "€"'), "12,34"),
        (Roh("1E-8"), "0,00000001"),
    ],
)
def test_zahl_in_der_schreibweise_des_profils(zelle: Roh, text: str) -> None:
    zeile = eine(zelle)
    assert zeile.zahl("Wert", stellen=8, dezimaltrennzeichen=",") == text
    assert zeile.umgewandelt("Wert")


@pytest.mark.parametrize(
    "zelle",
    [
        Roh("1.123456789"),  # mehr als acht Nachkommastellen
        Roh("123456789.12345678"),  # mehr als 15 geltende Stellen
        Roh("1234", "#,##0"),  # vielleicht „1.234“
        Roh("1234", "#,##0;[Red]-#,##0"),
        Roh("0.05", "0%"),
        Roh("100000", "0.00E+00"),
        Roh("0.5", "# ?/?"),
        Roh("45717", "d-mmm"),  # „1.5“ in deutschem Excel
        Roh("3", formel="1+2"),
        Roh("5", typ="str", formel="A1"),
        Roh("1", typ="b"),
        Roh("#N/A", typ="e"),
        Roh("keine Zahl"),
    ],
)
def test_ohne_eindeutigen_wert_ist_die_zelle_ein_fehler(zelle: Roh) -> None:
    zeile = eine(zelle)
    meldung = grund(lambda: zeile.zahl("Wert", stellen=8))
    assert meldung.startswith("Spalte „Wert“: ")
    assert zelle.wert not in meldung
    grund(lambda: zeile.text("Wert"))
    grund(lambda: zeile.datum("Wert", "%H:%M"))
    assert zeile.text("Nr") == "a"  # Andere Spalten stören nicht.


@pytest.mark.parametrize(
    ("neben", "rohwert", "geht"),
    [
        ("-1.234,56", "1.5", False),  # „1.500“ im englischen Excel
        ("-1.234,56", "2", False),
        ("-1.234,56", "1500", True),
        ("-1.234,56", "0", True),
        ("Miete", "1.5", True),
        ("1.234", "1.5", True),
    ],
)
def test_excel_mit_anderer_schreibweise(neben: str, rohwert: str, *, geht: bool) -> None:
    zeilen = lies_tabelle(
        tabelle(["A", "B", "C"], [Roh(rohwert), None, "1,5"], [Roh("7000"), neben]),
        kodierung="utf-8",
        trennzeichen=";",
    )[1]
    erste, zweite = pruefe_schreibweise(zeilen, ["A", "B", None], ",")
    assert zweite.zahl("A", stellen=4) == "7000"
    if geht:
        assert erste.zahl("A", stellen=4) == rohwert
    else:
        assert grund(lambda: erste.zahl("A", stellen=4)).startswith("Spalte „A“: ")


def test_formel_hat_ihre_eigene_meldung() -> None:
    assert "Formel" in grund(lambda: eine(Roh("3", formel="1+2")).text("Wert"))


def test_zahl_oder_datum_in_einer_textspalte() -> None:
    for zelle in (Roh("7"), Roh("45717", "yyyy-mm-dd")):
        grund(lambda z=zelle: eine(z).text("Wert"))
    grund(lambda: eine(Roh("20250303")).datum("Wert", "%Y%m%d"))


@pytest.mark.parametrize(
    ("rohwert", "zahlenformat", "schreibweise", "text"),
    [
        ("45719", "yyyy-mm-dd", "%Y-%m-%d", "2025-03-03"),
        ("45719", "dd/mm/yyyy", "%d.%m.%Y", "03.03.2025"),
        ("45719", "m/d/yy", "%d.%m.%y", "03.03.25"),
        ("45719.385416666664", "m/d/yy h:mm", "%Y-%m-%d %H:%M:%S", "2025-03-03 09:15:00"),
        ("45719.427430555559", "m/d/yy h:mm", "%Y-%m-%d %H:%M:%S", "2025-03-03 10:15:30"),
        ("45729", "m/d/yy", "%d/%m/%Y", "13/03/2025"),
        ("45719", "m/d/yy", "%d/%m/%Y", "03/03/2025"),  # Tag und Monat sind gleich.
        ("61", "[$-407]d. mmmm yyyy", "%Y-%m-%d", "1900-03-01"),
    ],
)
def test_datum_in_der_erwarteten_schreibweise(
    rohwert: str, zahlenformat: str, schreibweise: str, text: str
) -> None:
    assert eine(Roh(rohwert, zahlenformat)).datum("Wert", schreibweise) == text


@pytest.mark.parametrize(
    ("rohwert", "schreibweise"),
    [
        ("45720", "%d/%m/%Y"),  # 4. März oder 3. April
        ("45729", "%d/%m/%y"),
        ("45719.5", "%Y-%m-%d"),  # Die Uhrzeit ginge verloren.
        ("45719.38541", "%Y-%m-%d %H:%M:%S"),  # keine ganze Sekunde
        ("60", "%Y-%m-%d"),  # der 29. Februar 1900, den es nur in Excel gibt
        ("0.5", "%Y-%m-%d"),
        ("-5", "%Y-%m-%d"),
        ("99999999", "%Y-%m-%d"),
        ("1E999999999", "%Y-%m-%d"),
        ("1E99999999999999999999", "%Y-%m-%d"),
    ],
)
def test_datum_ohne_eindeutigen_wert(rohwert: str, schreibweise: str) -> None:
    zeile = eine(Roh(rohwert, "yyyy-mm-dd"))
    grund(lambda: zeile.datum("Wert", schreibweise))


def test_zeitrechnung_ab_1904() -> None:
    daten = mappe(Blatt([["Wert"], [Roh("44257", "yyyy-mm-dd")]]), ab_1904=True)
    _, [zeile] = lies_tabelle(daten, kodierung="utf-8", trennzeichen=",")
    assert zeile.datum("Wert", "%Y-%m-%d") == "2025-03-03"


# --- Blätter ------------------------------------------------------------------------------------


GUT = Blatt([KOPF, ("2025-03-03", "Müller", "1.5", "0")], "Umsätze")
ANDERES = Blatt([("Notiz",), ("Muster",)], "Notizen")


def test_das_einzige_blatt_mit_passendem_kopf() -> None:
    daten = mappe(ANDERES, GUT, Blatt([], "Leer"), replace(GUT, name="Alt", zustand="hidden"))
    assert [z.text("Text") for z in lies(daten)] == ["Müller"]
    assert [(b.nummer, b.name) for b in lies_blaetter(oeffne(daten))] == [
        (1, "Notizen"),
        (2, "Umsätze"),
    ]


def test_mehrere_passende_blaetter_fragen_nach() -> None:
    daten = mappe(GUT, replace(GUT, name="Kopie"))
    assert "Wähle das Blatt" in grund(lambda: lies(daten))
    assert len(lies(daten, 2)) == 1
    assert "Blatt" in grund(lambda: lies(daten, 3))
    csv = mappe(ANDERES, Blatt([z.split(";") for z in CSV.splitlines()], "Konto"))
    assert len(lies_csv(csv, PROFIL)) == 2
    ohne_vorgabe = grund(lambda: lies_tabelle(csv, kodierung="utf-8", trennzeichen=";"))
    assert "Wähle das Blatt" in ohne_vorgabe


def test_csv_hat_keine_blaetter() -> None:
    assert lies_blaetter(oeffne(VORLAGE)) == ()


# --- Zeichensatz --------------------------------------------------------------------------------


@pytest.mark.parametrize("zeichensatz", ["cp1252", "mac_roman"])
@pytest.mark.parametrize("fall", [nicht_aufgeteilt, aufgeteilt])
def test_falsch_gelesene_umlaute_in_kopf_und_werten(
    zeichensatz: str, fall: Callable[[bytes], bytes]
) -> None:
    text = VORLAGE.decode().replace("Bär", "Bär ÄÖÜß „Zoë“ – 5 € Łódź")
    csv = f"\ufeff{text}".encode()
    falsch = falsch_gelesen(csv.decode(), zeichensatz).encode()
    assert "Gebühr".encode() not in falsch
    zeilen = werte(lies(fall(falsch)))
    assert zeilen == werte(lies(csv))
    assert zeilen[1][2] == "Bär ÄÖÜß „Zoë“ – 5 € Łódź"


def test_richtig_gelesene_umlaute_bleiben() -> None:
    """„Spaß…“ wäre in Windows-1252 zufällig gültiges UTF-8."""
    for text in ("Bär", "Spaß…", "Spaß“", "Ärger – Übermut", "Café"):
        [zeile] = lies(tabelle(KOPF, ("2025-03-03", text, "1", "0")))
        assert zeile.text("Text") == text


@pytest.mark.parametrize("anderer", ["Bär", "B\ufffdr"])
def test_nur_zum_teil_wandelbar_ist_ein_fehler(anderer: str) -> None:
    kopf = [falsch_gelesen(k) for k in KOPF]
    daten = tabelle(kopf, ("2025-03-03", falsch_gelesen("Müller"), "1", "0"), ("", anderer, "", ""))
    assert "Umlaute" in grund(lambda: lies(daten))


# --- Dateien, die nicht gehen -------------------------------------------------------------------


def art(daten: bytes, grenzen: Excelgrenzen = excel.GRENZEN) -> Lesefehler:
    with pytest.raises(ExcelNichtLesbarError) as fehler:
        excel.lies_mappe(daten, grenzen)
    return fehler.value.art


def mit(**teile: str) -> bytes:
    """Mappe mit ersetzten Teilen; ``__`` steht für einen Schrägstrich."""
    return packe(
        teile_der_mappe(GUT) | {k.replace("__", "/") + ".xml": v for k, v in teile.items()}
    )


def test_altes_format_und_passwort() -> None:
    assert art(ALT + b"\x00" * 1000) is Lesefehler.ALTES_FORMAT
    assert art(MIT_PASSWORT) is Lesefehler.PASSWORT
    assert ".xlsx" in grund(lambda: oeffne(ALT + b"\x00" * 1000))
    assert "Passwort" in grund(lambda: oeffne(MIT_PASSWORT))


def test_makros() -> None:
    teile = teile_der_mappe(GUT)
    typ = teile["[Content_Types].xml"]
    makro = typ.replace("spreadsheetml.sheet.main", "ms-excel.sheet.macroEnabled.main")
    assert art(packe(teile | {"[Content_Types].xml": makro})) is Lesefehler.MAKROS
    assert art(packe(teile | {"xl/vbaProject.bin": b"x"})) is Lesefehler.MAKROS


def test_anderes_archiv() -> None:
    assert art(packe({"Auszug.csv": "a,b"})) is Lesefehler.KEINE_TABELLE
    teile = teile_der_mappe(GUT)
    teile["_rels/.rels"] = teile["_rels/.rels"].replace("workbook.xml", "workbook.bin")
    assert art(packe(teile)) is Lesefehler.KEINE_TABELLE
    assert art(mit(xl__workbook="<document/>")) is Lesefehler.KEINE_TABELLE


def test_leer() -> None:
    for daten in (mappe(Blatt([])), mappe(Blatt([["", " "], [None]]))):
        assert "keine Zeilen" in grund(lambda d=daten: oeffne(d))


@pytest.mark.parametrize(
    "daten",
    [
        b"PK\x03\x04",
        b"PK\x03\x04" + b"\x00\xff" * 500,
        tabelle(KOPF)[:-200],
        mit(xl__worksheets__sheet1="<worksheet><sheetData><row></sheetData></worksheet>"),
        mit(xl__worksheets__sheet1='<worksheet><row><c t="s"><v>99</v></c></row></worksheet>'),
        mit(
            xl__worksheets__sheet1='<worksheet><row r="99999999"><c><v>1</v></c></row></worksheet>'
        ),
        mit(xl__sharedStrings="kein XML"),
    ],
)
def test_beschaedigt(daten: bytes) -> None:
    assert art(daten) is Lesefehler.UNLESBAR


def test_falsche_pruefsumme() -> None:
    teile = teile_der_mappe(GUT)
    daten = bytearray(packe(teile))
    summe = zlib.crc32(teile["xl/worksheets/sheet1.xml"].encode()).to_bytes(4, "little")
    for stelle in (daten.find(summe), daten.rfind(summe)):
        daten[stelle] ^= 0xFF
    assert art(bytes(daten)) is Lesefehler.UNLESBAR


def test_keine_dokumenttypdefinition() -> None:
    """Ohne sie gibt es keine Entitäten, weder vermehrte noch solche aus anderen Dateien."""
    for typ in (
        '<!DOCTYPE x [<!ENTITY a "aaaa"><!ENTITY b "&a;&a;">]>',
        '<!DOCTYPE x [<!ENTITY a SYSTEM "file:///etc/passwd">]>',
        '<!DOCTYPE x SYSTEM "http://localhost/x.dtd">',
    ):
        teil = f"{typ}<sst><si><t>x</t></si></sst>"
        assert art(mit(xl__sharedStrings=teil)) is Lesefehler.UNLESBAR


def test_blatt_ausserhalb_der_datei() -> None:
    teile = teile_der_mappe(GUT)
    name = "xl/_rels/workbook.xml.rels"
    for ziel in ("../../../etc/passwd", "file:///etc/passwd", "/etc/passwd"):
        teile[name] = teile_der_mappe(GUT)[name].replace("worksheets/sheet1.xml", ziel)
        assert art(packe(teile)) is Lesefehler.UNLESBAR


# --- Grenzen ------------------------------------------------------------------------------------


def test_archivbombe() -> None:
    """Ein kleines Archiv, das sich auf 1 GiB entpackt."""
    start = time.monotonic()
    teile = teile_der_mappe(GUT) | {"xl/worksheets/sheet1.xml": b" " * (1024 * 1024 * 1024)}
    daten = packe(teile)
    assert len(daten) < 5 * 1024 * 1024
    gepackt = time.monotonic()
    assert art(daten) is Lesefehler.GROSS
    assert time.monotonic() - gepackt < 10, f"Packen {gepackt - start:.1f} s"


def test_ein_text_in_sehr_vielen_zellen() -> None:
    daten = tabelle(*[["x" * 30_000]] * 1_000)
    assert len(daten) < 100_000
    assert art(daten) is Lesefehler.GROSS


@pytest.mark.parametrize(
    "grenzen",
    [
        Excelgrenzen(zeilen=2),
        Excelgrenzen(spalten=3),
        Excelgrenzen(eintraege=5),
        Excelgrenzen(entpackt=1_000),
        Excelgrenzen(zeichen=20),
    ],
)
def test_jede_grenze(grenzen: Excelgrenzen) -> None:
    daten = tabelle(KOPF, *[("2025-03-03", "Müller", "1", "0")] * 2)
    assert excel.lies_mappe(daten).blaetter
    assert art(daten, grenzen) is Lesefehler.GROSS


def test_zu_viel_zeit(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    skript = tmp_path / "haengt.py"
    skript.write_text("import time\ntime.sleep(60)\n")
    monkeypatch.setattr(excel, "_SKRIPT", skript)
    assert art(tabelle(KOPF), Excelgrenzen(sekunden=1)) is Lesefehler.ZEIT


def test_abgebrochene_ausgabe(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    """Fehlt das Ende, zählt nichts davon."""
    skript = tmp_path / "bricht_ab.py"
    skript.write_text('import sys\nsys.stdin.buffer.read()\nprint(\'{"blatt": [1, "A"]}\')\n')
    monkeypatch.setattr(excel, "_SKRIPT", skript)
    assert art(tabelle(KOPF)) is Lesefehler.UNLESBAR


def test_der_prozess_kommt_nicht_an_dateien_und_umgebung(tmp_path: Path) -> None:
    skript = tmp_path / "pruefe.py"
    skript.write_text(
        "import importlib.util, os, socket, sys\n"
        f"spec = importlib.util.spec_from_file_location('p', {str(excelprozess.__file__)!r})\n"
        "p = importlib.util.module_from_spec(spec)\n"
        "spec.loader.exec_module(p)\n"
        "p.begrenze(512 * 1024 * 1024, 20)\n"
        "for versuch in (lambda: open('/etc/passwd'), socket.socket):\n"
        "    try:\n"
        "        versuch()\n"
        "    except OSError:\n"
        "        print('gesperrt')\n"
        "print('app' in sys.modules, len(os.environ))\n"
    )
    ausgabe = subprocess.run(  # noqa: S603 - fester Aufruf
        [sys.executable, "-I", str(skript)], env={}, capture_output=True, text=True, check=True
    ).stdout.split()
    assert ausgabe[:2] == ["gesperrt", "gesperrt"]
    assert ausgabe[2] == "False"


def test_profil_ohne_trennzeichen_des_excels_bei_tabulator() -> None:
    """Bei einer Datei mit Tabulator ist das Trennzeichen von Excel nicht bekannt."""
    profil = CsvProfil("Tab", "Tag", "Betrag", ("Text",), trennzeichen="\t")
    zeilen = [["Tag\tBetrag\tText"], ["03.03.2025\t-1,50\tA"], ["03.03.2025\t-1,50\tA", "B"]]
    assert len(lies_csv(tabelle(*zeilen[:2]), profil)) == 1
    assert grund(lambda: lies_csv(tabelle(*zeilen), profil)).startswith("Zeile 3: ")
