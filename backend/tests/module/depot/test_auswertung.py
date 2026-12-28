# SPDX-License-Identifier: AGPL-3.0-or-later
"""Kennzahlen, Anteile, Erträge, Ziel und Grenze (Fachkonzept Kap. 5.7 „Auswerten“, E-82).

Alle Zahlen sind erfunden und im Kopf nachgerechnet.
"""

from datetime import date
from decimal import Decimal

import pytest

from app.module.depot.auswertung import (
    Ausschuettung,
    Auswertung,
    Prozent,
    prozent,
    summiere,
    werte_aus,
    zwoelf_monate,
)
from app.module.depot.bestand import Vorgangsart, Wertpapierart
from app.module.depot.inhalt import Vorgangsdaten, Wertpapier
from tests.module.depot.hilfen_auswertung import STICHTAG, depot, papier, vorgang

KAUF, VERKAUF = Vorgangsart.KAUF, Vorgangsart.VERKAUF
AUS, EIN = Vorgangsart.AUSSCHUETTUNG, Vorgangsart.EINBUCHUNG
ANFANG = date(2024, 1, 10)
D = Decimal


def aus(angekommen: str, davor: str) -> Ausschuettung:
    return Ausschuettung(D(angekommen), D(davor))


def p(genau: str, anzeige: str) -> Prozent:
    return Prozent(D(genau), D(anzeige))


def geteilt(
    ziel: str | None = None, grenze: str | None = None
) -> tuple[Wertpapier, Wertpapier, Auswertung]:
    """Welt: 10 zu 100 = 750 € Kurswert, Einstand 600; Aktie: 5 zu 50 = 250 €, Einstand 300.

    Welt schüttet 24 € aus, 18 € kommen an; die Aktie schüttet nichts aus.
    """
    welt, aktie = papier("Welt", "75"), papier("Aktie", "50", Wertpapierart.AKTIE)
    vorgaenge = [
        vorgang(welt, KAUF, ANFANG, stueck="10", betrag="598.50", gebuehr="1.50"),
        vorgang(aktie, KAUF, ANFANG, stueck="5", betrag="300"),
        vorgang(welt, AUS, date(2026, 3, 2), betrag="24", gebuehr="0.50", steuer="5.50"),
    ]
    return (
        welt,
        aktie,
        werte_aus(depot([welt, aktie], vorgaenge, ziel=ziel, grenze=grenze), STICHTAG),
    )


# --- Zwölf Monate ---------------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("stichtag", "beginn"),
    [
        (date(2026, 6, 30), date(2025, 7, 1)),
        (date(2026, 12, 28), date(2025, 12, 29)),
        (date(2024, 2, 29), date(2023, 3, 1)),
        (date(2025, 2, 28), date(2024, 2, 29)),
    ],
)
def test_beginn_der_zwoelf_monate(stichtag: date, beginn: date) -> None:
    assert zwoelf_monate(stichtag) == beginn


def test_nur_geltende_ausschuettungen_der_zwoelf_monate() -> None:
    welt = papier("Welt", "10")
    vorgaenge = [
        vorgang(welt, KAUF, ANFANG, stueck="1", betrag="8"),
        vorgang(welt, AUS, date(2025, 6, 30), betrag="1"),
        vorgang(welt, AUS, date(2025, 7, 1), betrag="2"),
        vorgang(welt, AUS, date(2026, 6, 30), betrag="4"),
        vorgang(welt, AUS, date(2026, 7, 1), betrag="8"),
        vorgang(welt, AUS, date(2026, 6, 1), betrag="16", storniert=True),
        # Als eigener Vorgang erfasst, zählen Gebühr und Steuer nicht dazu (Nr. 2).
        vorgang(welt, Vorgangsart.STEUER, date(2026, 6, 1), steuer="1"),
        vorgang(welt, Vorgangsart.GEBUEHR, date(2026, 6, 1), gebuehr="1"),
    ]
    a = werte_aus(depot([welt], vorgaenge), STICHTAG)
    assert a.ausschuettungen == aus("6", "6")
    assert a.ausschuettungen.im_monat == aus("0.50", "0.50")
    assert a.zeilen[0].zusammen == aus("9", "9")  # Gewinn 2 plus 7 bis zum Stichtag


# --- Bestand --------------------------------------------------------------------------------------


def test_zeilen_und_summe() -> None:
    _, _, a = geteilt()
    welt, aktie = a.zeilen
    assert (welt.anteil, aktie.anteil) == (p("75", "75.0"), p("25", "25.0"))
    assert (welt.gewinn_prozent, aktie.gewinn_prozent) == (
        p("25", "25.0"),
        p("-16.66666667", "-16.7"),
    )
    assert (welt.schnitt, aktie.schnitt) == (D(60), D(60))
    assert (welt.ausschuettungen, aktie.ausschuettungen) == (aus("18", "24"), aus("0", "0"))
    assert welt.ertrag_kurswert is not None
    assert welt.ertrag_einstand is not None
    assert (welt.ertrag_kurswert.angekommen, welt.ertrag_kurswert.davor) == (
        p("2.4", "2.4"),
        p("3.2", "3.2"),
    )
    assert (welt.ertrag_einstand.angekommen, welt.ertrag_einstand.davor) == (
        p("3", "3.0"),
        p("4", "4.0"),
    )
    assert (welt.zusammen, aktie.zusammen) == (aus("168", "174"), aus("-50", "-50"))
    assert a.groesster is welt
    s = a.summe
    assert (s.kurswert, s.einstand, s.gewinn) == (D(1000), D(900), D(100))
    assert (s.anteil, s.gewinn_prozent) == (p("100", "100.0"), p("11.11111111", "11.1"))
    assert s.ausschuettungen == aus("18", "24")


def test_summe_ueber_einen_teil_bezieht_den_anteil_auf_das_ganze_depot() -> None:
    _, _, a = geteilt()
    s = summiere([a.zeilen[1]], D(1000))
    assert (s.kurswert, s.anteil, s.gewinn) == (D(250), p("25", "25.0"), D(-50))


def test_ohne_kurs_und_ohne_einstand() -> None:
    ohne_kurs, ohne_einstand = papier("Ohne Kurs", None), papier("Geschenk", "10")
    halb = papier("Halb", "10")
    vorgaenge = [
        vorgang(ohne_kurs, KAUF, ANFANG, stueck="1", betrag="1000"),
        vorgang(ohne_einstand, EIN, ANFANG, stueck="2"),
        vorgang(halb, KAUF, ANFANG, stueck="4", betrag="20"),
        vorgang(halb, EIN, ANFANG, stueck="4"),
        vorgang(halb, AUS, date(2026, 3, 2), betrag="4"),
    ]
    a = werte_aus(depot([ohne_kurs, ohne_einstand, halb], vorgaenge), STICHTAG)
    k, e, h = a.zeilen
    assert (k.anteil, k.gewinn_prozent, k.ertrag_kurswert, k.zusammen) == (None, None, None, None)
    assert k.ertrag_einstand is not None
    assert k.schnitt == 1000
    assert (e.anteil, e.gewinn_prozent, e.schnitt) == (p("20", "20.0"), None, None)
    assert (e.ertrag_einstand, e.zusammen) == (None, None)
    # Teils unbekannt: Gewinn und Schnitt nur für die bekannten Stücke, sonst bleibt es leer.
    assert (h.gewinn_prozent, h.schnitt) == (p("100", "100.0"), D(5))
    assert (h.ertrag_einstand, h.zusammen) == (None, None)
    assert h.ertrag_kurswert is not None
    # Der Einstand von „Ohne Kurs“ zählt nicht, sonst passte er nicht zum Kurswert.
    assert (a.summe.kurswert, a.summe.einstand, a.summe.gewinn) == (D(100), D(20), D(20))


def test_kein_einziger_kurs() -> None:
    ohne = papier("Ohne Kurs", None)
    a = werte_aus(
        depot([ohne], [vorgang(ohne, KAUF, ANFANG, stueck="1", betrag="5")], ziel="1"), STICHTAG
    )
    s = a.summe
    assert (s.kurswert, s.anteil, s.einstand, s.gewinn, s.gewinn_prozent) == (None,) * 5
    assert a.groesster is None


def test_anleihe_und_kleiner_schnitt() -> None:
    anleihe = papier("Anleihe", "98", Wertpapierart.ANLEIHE)
    klein = papier("Klein", "0.01")
    vorgaenge = [
        vorgang(anleihe, KAUF, ANFANG, stueck="2000", betrag="1950"),
        vorgang(klein, KAUF, ANFANG, stueck="3000", betrag="10"),
    ]
    a = werte_aus(depot([anleihe, klein], vorgaenge), STICHTAG)
    assert [z.schnitt for z in a.zeilen] == [D("97.5"), D("0.00333333")]


def test_einstand_null_hat_keinen_gewinn_in_prozent() -> None:
    geschenkt = papier("Geschenkt", "10")
    a = werte_aus(
        depot([geschenkt], [vorgang(geschenkt, EIN, ANFANG, stueck="1", einstand="0")]), STICHTAG
    )
    [zeile] = a.zeilen
    assert (zeile.gewinn_prozent, zeile.ertrag_einstand) == (None, None)
    assert zeile.zusammen == aus("10", "10")
    assert (a.summe.gewinn, a.summe.gewinn_prozent) == (D(10), None)


def test_nach_teilung_zaehlt_kein_alter_kurs() -> None:
    alt = papier("Geteilt", "100", kurstag=date(2026, 6, 1))
    vorgaenge = [
        vorgang(alt, KAUF, ANFANG, stueck="1", betrag="80"),
        vorgang(alt, Vorgangsart.TEILUNG, date(2026, 6, 15), neu="4", alt="1"),
    ]
    [zeile] = werte_aus(depot([alt], vorgaenge), STICHTAG).zeilen
    assert (zeile.anteil, zeile.zusammen, zeile.schnitt) == (None, None, D(20))


def test_leeres_depot() -> None:
    a = werte_aus(depot([], [], ziel="50", grenze="10"), STICHTAG)
    assert (a.zeilen, a.jahre, a.vorjahr, a.erster_vorgang, a.groesster) == (
        (),
        (),
        None,
        None,
        None,
    )
    assert a.ziel_angekommen is not None
    assert (a.ziel_angekommen.erreicht, a.ziel_angekommen.ueberschlag) == (0, None)


# --- Ertrag ---------------------------------------------------------------------------------------


def verlauf() -> tuple[Wertpapier, Wertpapier, list[Vorgangsdaten]]:
    welt, weg = papier("Welt", "10"), papier("Verkauft", "10")
    return (
        welt,
        weg,
        [
            vorgang(welt, KAUF, date(2025, 2, 3), stueck="100", betrag="900"),
            vorgang(weg, KAUF, date(2025, 2, 3), stueck="1", betrag="10"),
            vorgang(welt, AUS, date(2025, 3, 3), betrag="6", steuer="1.50"),
            vorgang(weg, AUS, date(2025, 9, 1), betrag="8", steuer="2"),
            vorgang(weg, VERKAUF, date(2025, 10, 1), stueck="1", betrag="12"),
            vorgang(welt, AUS, date(2026, 3, 2), betrag="24", steuer="6"),
        ],
    )


def test_nicht_mehr_im_bestand_zaehlt_im_ganzen_mit() -> None:
    welt, weg, vorgaenge = verlauf()
    a = werte_aus(depot([welt, weg], vorgaenge), STICHTAG)
    assert [z.wertpapier_id for z in a.zeilen] == [welt.id]
    assert (a.nicht_mehr, a.nicht_mehr_anzahl) == (aus("6", "8"), 1)
    assert a.ausschuettungen == aus("24", "32") == a.summe.ausschuettungen + a.nicht_mehr


def test_jahre_und_vorjahr() -> None:
    welt, weg, vorgaenge = verlauf()
    a = werte_aus(depot([welt, weg], vorgaenge), STICHTAG)
    assert [j.jahr for j in a.jahre] == [2026, 2025]
    assert a.jahre[1].monate[2] == aus("4.50", "6")
    assert a.jahre[1].monate[8] == aus("6", "8")
    assert [len(j.monate) for j in a.jahre] == [12, 12]
    assert a.jahre[1].monate_rund[2] == aus("5", "6")
    assert a.jahre[1].summe == aus("10.50", "14") == a.vorjahr
    assert a.erster_vorgang == date(2025, 2, 3)


def test_vorjahr_nur_mit_vorgaengen_bis_dahin() -> None:
    welt, weg, vorgaenge = verlauf()
    stichtag = date(2025, 12, 31)
    a = werte_aus(depot([welt, weg], vorgaenge, stichtag=stichtag), stichtag)
    assert (a.vorjahr, a.erster_vorgang) == (None, date(2025, 2, 3))
    assert a.beginn == date(2025, 1, 1)
    assert [j.jahr for j in a.jahre] == [2025]
    # Im Vorjahr gab es das Depot, nur nichts ausgeschüttet: Das ist eine Null, kein Fehlen.
    ohne = werte_aus(depot([welt], vorgaenge[:1]), STICHTAG)
    assert (ohne.vorjahr, ohne.jahre) == (aus("0", "0"), ())


# --- Ziel und Grenze ------------------------------------------------------------------------------


def test_ohne_ziel_und_grenze() -> None:
    _, _, a = geteilt()
    assert (a.ziel, a.ziel_angekommen, a.ziel_davor, a.grenze) == (None,) * 4
    assert not any(z.ueber_grenze for z in a.zeilen)


def test_ziel_und_ueberschlag() -> None:
    """18 € im Jahr sind 1,50 € im Monat und 1,8 % von 1.000 €; für 10 € im Monat fehlen
    120 / 0,018 = 6.666,67 €, gerundet 6.700 €."""
    _, _, a = geteilt(ziel="10")
    assert a.ziel_angekommen is not None
    assert a.ziel_davor is not None
    assert (a.ziel_angekommen.erreicht, a.ziel_davor.erreicht) == (15, 20)
    assert (a.ziel_angekommen.ueberschlag, a.ziel_angekommen.ertrag) == (D(6700), p("1.8", "1.8"))
    assert (a.ziel_davor.ueberschlag, a.ziel_davor.ertrag) == (D(5000), p("2.4", "2.4"))


@pytest.mark.parametrize(
    ("ziel", "erreicht", "mit_ueberschlag"), [("1.51", 99, True), ("1.50", 100, False)]
)
def test_ziel_knapp(ziel: str, erreicht: int, mit_ueberschlag: bool) -> None:
    _, _, a = geteilt(ziel=ziel)
    assert a.ziel_angekommen is not None
    assert a.ziel_angekommen.erreicht == erreicht
    assert (a.ziel_angekommen.ueberschlag is not None) is mit_ueberschlag


def test_ueberschlag_nur_aus_wertpapieren_mit_kurs() -> None:
    """„Verkauft“ zählt beim Ziel, nicht beim Ertrag: 18 von 1.000 €, nicht 24."""
    welt, weg, vorgaenge = verlauf()
    a = werte_aus(depot([welt, weg], vorgaenge, ziel="4"), STICHTAG)
    assert a.ziel_angekommen is not None
    assert a.ziel_angekommen.erreicht == 50
    assert a.ziel_angekommen.ertrag == p("1.8", "1.8")
    assert a.ziel_angekommen.ueberschlag == 2700


def test_grenze_vergleicht_genau() -> None:
    welt, aktie, a = geteilt(grenze="25")
    assert {z.wertpapier_id: z.ueber_grenze for z in a.zeilen} == {welt.id: True, aktie.id: False}
    _, _, knapp = geteilt(grenze="24.99")
    assert [z.ueber_grenze for z in knapp.zeilen] == [True, True]


def test_prozent() -> None:
    assert prozent(D(1), D(3)) == p("33.33333333", "33.3")
    assert prozent(D("-0.0001"), D(1)) == p("-0.01", "0.0")
    assert prozent(D("0.05"), D(100)) == p("0.05", "0.1")
    assert prozent(D(1), D(0)) is None
    assert prozent(D(1), None) is None
