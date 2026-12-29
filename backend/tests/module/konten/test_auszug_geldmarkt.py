# SPDX-License-Identifier: AGPL-3.0-or-later
"""Vorlage „Revolut“ für Geldmarktfonds lesen (Fachkonzept Kap. 8, E-84). Alle Zeilen sind
erfunden."""

from datetime import date
from decimal import Decimal

import pytest

from app.kern.import_ import ImportUngueltigError, Kontokennung
from app.module.konten.auszug.datei import Auslassungsgrund, Auszugsdatei, Einordnung
from app.module.konten.auszug.geldmarkt import VORLAGE, ereignisse_von, wiederangelegt
from app.module.konten.auszug.vorlagen import beginn, erkenne_format, vorlage_von
from app.module.konten.db import Auszugsformat, Kontotyp
from tests.exceldatei import Roh, aufgeteilt, tabelle
from tests.module.konten.geldmarktdatei import (
    ANDERE_ISIN,
    ISIN,
    Fondsbau,
    beispiel,
    in_spalte_a,
    ohne_anfuehrungszeichen_am_datum,
)

D = Decimal


def lies(daten: bytes) -> Auszugsdatei:
    return VORLAGE.lies(daten)


def betraege(datei: Auszugsdatei) -> list[Decimal]:
    return [z.angaben.betrag for z in datei.zeilen]


def grund(datei: Auszugsdatei) -> dict[tuple[Auslassungsgrund, str | None], int]:
    return {(u.grund, u.name): u.zeilen for u in datei.uebergangen}


def test_beispiel() -> None:
    datei = lies(beispiel().daten())
    assert (datei.fehler, datei.luecken, datei.format) == (
        (),
        (),
        Auszugsformat.REVOLUT_GELDMARKT,
    )
    assert betraege(datei) == [D("100"), D("0.02"), D("0.03"), D("0.02"), D("-40"), D("-0.02")]
    assert [z.einordnung for z in datei.zeilen] == [
        Einordnung.UMSCHICHTUNG,
        *[Einordnung.ZINS] * 3,
        *[Einordnung.UMSCHICHTUNG] * 2,
    ]
    zinsen = [z.angaben for z in datei.zeilen if z.einordnung is Einordnung.ZINS]
    gebuehren = [a.gebuehr or D(0) for a in zinsen]
    assert gebuehren == [D("0.0012")] * 3
    assert sum(gebuehren, D(0)) == D("0.0036")
    # Brutto ist der gebuchte Betrag und die Gebühr, wie bei jeder Vorlage.
    assert sum((a.betrag + (a.gebuehr or 0) for a in zinsen), D(0)) == D("0.0736")
    assert sum(betraege(datei), D(0)) == D("60.05")
    assert grund(datei) == {(Auslassungsgrund.WIEDERANLAGE, None): 1}
    assert {z.konto for z in datei.zeilen} == {
        Kontokennung(
            waehrung="EUR", vorlage="revolut_geldmarkt", produkt="Geldmarktfonds", nummer=ISIN
        )
    }
    assert [z.tag for z in datei.zeilen[:2]] == [date(2025, 3, 3), date(2025, 3, 4)]
    assert not datei.salden


@pytest.mark.parametrize("waehrung", ["EUR", "USD"])
def test_vorlage_an_beiden_spaltensaetzen_erkannt(waehrung: str) -> None:
    bau = beispiel(waehrung)
    for daten in (bau.daten(), b"\xef\xbb\xbf" + bau.daten(), bau.excel()):
        assert erkenne_format(daten) is Auszugsformat.REVOLUT_GELDMARKT
        datei = lies(daten)
        assert {z.konto.waehrung for z in datei.zeilen} == {waehrung}
        # „Value, EUR“ und „FX Rate“ sind im Testauszug falsch und werden nicht verwendet.
        assert sum(betraege(datei), D(0)) == D("60.05")


@pytest.mark.parametrize(
    "kopf",
    [
        "Date,Description,Price per share,Quantity of shares",
        'Date,Description,"Value, XYZ","Value, EUR",FX Rate,Price per share,Quantity of shares',
        'Date,Description,"Value, USD",Price per share,Quantity of shares',
        'Date,Description,"Value, EUR",FX Rate,Price per share,Quantity of shares',
    ],
)
def test_andere_spalten_sind_keine_vorlage(kopf: str) -> None:
    assert erkenne_format(f"{kopf}\n".encode()) is Auszugsformat.CSV


@pytest.mark.parametrize("waehrung", ["EUR", "USD"])
def test_csv_und_excel_haben_dieselben_merkmale(waehrung: str) -> None:
    bau = beispiel(waehrung)
    ohne = "\n".join(ohne_anfuehrungszeichen_am_datum(bau.daten())).encode()
    erwartet = lies(bau.daten())
    # Steht jede Spalte für sich, sind die Zahlen als Text erhalten geblieben.
    for daten in (ohne, bau.excel(), aufgeteilt(bau.daten())):
        gelesen = lies(daten)
        assert gelesen.fehler == ()
        assert gelesen.zeilen == erwartet.zeilen
        assert gelesen.uebergangen == erwartet.uebergangen


@pytest.mark.parametrize(
    ("wert", "betrag"),
    [("1.600", "1600"), ("1.600,50", "1600.50"), ("12.345.678,9", "12345678.90"), ("7", "7")],
)
def test_deutsche_zahlen(wert: str, betrag: str) -> None:
    bau = Fondsbau().roh(f"BUY EUR Class R {ISIN}", wert, "1.00", wert)
    for daten in (bau.daten(), bau.excel()):
        assert betraege(lies(daten)) == [D(betrag)]


@pytest.mark.parametrize("wert", ["1.6", "1,234.50", "1.23.456", "1600.00", "abc", "", "1,00001"])
def test_andere_zahlen_sind_ein_fehler(wert: str) -> None:
    datei = lies(Fondsbau().roh(f"BUY EUR Class R {ISIN}", wert, "1.00", "1").daten())
    assert datei.zeilen == ()
    [fehler] = datei.fehler
    assert fehler.nummer == 2
    assert "Value, EUR" in fehler.fehler


@pytest.mark.parametrize(
    ("wert", "preis", "menge", "was"),
    [
        ("100,00", "1.01", "99,01", "Price per share"),
        ("100,00", "1.00", "99,00", "Quantity of shares"),
        ("100,00", "", "100,00", "Price per share"),
        ("100,00", "1.00", "", "Quantity of shares"),
        ("100,00", "1,00", "100,00", "Price per share"),
        ("-100,00", "1.00", "100,00", "Value, EUR"),
    ],
)
def test_preis_und_menge_muessen_passen(wert: str, preis: str, menge: str, was: str) -> None:
    [fehler] = lies(Fondsbau().roh(f"BUY EUR Class R {ISIN}", wert, preis, menge).daten()).fehler
    assert was in fehler.fehler


@pytest.mark.parametrize("preis", ["1", "1.0", "1.00", "1.0000"])
def test_anteilspreis_eins_in_jeder_schreibweise(preis: str) -> None:
    datei = lies(Fondsbau().roh(f"SELL EUR Class R {ISIN}", "-5", preis, "5").daten())
    assert (datei.fehler, betraege(datei)) == ((), [D(-5)])


def test_zins_und_gebuehr_gehoeren_ueber_den_tag_zusammen() -> None:
    bau = Fondsbau().am("2025-03-04 23:59:50").zins("0.0212", abstand=1)
    bau.am("2025-03-05 02:00:00").zins("0.0312", abstand=0)
    datei = lies(bau.daten())
    assert [(z.tag.day, z.angaben.betrag) for z in datei.zeilen] == [(4, D("0.02")), (5, D("0.03"))]
    # Um Mitternacht gehört beides zu verschiedenen Tagen, und keiner ergibt einen ganzen Cent.
    getrennt = lies(Fondsbau().am("2025-03-04 23:59:59").zins("0.0212", abstand=1).daten())
    assert (getrennt.zeilen, [f.nummer for f in getrennt.fehler]) == ((), [2, 3])


def test_mehrere_ertraege_an_einem_tag() -> None:
    bau = Fondsbau().zins("0.0212").zins("0.0312")
    [zeile] = lies(bau.daten()).zeilen
    assert (zeile.angaben.betrag, zeile.angaben.gebuehr) == (D("0.05"), D("0.0024"))


def test_kein_ganzer_cent_ist_ein_fehler_mit_zeile() -> None:
    datei = lies(Fondsbau().kauf("1.00").tag_spaeter().zins("0.0215").daten())
    assert betraege(datei) == [D(1)]
    # Beide Zeilen des Tages sind nicht zu gebrauchen, die Gebühr steht oben.
    assert [f.nummer for f in datei.fehler] == [2, 3]
    assert all("04.03.2025" in f.fehler for f in datei.fehler)


def test_tag_ohne_ergebnis_ist_kein_umsatz() -> None:
    datei = lies(Fondsbau().kauf("1.00").tag_spaeter().zins("0.0012").daten())
    assert betraege(datei) == [D(1)]
    assert grund(datei) == {(Auslassungsgrund.OHNE_BETRAG, None): 1}


def test_unlesbare_gebuehr_sperrt_den_ganzen_tag() -> None:
    bau = Fondsbau().zeile(f"Return PAID EUR Class R {ISIN}", "0.02")
    bau.roh(f"Service Fee Charged EUR Class R {ISIN}", "kaputt")
    datei = lies(bau.daten())
    assert datei.zeilen == ()
    assert [f.nummer for f in datei.fehler] == [2, 3]


# --- Wiederanlage -------------------------------------------------------------------------------


def test_wiederanlage_erst_nach_tagen() -> None:
    bau = Fondsbau().zins("0.0512").reinvestiert("0.05").tag_spaeter(4).kauf("0.05")
    datei = lies(bau.daten())
    assert betraege(datei) == [D("0.05")]
    assert grund(datei) == {(Auslassungsgrund.WIEDERANLAGE, None): 1}


def test_wiederanlage_in_derselben_sekunde() -> None:
    bau = Fondsbau().zins("0.0512").am("2025-03-05").kauf("0.05")
    bau.am("2025-03-05").reinvestiert("0.05")
    assert betraege(lies(bau.daten())) == [D("0.05")]


def test_wiederanlage_die_ausgezahlt_wurde() -> None:
    bau = Fondsbau().zins("0.0512").reinvestiert("0.05").tag_spaeter().ausgezahlt("0.05")
    datei = lies(bau.kauf("0.05").daten())
    # Die Auszahlung verbraucht die Wiederanlage; der Kauf danach ist ein gewöhnlicher Zugang.
    assert betraege(datei) == [D("0.05"), D("-0.05"), D("0.05")]
    assert grund(datei) == {}


def test_zwei_gleich_hohe_kaeufe() -> None:
    bau = Fondsbau().zins("0.0512").reinvestiert("0.05").kauf("0.05").kauf("0.05")
    datei = lies(bau.daten())
    assert betraege(datei) == [D("0.05"), D("0.05")]
    assert datei.zeilen[1].einordnung is Einordnung.UMSCHICHTUNG
    # Auch zwei Käufe in derselben Sekunde sind zwei Umsätze mit eigenem Merkmal.
    doppelt = Fondsbau().kauf("10.00").am("2025-03-03").kauf("10.00")
    assert len({z.angaben.merkmal for z in lies(doppelt.daten()).zeilen}) == 2


def test_kauf_vor_der_wiederanlage_ist_ein_zugang() -> None:
    datei = lies(Fondsbau().kauf("0.05").reinvestiert("0.05").daten())
    assert betraege(datei) == [D("0.05")]
    assert grund(datei) == {}


def test_offene_wiederanlage_steht_in_der_datei() -> None:
    datei = lies(Fondsbau().zins("0.0512").reinvestiert("0.05").daten())
    assert datei.fonds is not None
    alle = datei.fonds.ereignisse
    assert len(alle) == 3
    assert wiederangelegt(alle) == frozenset()


# --- Texte und ISIN -----------------------------------------------------------------------------


def test_unbekanntes_wird_mit_art_und_anzahl_genannt() -> None:
    bau = Fondsbau().kauf("5.00").zeile("Fund  merger", "1.00").zeile("Fund merger", "2.00")
    datei = lies(bau.daten())
    assert betraege(datei) == [D(5)]
    assert grund(datei) == {(Auslassungsgrund.UNBEKANNTER_TEXT, "Fund merger"): 2}


def test_je_datei_ein_fonds() -> None:
    eins, zwei = Fondsbau().kauf("5.00"), Fondsbau(isin=ANDERE_ISIN).kauf("5.00")
    eins.zeilen += zwei.zeilen
    with pytest.raises(ImportUngueltigError, match="mehrere Fonds"):
        lies(eins.daten())


def test_ohne_isin() -> None:
    with pytest.raises(ImportUngueltigError, match="ISIN"):
        lies(Fondsbau().zeile("Return PAID", "0.02").daten())
    with pytest.raises(ImportUngueltigError, match="ISIN"):
        lies(Fondsbau().zeile("Etwas anderes", "0.02").daten())


def test_texte_ohne_isin_zaehlen_zum_fonds_der_datei() -> None:
    bau = Fondsbau().kauf("5.00").zeile("Return PAID", "0.02")
    assert betraege(lies(bau.daten())) == [D(5), D("0.02")]


def test_andere_waehrung_im_text_ist_ein_fehler() -> None:
    bau = Fondsbau().kauf("5.00").roh(f"BUY USD Class R {ISIN}", "5,00", "1.00", "5,00")
    [fehler] = lies(bau.daten()).fehler
    assert "Währung" in fehler.fehler


@pytest.mark.parametrize(
    "datum", ["3.3.2025, 09:00:00", "2025-03-03 09:00:00", "31.02.2025, 09:00:00", ""]
)
def test_unlesbares_datum(datum: str) -> None:
    bau = Fondsbau().kauf("5.00").kauf("6.00")
    bau.zeilen[0][0] = datum
    datei = lies(bau.daten())
    assert betraege(datei) == [D(6)]
    assert [f.nummer for f in datei.fehler] == [3]


def test_tag_in_der_zukunft() -> None:
    [fehler] = lies(Fondsbau().am("2999-01-01").kauf("5.00").daten()).fehler
    assert "Zukunft" in fehler.fehler


def test_aufgeteilte_excel_datei_mit_falschen_zahlen() -> None:
    """„1.600“ wird in einem Excel mit Dezimalpunkt zu 1,6. Der andere Text verrät es."""

    bau = Fondsbau().kauf("5.00")
    text = f"BUY EUR Class R {ISIN}"
    daten = tabelle(
        bau.kopf,
        ["04.03.2025, 09:00:00", text, Roh("1.6"), Roh("1"), Roh("1.6")],
        ["03.03.2025, 09:00:00", text, "5,00", Roh("1"), "5,00"],
    )
    datei = lies(daten)
    assert betraege(datei) == [D(5)]
    assert [f.nummer for f in datei.fehler] == [2]


# --- Merkmale -----------------------------------------------------------------------------------


def test_merkmal_nennt_seine_ereignisse() -> None:
    datei = lies(beispiel().daten())
    for zeile in datei.zeilen:
        merkmal = zeile.angaben.merkmal
        assert merkmal is not None
        assert vorlage_von(merkmal) is Auszugsformat.REVOLUT_GELDMARKT
        zeitpunkt = beginn(merkmal)
        assert zeitpunkt is not None
        assert zeitpunkt.date() == zeile.angaben.begonnen_am == zeile.tag
        ereignisse = ereignisse_von(merkmal)
        assert len(ereignisse) == (2 if zeile.einordnung is Einordnung.ZINS else 1)
        assert sum((e.betrag for e in ereignisse), D(0)) == zeile.angaben.betrag
    assert ereignisse_von('["revolut","Giro","EUR","2025-03-03 09:00:00",1]') == ()


def test_neues_konto_ist_ein_geldmarktfonds() -> None:
    [konto] = {z.konto for z in lies(beispiel("USD").daten()).zeilen}
    assert VORLAGE.kontoart(konto) is Kontotyp.GELDMARKTFONDS


def test_leere_datei() -> None:
    with pytest.raises(ImportUngueltigError, match="keine Zeilen"):
        lies(in_spalte_a(Fondsbau().daten()))
