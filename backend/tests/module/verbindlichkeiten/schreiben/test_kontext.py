# SPDX-License-Identifier: AGPL-3.0-or-later
"""Platzhalter der Schreiben (Fachkonzept Kap. 9, Entscheidungen vom 06.12.2026).

Alle Namen und Anschriften sind erfunden.
"""

from datetime import date

import pytest

from app.kern.dokumente import Postanschrift
from app.module.verbindlichkeiten.domain import EingabeUngueltigError
from app.module.verbindlichkeiten.schreiben import (
    SCHREIBEN,
    V06_HINWEIS,
    Aktenangaben,
    kontext,
    schreibenart,
)

AKTE = Aktenangaben(glaeubiger="Muster Inkasso GmbH", zeichen="AZ-7")
ABSENDER = Postanschrift("Erika Beispiel", ("Testweg 1",), "12345", "Beispielstadt")
EMPFAENGER = Postanschrift("Muster Inkasso GmbH", ("Postfach 1",), "54321", "Musterort")
HEUTE = date(2026, 12, 8)


def baue(nummer: str, felder: dict[str, str | bool] | None = None, **weitere: object):
    return kontext(
        schreibenart(nummer),
        akte=weitere.get("akte", AKTE),  # type: ignore[arg-type]
        absender=weitere.get("absender", ABSENDER),  # type: ignore[arg-type]
        empfaenger=EMPFAENGER,
        felder=felder or {},
        heute=HEUTE,
        bestaetigt=bool(weitere.get("bestaetigt", False)),
    )


def test_katalog_wie_kapitel_9() -> None:
    assert [(a.nummer, a.grundlage) for a in SCHREIBEN] == [
        ("V-01", None),
        ("V-02", "§ 366 Abs. 1 BGB"),
        ("V-03", "§§ 368, 371 BGB analog"),
        ("V-04", "§ 882e Abs. 3 Nr. 1 ZPO"),
        ("V-05", "Art. 15 DSGVO"),
        ("V-06", "§ 214 Abs. 1 BGB"),
    ]
    assert [a.nummer for a in SCHREIBEN if a.bestaetigung] == ["V-06"]
    for art in SCHREIBEN:
        assert art.vorlage.pfad().is_file()


def test_gemeinsame_platzhalter() -> None:
    werte = baue("V-01")
    assert werte == {
        "absender": "Erika Beispiel\nTestweg 1\n12345 Beispielstadt",
        "absender_name": "Erika Beispiel",
        "absender_einzeilig": "Erika Beispiel, Testweg 1, 12345 Beispielstadt",
        "absender_anschrift_einzeilig": "Testweg 1, 12345 Beispielstadt",
        "empfaenger": "Muster Inkasso GmbH\nPostfach 1\n54321 Musterort",
        "ort": "Beispielstadt",
        "datum": "08.12.2026",
        "glaeubiger": "Muster Inkasso GmbH",
        "zeichen": "AZ-7",
        "behaupteter_titel": False,
    }


def test_behaupteter_titel() -> None:
    akte = Aktenangaben("Muster Inkasso GmbH", "AZ-7", behaupteter_titel=True)
    assert baue("V-01", akte=akte)["behaupteter_titel"] is True


def test_ohne_aktenzeichen() -> None:
    assert baue("V-01", akte=Aktenangaben("Muster Inkasso GmbH", None))["zeichen"] == ""


def test_rate_und_datum_in_deutscher_schreibweise() -> None:
    werte = baue("V-02", {"rate": "1250.5", "beginn": "2027-01-15"})
    assert werte["rate"] == "1.250,50\u00a0€"
    assert werte["beginn"] == "15.01.2027"


@pytest.mark.parametrize("rate", ["0", "-5", "12.345", "zwölf", ""])
def test_ungueltige_rate(rate: str) -> None:
    with pytest.raises(EingabeUngueltigError, match="Rate"):
        baue("V-02", {"rate": rate, "beginn": "2027-01-15"})


def test_ungueltiges_datum() -> None:
    with pytest.raises(EingabeUngueltigError, match="kein Datum"):
        baue("V-02", {"rate": "50", "beginn": "15.01.2027"})


def test_optionale_felder_sind_leer() -> None:
    werte = baue("V-03", {"ausgleich_am": "2026-11-30"})
    assert werte["titel"] == ""
    werte = baue("V-05")
    assert (werte["geburtsdatum"], werte["fruehere_anschrift"]) == ("", "")


def test_unbekanntes_feld() -> None:
    with pytest.raises(EingabeUngueltigError, match="Unbekannte Felder"):
        baue("V-01", {"rate": "50"})


V04: dict[str, str | bool] = {
    "dr_aktenzeichen": "DR II 123/26",
    "gerichtsvollzieher": "Gerichtsvollzieherin Beispiel",
    "eintragungsanordnung_am": "2025-03-01",
    "glaeubiger": "Muster Bank AG",
}


def test_v04_braucht_einen_nachweis() -> None:
    """Merkblätter der Gerichte: Nachweis der vollständigen Befriedigung beifügen."""
    felder = V04
    with pytest.raises(EingabeUngueltigError, match="Mindestens eine Angabe"):
        baue("V-04", felder)
    werte = baue("V-04", {**felder, "nachweis_titel": True})
    assert (werte["nachweis_quittung"], werte["nachweis_titel"]) == (False, True)
    assert werte["glaeubiger"] == "Muster Bank AG"
    assert werte["eintragungsanordnung_am"] == "01.03.2025"


def test_v04_geburtsdatum_freiwillig() -> None:
    """Hilft dem Gericht bei der Zuordnung (Vorgabe vom 08.12.2026); ohne Angabe leer."""
    mit_nachweis = {**V04, "nachweis_quittung": True}
    assert baue("V-04", mit_nachweis)["geburtsdatum"] == ""
    assert baue("V-04", {**mit_nachweis, "geburtsdatum": "1980-05-17"})["geburtsdatum"] == (
        "17.05.1980"
    )
    with pytest.raises(EingabeUngueltigError, match="Geburtsdatum: kein Datum"):
        baue("V-04", {**mit_nachweis, "geburtsdatum": "17.05.1980"})


def test_v04_pflichtfelder() -> None:
    with pytest.raises(EingabeUngueltigError, match="DR-Aktenzeichen"):
        baue("V-04", {"nachweis_titel": True})


def test_ja_nein_ist_kein_text() -> None:
    with pytest.raises(EingabeUngueltigError, match="ja oder nein"):
        baue("V-04", {**V04, "nachweis_titel": "ja"})
    with pytest.raises(EingabeUngueltigError, match="Text"):
        baue("V-02", {"rate": True, "beginn": "2027-01-15"})


def test_v06_nur_nach_bestaetigung() -> None:
    """Kap. 9: V-06 wird nur nach ausdrücklicher Bestätigung erzeugt."""
    with pytest.raises(EingabeUngueltigError, match="Bestätigung"):
        baue("V-06")
    assert baue("V-06", bestaetigt=True)["hinweis"] == V06_HINWEIS


def test_hinweis_im_wortlaut() -> None:
    """Wortlaut der Entscheidung vom 06.12.2026, unverändert."""
    assert V06_HINWEIS == (
        "Dieses Schreiben ist ein Entwurf. Ob eine Forderung verjährt ist, hängt von Umständen "
        "ab, die das Programm nur so weit kennt, wie Sie sie erfasst haben, zum Beispiel "
        "Zahlungen, Anerkenntnisse, Verhandlungen oder Vollstreckungsmaßnahmen. Das Programm "
        "ersetzt keine Rechtsberatung. Lassen Sie den Entwurf vor dem Versand prüfen: von einer "
        "Schuldnerberatungsstelle – Verbraucherzentralen, Wohlfahrtsverbände und viele Städte "
        "und Kreise beraten in der Regel kostenlos – oder von einer Rechtsanwältin oder einem "
        "Rechtsanwalt; bei geringem Einkommen können Sie beim Amtsgericht Beratungshilfe "
        "beantragen."
    )


@pytest.mark.parametrize(
    ("absender", "meldung"),
    [
        (Postanschrift("", ("Testweg 1",), "12345", "Beispielstadt"), "Name fehlt"),
        (Postanschrift("Erika Beispiel", ("Testweg 1",), "12345", ""), "Ort fehlt"),
        (Postanschrift("Erika\nBeispiel", (), "12345", "Ort"), "Steuerzeichen"),
        (Postanschrift("Erika Beispiel", ("x" * 301,), "12345", "Ort"), "300 Zeichen"),
    ],
)
def test_ungueltiger_absender(absender: Postanschrift, meldung: str) -> None:
    with pytest.raises(EingabeUngueltigError, match=meldung):
        baue("V-01", absender=absender)


def test_leere_zeilen_fallen_weg() -> None:
    absender = Postanschrift(" Erika Beispiel ", ("", "Testweg 1", "  "), "12345", "Ort")
    assert baue("V-01", absender=absender)["absender"] == "Erika Beispiel\nTestweg 1\n12345 Ort"
