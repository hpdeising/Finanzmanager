# SPDX-License-Identifier: AGPL-3.0-or-later
"""Anfangsbestand und Beginn aus dem bekannten Stand (Fachkonzept Kap. 5.8, E-76).

Alle Beträge sind erfunden und von Hand gerechnet.
"""

from datetime import date
from decimal import Decimal

from app.module.konten.stand import (
    Anfang,
    Fixpunkt,
    Tagesbetrag,
    berechne_anfang,
    staende_am,
)

TAG = date(2026, 6, 15)
ANGELEGT = date(2026, 6, 20)
UMSAETZE = [
    Tagesbetrag(date(2026, 6, 16), Decimal(-40)),
    Tagesbetrag(date(2026, 1, 10), Decimal(300)),
    Tagesbetrag(TAG, Decimal(-25)),
    Tagesbetrag(date(2026, 3, 1), Decimal("-120.50")),
]


def test_anfangsbestand_ist_der_stand_ohne_die_enthaltenen_umsaetze() -> None:
    # 1000 - (300 - 120,50 - 25) = 845,50
    anfang = berechne_anfang(Fixpunkt(TAG, Decimal(1000)), UMSAETZE, ohne_umsatz=ANGELEGT)
    assert anfang == Anfang(date(2026, 1, 10), Decimal("845.50"))
    tage = [date(2026, 1, 9), date(2026, 1, 10), date(2026, 3, 1), TAG, date(2026, 7, 1)]
    assert staende_am(anfang, UMSAETZE, tage) == [
        None,
        Decimal("1145.50"),
        Decimal(1025),
        Decimal(1000),
        Decimal(960),
    ]


def test_umsatz_nach_dem_stand_am_selben_tag() -> None:
    """Er ändert den Stand, nicht den Anfangsbestand."""
    umsaetze = [*UMSAETZE, Tagesbetrag(TAG, Decimal(-10), nach_stand=True)]
    anfang = berechne_anfang(Fixpunkt(TAG, Decimal(1000)), umsaetze, ohne_umsatz=ANGELEGT)
    assert anfang.betrag == Decimal("845.50")
    assert staende_am(anfang, umsaetze, [TAG]) == [Decimal(990)]


def test_ohne_umsaetze_beginnt_das_konto_am_tag_des_stands() -> None:
    anfang = berechne_anfang(Fixpunkt(TAG, Decimal(1000)), [], ohne_umsatz=ANGELEGT)
    assert anfang == Anfang(TAG, Decimal(1000))


def test_ohne_bekannten_stand() -> None:
    """0,00 Euro vor dem ersten Umsatz, ohne Umsatz am Tag der Anlage."""
    ohne = berechne_anfang(None, [], ohne_umsatz=ANGELEGT)
    assert ohne == Anfang(ANGELEGT, Decimal(0))
    mit = berechne_anfang(None, UMSAETZE, ohne_umsatz=ANGELEGT)
    assert mit == Anfang(date(2026, 1, 10), Decimal(0))


def test_ein_konto_beginnt_nie_nach_dem_schliessen() -> None:
    """Der Stand wurde nach dem Schließen angegeben; dazwischen gibt es keine Umsätze."""
    anfang = berechne_anfang(
        Fixpunkt(TAG, Decimal(7)), [], ohne_umsatz=ANGELEGT, geschlossen_am=date(2026, 5, 31)
    )
    assert anfang == Anfang(date(2026, 5, 31), Decimal(7))
