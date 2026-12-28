# SPDX-License-Identifier: AGPL-3.0-or-later
"""Kurslinie aus gespeicherten Kursen (Fachkonzept Kap. 5.7 „Auswerten“ Nr. 7 und 8, E-82). Alle
Zahlen sind erfunden."""

import uuid
from collections.abc import Sequence
from datetime import date, timedelta
from decimal import Decimal

import pytest

from app.module.depot.bestand import Vorgangsart, Wertpapierart
from app.module.depot.kurslinie import (
    Abschnitte,
    Kurspunkt,
    Teilung,
    aeltere_kurse_fehlen,
    bereinige,
    zerlege,
)
from tests.module.depot.hilfen_auswertung import STICHTAG, depot, papier, vorgang

TAG = date(2026, 1, 5)


def punkte(*werte: tuple[int, str]) -> list[Kurspunkt]:
    return [Kurspunkt(TAG + timedelta(days=tage), Decimal(kurs)) for tage, kurs in werte]


def tage(abschnitte: Abschnitte) -> list[list[int]]:
    return [[(k.tag - TAG).days for k in a] for a in abschnitte]


@pytest.mark.parametrize(
    ("abstaende", "erwartet"),
    [
        ([], []),
        ([0], [[0]]),
        ([0, 31], [[0, 31]]),
        ([0, 32], [[0], [32]]),
        ([0, 1, 40, 41, 90], [[0, 1], [40, 41], [90]]),
    ],
)
def test_linie_reisst_nach_mehr_als_31_tagen(
    abstaende: list[int], erwartet: list[list[int]]
) -> None:
    assert tage(zerlege(punkte(*((t, "1") for t in abstaende)))) == erwartet


def teilung(tag: int, neu: str, alt: str) -> Teilung:
    return Teilung(TAG + timedelta(days=tag), Decimal(neu), Decimal(alt))


@pytest.mark.parametrize(
    ("teilungen", "erwartet"),
    [
        ([], ["90", "90", "30"]),
        # Der Kurs vom Tag der Teilung gilt schon nach ihr.
        ([teilung(2, "3", "1")], ["30", "30", "30"]),
        # Dieselbe Teilung in zwei Depots zählt einmal, auch anders geschrieben.
        ([teilung(2, "3", "1"), teilung(2, "6", "2")], ["30", "30", "30"]),
        ([teilung(1, "1", "10"), teilung(2, "3", "1")], ["300", "30", "30"]),
        ([teilung(9, "7", "1")], ["12.85714286", "12.85714286", "4.28571429"]),
    ],
    ids=["ohne", "eine", "doppelt", "zwei", "gerundet"],
)
def test_kurse_vor_einer_teilung_werden_bereinigt(
    teilungen: Sequence[Teilung], erwartet: list[str]
) -> None:
    kurse = bereinige(punkte((0, "90"), (1, "90"), (2, "30")), teilungen)
    assert [k.kurs for k in kurse] == [Decimal(k) for k in erwartet]


def _linie(tag: date) -> Abschnitte:
    return ((Kurspunkt(tag, Decimal(1)),),)


def test_hinweis_auf_aeltere_kurse() -> None:
    lang = date(2024, 1, 10)
    a, b, neu = papier("A", "1"), papier("B", "1"), papier("Neu", None)
    anleihe = papier("Anleihe", "1", Wertpapierart.ANLEIHE)

    def fehlen(papiere: list[tuple[uuid.UUID, date | None]], *vorhanden: int) -> bool:
        alle = [a, b, neu, anleihe]
        kaeufe = {a.id: lang, b.id: lang, neu.id: STICHTAG - timedelta(days=10), anleihe.id: lang}
        gewaehlt = [alle[i] for i in vorhanden]
        stand = depot(
            gewaehlt,
            [vorgang(p, Vorgangsart.KAUF, kaeufe[p.id], stueck="1", betrag="1") for p in gewaehlt],
        )
        linien = {i: _linie(tag) for i, tag in papiere if tag is not None}
        return aeltere_kurse_fehlen(stand, linien, STICHTAG)

    frueh, spaet = date(2025, 8, 1), date(2025, 8, 2)
    assert not fehlen([(a.id, frueh)], 0)
    assert fehlen([(a.id, spaet)], 0)
    assert fehlen([], 0)
    assert fehlen([(a.id, frueh)], 0, 1)
    # Vor zehn Tagen gekauft: Es fehlt noch nichts.
    assert not fehlen([], 2)
    assert fehlen([], 0, 2)
    # Für Anleihen gibt es keinen Abruf.
    assert not fehlen([], 3)
    assert not fehlen([])
