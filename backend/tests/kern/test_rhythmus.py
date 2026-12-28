# SPDX-License-Identifier: AGPL-3.0-or-later
"""Tägliche und wöchentliche Fälligkeiten (Fachkonzept Kap. 5.6 Nr. 3; E-69, E-71)."""

from datetime import date, timedelta

import pytest

from app.kern.rhythmus import Rhythmus, faelligkeiten

MONTAG = date(2027, 3, 1)


def tage(
    rhythmus: Rhythmus, beginn: date, von: date, bis: date, ende: date | None = None
) -> list[str]:
    return [t.isoformat() for t in faelligkeiten(rhythmus, beginn, ende, von, bis)]


def test_reihenfolge_der_werte() -> None:
    """In dieser Reihenfolge stehen sie in der Auswahl."""
    assert list(Rhythmus) == [
        "taeglich",
        "woechentlich",
        "monatlich",
        "vierteljaehrlich",
        "halbjaehrlich",
        "jaehrlich",
        "einmalig",
    ]


@pytest.mark.parametrize(
    ("plus", "taeglich"),
    [
        (0, ["01", "02", "03", "04", "05", "08", "09"]),
        (1, ["02", "03", "04", "05", "08", "09"]),
        (2, ["03", "04", "05", "08", "09"]),
        (3, ["04", "05", "08", "09"]),
        (4, ["05", "08", "09"]),
        (5, ["08", "09"]),
        (6, ["08", "09"]),
    ],
    ids=["montag", "dienstag", "mittwoch", "donnerstag", "freitag", "samstag", "sonntag"],
)
def test_beginn_an_jedem_wochentag(plus: int, taeglich: list[str]) -> None:
    beginn, bis = MONTAG + timedelta(days=plus), date(2027, 3, 9)
    assert tage(Rhythmus.TAEGLICH, beginn, MONTAG, bis) == [f"2027-03-{t}" for t in taeglich]
    # Wöchentlich bleibt es beim Wochentag des Beginns, auch am Wochenende.
    assert tage(Rhythmus.WOECHENTLICH, beginn, MONTAG, date(2027, 3, 14)) == [
        beginn.isoformat(),
        (beginn + timedelta(days=7)).isoformat(),
    ]


def test_ende_zaehlt_mit_auch_am_wochenende() -> None:
    bis = date(2027, 12, 31)
    freitag, samstag, sonntag = (date(2027, 3, t) for t in (5, 6, 7))
    for ende in (freitag, samstag, sonntag):
        assert tage(Rhythmus.TAEGLICH, date(2027, 3, 4), MONTAG, bis, ende) == [
            "2027-03-04",
            "2027-03-05",
        ]
    assert tage(Rhythmus.WOECHENTLICH, samstag, MONTAG, bis, date(2027, 3, 13)) == [
        "2027-03-06",
        "2027-03-13",
    ]
    assert tage(Rhythmus.WOECHENTLICH, samstag, MONTAG, bis, date(2027, 3, 12)) == ["2027-03-06"]
    # Nur ein Wochenende: täglich gibt es dann keine Fälligkeit.
    assert not tage(Rhythmus.TAEGLICH, samstag, MONTAG, bis, sonntag)


def test_ueber_monat_jahr_und_schalttag() -> None:
    assert tage(Rhythmus.TAEGLICH, MONTAG, date(2027, 12, 30), date(2028, 1, 4)) == [
        "2027-12-30",
        "2027-12-31",
        "2028-01-03",
        "2028-01-04",
    ]
    assert tage(Rhythmus.WOECHENTLICH, MONTAG, date(2027, 12, 27), date(2028, 1, 10)) == [
        "2027-12-27",
        "2028-01-03",
        "2028-01-10",
    ]
    assert tage(Rhythmus.TAEGLICH, MONTAG, date(2028, 2, 28), date(2028, 3, 1)) == [
        "2028-02-28",
        "2028-02-29",
        "2028-03-01",
    ]
    assert tage(Rhythmus.WOECHENTLICH, date(2028, 2, 22), date(2028, 2, 23), date(2028, 3, 7)) == [
        "2028-02-29",
        "2028-03-07",
    ]


def test_beginn_vor_vielen_jahren() -> None:
    """Der 1. Januar 1900 war ein Montag."""
    beginn = date(1900, 1, 1)
    assert tage(Rhythmus.WOECHENTLICH, beginn, MONTAG, date(2027, 3, 14)) == [
        "2027-03-01",
        "2027-03-08",
    ]
    assert len(tage(Rhythmus.TAEGLICH, beginn, MONTAG, date(2027, 3, 14))) == 10


@pytest.mark.parametrize("rhythmus", [Rhythmus.TAEGLICH, Rhythmus.WOECHENTLICH])
def test_leere_zeitraeume(rhythmus: Rhythmus) -> None:
    bis = date(2027, 12, 31)
    # ``von`` nach ``ende``, ``von`` nach ``bis`` und ein Beginn erst danach.
    assert not tage(rhythmus, MONTAG, date(2027, 4, 1), bis, date(2027, 3, 31))
    assert not tage(rhythmus, MONTAG, bis, MONTAG)
    assert not tage(rhythmus, date(2028, 1, 3), MONTAG, bis)


@pytest.mark.parametrize("rhythmus", [Rhythmus.TAEGLICH, Rhythmus.WOECHENTLICH])
def test_letzter_tag_des_kalenders(rhythmus: Rhythmus) -> None:
    """Der 31.12.9999 ist ein Freitag; danach gibt es keinen Tag mehr."""
    assert tage(rhythmus, date.max, MONTAG, date.max) == ["9999-12-31"]
