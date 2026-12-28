# SPDX-License-Identifier: AGPL-3.0-or-later
"""Wertverlauf aller Depots (Fachkonzept Kap. 5.7 „Wertverlauf aller Depots“, E-83). Alle Zahlen
sind erfunden."""

from dataclasses import replace
from datetime import date, timedelta
from decimal import Decimal
from itertools import pairwise

import pytest

from app.module.depot.bestand import Vorgangsart, Wertpapierart
from app.module.depot.inhalt import Depot, Wertpapier
from app.module.depot.verlauf import (
    HOECHSTENS_ALT,
    Fehlend,
    Linie,
    Punkt,
    Zeitraum,
    erster_vorgang,
    punkttage,
    stand_heute,
    zeichne,
)
from tests.module.depot.hilfen_auswertung import depot, papier, vorgang
from tests.module.depot.hilfen_verlauf import HEUTE, Kurse, kurse

D = Decimal
WOCHEN = tuple(HEUTE - timedelta(weeks=k) for k in (3, 2, 1, 0))


def linie(depots: list[Depot], gespeichert: Kurse, tage: tuple[date, ...] = WOCHEN) -> Linie:
    (ergebnis,) = zeichne(depots, gespeichert, {Zeitraum.JAHR: tage})
    return ergebnis


def fehlend(papiere: tuple[Fehlend, ...]) -> list[tuple[str | None, date, int]]:
    return [(f.papier.name, f.ab, f.punkte) for f in papiere]


def werte(verlauf: Linie) -> list[tuple[str | None, str | None]]:
    """Kurswert und Einstand je Punkt."""

    def text(wert: Decimal | None) -> str | None:
        return None if wert is None else str(wert)

    return [(text(p.kurswert), text(p.einstand)) for p in verlauf.punkte]


# --- Punkte -----------------------------------------------------------------------------------


@pytest.mark.parametrize(("zeitraum", "anzahl"), [(Zeitraum.HALBJAHR, 27), (Zeitraum.JAHR, 53)])
def test_ein_punkt_je_woche_bis_heute(zeitraum: Zeitraum, anzahl: int) -> None:
    tage = punkttage(zeitraum, date(2020, 1, 1), HEUTE)
    assert tage[-1] == HEUTE
    assert {b - a for a, b in pairwise(tage)} == {timedelta(days=7)}
    assert len(tage) == anzahl


def test_junges_depot_beginnt_mit_dem_ersten_vorgang() -> None:
    erster = HEUTE - timedelta(days=17)
    for zeitraum in (Zeitraum.HALBJAHR, Zeitraum.JAHR):
        assert punkttage(zeitraum, erster, HEUTE) == (erster, *WOCHEN[1:])


def test_gesamt_nimmt_den_letzten_tag_jedes_monats() -> None:
    assert punkttage(Zeitraum.GESAMT, date(2023, 12, 5), date(2024, 3, 31)) == (
        date(2023, 12, 5),
        date(2023, 12, 31),
        date(2024, 1, 31),
        date(2024, 2, 29),
        date(2024, 3, 31),
    )


@pytest.mark.parametrize("zeitraum", Zeitraum)
def test_erster_vorgang_heute_ergibt_einen_punkt(zeitraum: Zeitraum) -> None:
    assert punkttage(zeitraum, HEUTE, HEUTE) == (HEUTE,)


def test_erster_vorgang_ueber_alle_depots_ohne_storno_und_zukunft() -> None:
    p = papier("P", None)
    frueh, mitte, spaet = (HEUTE + timedelta(days=t) for t in (-9, -3, 4))
    kauf = Vorgangsart.KAUF
    a = depot([p], [vorgang(p, kauf, mitte, stueck="1", betrag="1")], stichtag=HEUTE)
    b = depot([p], [vorgang(p, kauf, frueh, storniert=True, stueck="1", betrag="1")])
    c = depot([p], [vorgang(p, kauf, spaet, stueck="1", betrag="1")], stichtag=HEUTE)
    assert erster_vorgang([a, b, c], HEUTE) == mitte
    assert erster_vorgang([b, c], HEUTE) is None
    assert erster_vorgang([], HEUTE) is None


# --- Linie ------------------------------------------------------------------------------------


def test_mehrere_depots_und_dasselbe_wertpapier_in_zweien() -> None:
    """Zwei Bestände desselben Papiers werden je für sich auf Cent gerundet, wie im Depot."""
    p, q = papier("P", None), papier("Q", None)
    a = depot(
        [p, q],
        [
            vorgang(p, Vorgangsart.KAUF, WOCHEN[0], stueck="0.5", betrag="10", gebuehr="1"),
            vorgang(q, Vorgangsart.KAUF, WOCHEN[1], stueck="2", betrag="40"),
        ],
        stichtag=HEUTE,
    )
    b = depot(
        [p], [vorgang(p, Vorgangsart.KAUF, WOCHEN[2], stueck="0.5", betrag="9")], stichtag=HEUTE
    )
    gespeichert = kurse({p: dict.fromkeys(WOCHEN, "20.01"), q: dict.fromkeys(WOCHEN, "30")})
    verlauf = linie([a, b], gespeichert)
    assert werte(verlauf) == [
        ("10.01", "11"),
        ("70.01", "51"),
        ("80.02", "60"),
        ("80.02", "60"),
    ]
    letzter = verlauf.punkte[-1]
    assert letzter.gewinn == D("20.02")
    assert letzter.gewinn_prozent is not None
    assert letzter.gewinn_prozent.anzeige == D("33.4")


def test_verkauf_in_teilen_und_ganz() -> None:
    """Verkaufte Stücke verlassen beide Reihen; danach sind beide null, keine Lücke."""
    p = papier("P", None)
    d = depot(
        [p],
        [
            vorgang(p, Vorgangsart.KAUF, WOCHEN[0], stueck="4", betrag="100"),
            vorgang(p, Vorgangsart.VERKAUF, WOCHEN[1], stueck="1", betrag="50"),
            vorgang(p, Vorgangsart.VERKAUF, WOCHEN[2], stueck="3", betrag="150"),
        ],
        stichtag=HEUTE,
    )
    verlauf = linie([d], kurse({p: dict.fromkeys(WOCHEN, "30")}))
    assert werte(verlauf) == [("120.00", "100"), ("90.00", "75.00"), ("0", "0"), ("0", "0")]
    assert verlauf.punkte[-1].gewinn == 0
    assert verlauf.punkte[-1].gewinn_prozent is None


def test_teilung_im_zeitraum() -> None:
    """Ein Kurs von vor der Teilung zählt danach nicht; umgerechnet wird nichts."""
    p = papier("P", None)
    teilungstag = WOCHEN[2] - timedelta(days=1)
    d = depot(
        [p],
        [
            vorgang(p, Vorgangsart.KAUF, WOCHEN[0], stueck="2", betrag="100"),
            vorgang(p, Vorgangsart.TEILUNG, teilungstag, neu="4", alt="1"),
        ],
        stichtag=HEUTE,
    )
    alt = {WOCHEN[0]: "60", WOCHEN[1]: "64"}
    assert werte(linie([d], kurse({p: alt | {teilungstag: "16", HEUTE: "17"}}))) == [
        ("120.00", "100"),
        ("128.00", "100"),
        ("128.00", "100"),
        ("136.00", "100"),
    ]
    ohne_neuen = linie([d], kurse({p: alt | {HEUTE: "17"}}))
    assert werte(ohne_neuen)[2] == (None, None)
    assert [f.papier.name for f in ohne_neuen.luecken] == ["P"]


def test_luecke_bei_einem_wertpapier_gilt_fuer_beide_reihen() -> None:
    p, q = papier("P", None), papier("Q", None)
    d = depot(
        [p, q],
        [vorgang(w, Vorgangsart.KAUF, WOCHEN[0], stueck="1", betrag="10") for w in (p, q)],
        stichtag=HEUTE,
    )
    gespeichert = kurse(
        {p: dict.fromkeys(WOCHEN, "12"), q: {WOCHEN[0] - HOECHSTENS_ALT: "9", WOCHEN[3]: "9"}}
    )
    verlauf = linie([d], gespeichert)
    assert werte(verlauf) == [("21.00", "20"), (None, None), (None, None), ("21.00", "20")]
    assert verlauf.punkte[1] == Punkt(tag=WOCHEN[1])
    assert fehlend(verlauf.luecken) == [("Q", WOCHEN[1], 2)]
    assert (verlauf.ohne_kurs, verlauf.nachladbar) == ((), True)


def test_wertpapier_ohne_jeden_kurs_fehlt_in_beiden_reihen() -> None:
    p, q = papier("P", None), papier("Q", None, Wertpapierart.ANLEIHE)
    kaeufe = [vorgang(w, Vorgangsart.KAUF, WOCHEN[0], stueck="1", betrag="10") for w in (p, q)]
    d = depot([p, q], kaeufe, stichtag=HEUTE)
    verlauf = linie([d], kurse({p: dict.fromkeys(WOCHEN, "12")}))
    assert werte(verlauf) == [("12.00", "10")] * 4
    # Für eine Anleihe gibt es keinen Abruf, also hilft Nachladen nicht.
    assert fehlend(verlauf.ohne_kurs) == [("Q", WOCHEN[0], 4)]
    assert (verlauf.luecken, verlauf.nachladbar) == ((), False)


def test_ohne_einen_einzigen_kurs_steht_eine_luecke_und_keine_null() -> None:
    p = papier("P", None)
    d = depot([p], [vorgang(p, Vorgangsart.KAUF, WOCHEN[1], stueck="1", betrag="10")])
    verlauf = linie([d], {})
    assert werte(verlauf) == [("0", "0"), (None, None), (None, None), (None, None)]
    assert fehlend(verlauf.ohne_kurs) == [("P", WOCHEN[1], 3)]
    assert (verlauf.luecken, verlauf.nachladbar) == ((), True)


def test_die_meisten_fehlenden_punkte_stehen_zuerst() -> None:
    """Bei gleicher Zahl zählt der Name; ohne lesbaren Namen steht die ISIN dafür. Dasselbe
    Wertpapier in zwei Depots zählt je Punkt einmal, und ohne Bestand fehlt kein Kurs."""
    b, a, viele, spaet = (papier(n, None) for n in ("bravo", "Alfa", "Viele", "Später"))
    unlesbar = replace(papier("X", None), name=None, isin="ZZ00TESTAKT8")
    papiere = [b, a, viele, spaet, unlesbar]

    def halte(*was: Wertpapier) -> Depot:
        kaeufe = [
            vorgang(
                w,
                Vorgangsart.KAUF,
                WOCHEN[2] if w is spaet else WOCHEN[0],
                stueck="1",
                betrag="1",
            )
            for w in was
        ]
        return depot(papiere, kaeufe, stichtag=HEUTE)

    immer = dict.fromkeys(WOCHEN, "5")
    eines_fehlt = {WOCHEN[0] - timedelta(days=30): "5", WOCHEN[2]: "5"}
    gespeichert = kurse(
        {b: eines_fehlt, a: eines_fehlt, viele: {HEUTE: "5"}, spaet: immer, unlesbar: eines_fehlt}
    )
    verlauf = linie([halte(*papiere), halte(viele, a)], gespeichert)
    assert fehlend(verlauf.luecken) == [
        ("Viele", WOCHEN[0], 3),
        ("Alfa", WOCHEN[1], 1),
        ("bravo", WOCHEN[1], 1),
        (None, WOCHEN[1], 1),
    ]
    assert verlauf.ohne_kurs == ()


def test_unbekannter_einstand() -> None:
    """2 von 5 Stück ohne Einstand: Der Kurswert zählt alle, Einstand und Gewinn nur drei."""
    p = papier("P", None)
    d = depot(
        [p],
        [
            vorgang(p, Vorgangsart.EINBUCHUNG, WOCHEN[0], stueck="2"),
            vorgang(p, Vorgangsart.KAUF, WOCHEN[2], stueck="3", betrag="30"),
        ],
        stichtag=HEUTE,
    )
    verlauf = linie([d], kurse({p: dict.fromkeys(WOCHEN, "11")}))
    assert werte(verlauf) == [("22.00", None)] * 2 + [("55.00", "30")] * 2
    assert [p.gewinn for p in verlauf.punkte] == [None, None, D(3), D(3)]
    assert verlauf.ohne_einstand == 1


def test_anleihe_steht_in_prozent() -> None:
    p = papier("P", None, Wertpapierart.ANLEIHE)
    d = depot([p], [vorgang(p, Vorgangsart.KAUF, WOCHEN[0], stueck="1000", betrag="980")])
    assert werte(linie([d], kurse({p: dict.fromkeys(WOCHEN, "99.5")})))[-1] == ("995.00", "980")


# --- Heute ------------------------------------------------------------------------------------


def test_heute_zaehlt_auch_ein_alter_kurs() -> None:
    """Im Kopf gelten die Regeln des Depots: der letzte Kurs, gleich wie alt."""
    alt = papier("Alt", "20", kurstag=HEUTE - HOECHSTENS_ALT - timedelta(days=1))
    neu = papier("Neu", "10", kurstag=HEUTE - HOECHSTENS_ALT)
    ohne, auch = papier("ohne", None), papier("Auch ohne", None)
    alle = [alt, neu, ohne, auch]
    kaeufe = [vorgang(p, Vorgangsart.KAUF, WOCHEN[0], stueck="1", betrag="8") for p in alle]
    d = depot(alle, kaeufe, stichtag=HEUTE)
    stand = stand_heute([d, d], HEUTE)
    assert (stand.summe.kurswert, stand.summe.einstand, stand.summe.gewinn) == (60, 32, 28)
    assert ([p.name for p in stand.ohne_kurs], stand.alter_kurs) == (["Auch ohne", "ohne"], 1)
    assert [s.kurswert for s in stand.je_depot] == [30, 30]


def test_heute_ohne_jeden_kurs_steht_keine_null() -> None:
    p = papier("P", None)
    d = depot([p], [vorgang(p, Vorgangsart.KAUF, WOCHEN[0], stueck="1", betrag="8")])
    leer = depot([], [])
    assert stand_heute([d], HEUTE).summe.kurswert is None
    assert stand_heute([leer], HEUTE).summe.kurswert == 0
