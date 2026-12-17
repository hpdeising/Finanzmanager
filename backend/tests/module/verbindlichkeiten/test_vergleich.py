# SPDX-License-Identifier: AGPL-3.0-or-later
"""Außergerichtlicher Vergleich (Fachkonzept Kap. 4.5, 6; E-58).

``vergleich_angeboten`` setzt das Merkmal ``vergleich_offen``, bis ein ``vergleich_vereinbart``,
ein ``vergleich_gescheitert`` oder der Ablauf des Tags „gültig bis“ es beendet; maßgeblich ist das
letzte Ereignis. ``vergleich_vereinbart`` setzt ``vergleich_vereinbart``, bis ein
``vergleich_gescheitert`` es beendet. Ein Vergleich wirkt nicht auf die Berechnung, die Fristen
und die Verjährung. Alle Angaben sind erfunden.
"""

from dataclasses import replace
from datetime import date
from decimal import Decimal

import pytest

from app.kern.stammdaten import lade_basiszinsreihe, lade_feiertagskalender
from app.module.verbindlichkeiten.akten.anlegen import details, ereignis_aus
from app.module.verbindlichkeiten.berechnung import Ergebnis, berechne
from app.module.verbindlichkeiten.domain import (
    Aktenparameter,
    Bestandteil,
    Bestandteilart,
    EingabeUngueltigError,
    Ereignis,
    Ereignistyp,
    Vergleichspartei,
    Zahlung,
)
from app.module.verbindlichkeiten.fristen import fristen_aus_ereignissen
from app.module.verbindlichkeiten.status import (
    Merkmal,
    Status,
    offenes_vergleichsangebot,
    status_berechnen,
    vereinbarter_vergleich,
)
from app.module.verbindlichkeiten.verjaehrung import verjaehrung_berechnen

T = date
D = Decimal
E = Ereignistyp
P = Vergleichspartei
STICHTAG = T(2026, 6, 30)
HF = Bestandteil(
    "hauptforderung", Bestandteilart.HAUPTFORDERUNG, D("800.00"), faellig_am=T(2022, 4, 1)
)
MAHNBESCHEID = Ereignis(E.ZUSTELLUNG_MAHNBESCHEID, T(2026, 3, 2))
KALENDER = lade_feiertagskalender()


def angebot(tag: date, *, gueltig_bis: date | None = None, betrag: str = "500.00") -> Ereignis:
    return Ereignis(
        E.VERGLEICH_ANGEBOTEN, tag, von=P.SCHULDNER, betrag=D(betrag), gueltig_bis=gueltig_bis
    )


def vereinbarung(tag: date, *, rate: str | None = None) -> Ereignis:
    return Ereignis(
        E.VERGLEICH_VEREINBART,
        tag,
        betrag=D("500.00"),
        zahlbar_bis=T(2026, 12, 31),
        rate=D(rate) if rate is not None else None,
    )


def gescheitert(tag: date) -> Ereignis:
    return Ereignis(E.VERGLEICH_GESCHEITERT, tag)


def ergebnis(stichtag: date = STICHTAG) -> Ergebnis:
    return berechne(
        Aktenparameter(),
        [HF],
        [Zahlung(T(2025, 2, 3), D("100.00"))],
        stichtag,
        lade_basiszinsreihe(),
    )


def merkmale(ereignisse: list[Ereignis], stichtag: date = STICHTAG) -> frozenset[Merkmal]:
    return status_berechnen(ereignisse, stichtag, ergebnis(stichtag)).merkmale


# --- vergleich_offen ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("ereignisse", "offen"),
    [
        ([], False),
        ([angebot(T(2026, 1, 5))], True),
        ([angebot(T(2026, 1, 5)), vereinbarung(T(2026, 1, 20))], False),
        ([angebot(T(2026, 1, 5)), gescheitert(T(2026, 1, 20))], False),
        ([angebot(T(2026, 1, 5)), gescheitert(T(2026, 1, 20)), angebot(T(2026, 2, 1))], True),
        ([vereinbarung(T(2026, 1, 5)), angebot(T(2026, 2, 1))], True),
        ([gescheitert(T(2026, 1, 5))], False),
    ],
)
def test_vergleich_offen_folgt_dem_letzten_ereignis(
    ereignisse: list[Ereignis], offen: bool
) -> None:
    """Kap. 6: maßgeblich ist das letzte der drei Vergleichsereignisse."""
    assert (Merkmal.VERGLEICH_OFFEN in merkmale(ereignisse)) is offen


@pytest.mark.parametrize(
    ("stichtag", "offen"),
    [
        (T(2026, 1, 4), False),  # vor dem Angebot
        (T(2026, 1, 5), True),  # am Tag des Angebots
        (T(2026, 1, 31), True),  # am Tag „gültig bis“
        (T(2026, 2, 1), False),  # nach Ablauf des Tags „gültig bis“
    ],
)
def test_vergleich_offen_bis_zum_ablauf_des_tags_gueltig_bis(stichtag: date, offen: bool) -> None:
    """Kap. 6: Das Angebot endet mit Ablauf des Tags „gültig bis“."""
    ereignisse = [angebot(T(2026, 1, 5), gueltig_bis=T(2026, 1, 31))]
    assert (Merkmal.VERGLEICH_OFFEN in merkmale(ereignisse, stichtag)) is offen


def test_angebot_ohne_gueltig_bis_bleibt_offen() -> None:
    ereignisse = [angebot(T(2020, 1, 5))]
    assert Merkmal.VERGLEICH_OFFEN in merkmale(ereignisse)


def test_offenes_vergleichsangebot_nennt_das_letzte_angebot() -> None:
    erstes = angebot(T(2026, 1, 5), betrag="400.00")
    zweites = angebot(T(2026, 2, 1), betrag="450.00", gueltig_bis=T(2026, 2, 28))
    assert offenes_vergleichsangebot([erstes, zweites], T(2026, 2, 15)) == zweites
    assert offenes_vergleichsangebot([erstes, zweites], STICHTAG) is None
    assert offenes_vergleichsangebot([erstes], STICHTAG) == erstes


# --- vergleich_vereinbart ----------------------------------------------------------------------


@pytest.mark.parametrize(
    ("ereignisse", "vereinbart"),
    [
        ([], False),
        ([vereinbarung(T(2026, 1, 5))], True),
        ([vereinbarung(T(2026, 1, 5)), gescheitert(T(2026, 2, 1))], False),
        (
            [vereinbarung(T(2026, 1, 5)), gescheitert(T(2026, 2, 1)), vereinbarung(T(2026, 3, 1))],
            True,
        ),
        # Ein neues Angebot beendet die Vereinbarung nicht (Kap. 6).
        ([vereinbarung(T(2026, 1, 5)), angebot(T(2026, 2, 1))], True),
        ([angebot(T(2026, 1, 5))], False),
    ],
)
def test_vergleich_vereinbart_endet_nur_mit_dem_scheitern(
    ereignisse: list[Ereignis], vereinbart: bool
) -> None:
    """Kap. 6: gesetzt durch ``vergleich_vereinbart``, beendet durch ``vergleich_gescheitert``."""
    assert (Merkmal.VERGLEICH_VEREINBART in merkmale(ereignisse)) is vereinbart


def test_vergleich_vereinbart_erst_ab_dem_tag_der_vereinbarung() -> None:
    ereignisse = [vereinbarung(T(2026, 1, 5))]
    assert Merkmal.VERGLEICH_VEREINBART not in merkmale(ereignisse, T(2026, 1, 4))
    assert Merkmal.VERGLEICH_VEREINBART in merkmale(ereignisse, T(2026, 1, 5))


def test_vereinbarter_vergleich_nennt_die_vereinbarung() -> None:
    erste = vereinbarung(T(2026, 1, 5))
    zweite = vereinbarung(T(2026, 3, 1), rate="50.00")
    assert vereinbarter_vergleich([erste, zweite], STICHTAG, ergebnis()) == zweite
    assert vereinbarter_vergleich([erste, zweite], T(2026, 2, 1), ergebnis()) == erste
    assert vereinbarter_vergleich([erste, gescheitert(T(2026, 2, 1))], STICHTAG, ergebnis()) is None


# --- keine Wirkung auf Status, Berechnung, Fristen und Verjährung ------------------------------


def test_vergleich_aendert_weder_status_noch_fristen_noch_verjaehrung() -> None:
    """E-58: Ein Vergleich ist ein Merkmal; erst ein Erlass oder Zahlungen ändern die Restschuld."""
    ohne = [MAHNBESCHEID]
    mit = [MAHNBESCHEID, angebot(T(2026, 3, 10)), vereinbarung(T(2026, 3, 20))]
    vorher = status_berechnen(ohne, STICHTAG, ergebnis())
    nachher = status_berechnen(mit, STICHTAG, ergebnis())
    assert nachher.status is vorher.status is not Status.AUSGEGLICHEN
    assert replace(nachher, merkmale=vorher.merkmale) == vorher
    assert fristen_aus_ereignissen(mit, KALENDER, "BY") == fristen_aus_ereignissen(
        ohne, KALENDER, "BY"
    )
    assert verjaehrung_berechnen([HF], mit, STICHTAG, KALENDER, "BY") == (
        verjaehrung_berechnen([HF], ohne, STICHTAG, KALENDER, "BY")
    )


# --- Eingaben ----------------------------------------------------------------------------------


def test_angaben_laufen_ueber_die_details_hin_und_zurueck() -> None:
    for ereignis in (
        angebot(T(2026, 1, 5), gueltig_bis=T(2026, 1, 31)),
        vereinbarung(T(2026, 1, 20), rate="25.50"),
        gescheitert(T(2026, 2, 1)),
    ):
        werte = details(ereignis)
        assert ereignis_aus(ereignis.typ.value, ereignis.datum, werte) == ereignis


def test_details_nennen_betraege_als_text_und_die_namen_der_uebernahme() -> None:
    """CLAUDE.md, Geld; die Namen wie in der Übernahme und in GK-0002 (Kap. 12)."""
    assert details(angebot(T(2026, 1, 5), gueltig_bis=T(2026, 1, 31))) == {
        "von": "schuldner",
        "betrag": "500.00",
        "gueltig_bis": "2026-01-31",
    }
    assert details(vereinbarung(T(2026, 1, 20), rate="25.5")) == {
        "betrag": "500.00",
        "zahlbar_bis": "2026-12-31",
        "rate": "25.50",
    }


def _ungueltig(**angaben: object) -> None:
    with pytest.raises(EingabeUngueltigError):
        Ereignis(**angaben)  # type: ignore[arg-type]


@pytest.mark.parametrize(
    "angaben",
    [
        # Ohne Datum zählte das Ereignis für kein Merkmal (Kap. 6).
        {"typ": E.VERGLEICH_ANGEBOTEN, "datum": None, "von": P.GLAEUBIGER, "betrag": D("1")},
        {"typ": E.VERGLEICH_VEREINBART, "datum": None, "betrag": D("1"), "zahlbar_bis": STICHTAG},
        {"typ": E.VERGLEICH_GESCHEITERT, "datum": None},
        # Es fehlt eine Pflichtangabe aus E-58.
        {"typ": E.VERGLEICH_ANGEBOTEN, "datum": STICHTAG, "betrag": D("1")},
        {"typ": E.VERGLEICH_ANGEBOTEN, "datum": STICHTAG, "von": P.SCHULDNER},
        {"typ": E.VERGLEICH_VEREINBART, "datum": STICHTAG, "zahlbar_bis": STICHTAG},
        {"typ": E.VERGLEICH_VEREINBART, "datum": STICHTAG, "betrag": D("1")},
        # Der Betrag ist positiv und hat höchstens vier Nachkommastellen.
        {"typ": E.VERGLEICH_ANGEBOTEN, "datum": STICHTAG, "von": P.SCHULDNER, "betrag": D("0")},
        {
            "typ": E.VERGLEICH_ANGEBOTEN,
            "datum": STICHTAG,
            "von": P.SCHULDNER,
            "betrag": D("1.00001"),
        },
        {
            "typ": E.VERGLEICH_VEREINBART,
            "datum": STICHTAG,
            "betrag": D("1"),
            "zahlbar_bis": STICHTAG,
            "rate": D("-1"),
        },
        # Jede Angabe gibt es nur beim passenden Typ.
        {"typ": E.VERGLEICH_GESCHEITERT, "datum": STICHTAG, "betrag": D("1")},
        {"typ": E.VERGLEICH_GESCHEITERT, "datum": STICHTAG, "von": P.SCHULDNER},
        {
            "typ": E.VERGLEICH_VEREINBART,
            "datum": STICHTAG,
            "betrag": D("1"),
            "zahlbar_bis": STICHTAG,
            "gueltig_bis": STICHTAG,
        },
        {
            "typ": E.VERGLEICH_ANGEBOTEN,
            "datum": STICHTAG,
            "von": P.SCHULDNER,
            "betrag": D("1"),
            "zahlbar_bis": STICHTAG,
        },
        {"typ": E.ANERKENNTNIS, "datum": STICHTAG, "gueltig_bis": STICHTAG},
        {"typ": E.ZUSTELLUNG_MAHNBESCHEID, "datum": STICHTAG, "betrag": D("1")},
    ],
)
def test_ungueltige_angaben(angaben: dict[str, object]) -> None:
    _ungueltig(**angaben)


def test_rate_auch_beim_vereinbarten_vergleich() -> None:
    """E-58: ``vergleich_vereinbart`` hat optional eine Rate, wie ``ratenplan_vereinbart``."""
    assert vereinbarung(T(2026, 1, 5), rate="50").rate == D("50")
    with pytest.raises(EingabeUngueltigError):
        Ereignis(E.VERGLEICH_ANGEBOTEN, STICHTAG, von=P.SCHULDNER, betrag=D("1"), rate=D("5"))
