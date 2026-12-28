# SPDX-License-Identifier: AGPL-3.0-or-later
"""Regelmäßige Zahlungen: Rhythmus und Fälligkeiten (Fachkonzept Kap. 5.6; E-69, E-71)."""

from collections.abc import Iterator
from datetime import date
from enum import StrEnum
from typing import Final

from app.kern.zeit import monate_spaeter


class Rhythmus(StrEnum):
    TAEGLICH = "taeglich"
    """Montag bis Freitag; Feiertage kennt das Programm nicht."""
    WOECHENTLICH = "woechentlich"
    MONATLICH = "monatlich"
    VIERTELJAEHRLICH = "vierteljaehrlich"
    HALBJAEHRLICH = "halbjaehrlich"
    JAEHRLICH = "jaehrlich"
    EINMALIG = "einmalig"


# In Monaten. Täglich und wöchentlich zählen Tage und stehen deshalb nicht darin.
ABSTAND: Final = {
    Rhythmus.MONATLICH: 1,
    Rhythmus.VIERTELJAEHRLICH: 3,
    Rhythmus.HALBJAEHRLICH: 6,
    Rhythmus.JAEHRLICH: 12,
}


def faelligkeiten(
    rhythmus: Rhythmus, beginn: date, ende: date | None, von: date, bis: date
) -> Iterator[date]:
    """Fälligkeiten von ``von`` bis ``bis``, beide eingeschlossen (Kap. 5.6).

    Gerechnet wird immer vom Beginn aus, damit die Reihe nicht wandert: 31.01., 28.02., 31.03.
    Täglich heißt Montag bis Freitag, wöchentlich alle sieben Tage ab dem Beginn.
    """
    if ende is not None:
        bis = min(bis, ende)
    if rhythmus is Rhythmus.EINMALIG:
        if von <= beginn <= bis:
            yield beginn
        return
    if rhythmus in (Rhythmus.TAEGLICH, Rhythmus.WOECHENTLICH):
        yield from _nach_tagen(rhythmus, beginn, von, bis)
        return
    schritt = ABSTAND[rhythmus]
    # Der Monat davor reicht als Anfang; so braucht auch ein alter Beginn keine lange Schleife.
    abstand = (von.year - beginn.year) * 12 + von.month - beginn.month
    nummer = max(0, abstand // schritt)
    while (tag := monate_spaeter(beginn, nummer * schritt)) <= bis:
        if tag >= von:
            yield tag
        nummer += 1


def _nach_tagen(rhythmus: Rhythmus, beginn: date, von: date, bis: date) -> Iterator[date]:
    """Gezählt wird mit der laufenden Nummer des Tages; sie kennt weder Monat noch Schaltjahr."""
    erster, letzter = beginn.toordinal(), bis.toordinal()
    fehlend = max(0, von.toordinal() - erster)
    if rhythmus is Rhythmus.WOECHENTLICH:
        wochen = (fehlend + 6) // 7  # aufgerundet: die erste volle Woche ab ``von``
        yield from map(date.fromordinal, range(erster + 7 * wochen, letzter + 1, 7))
        return
    for nummer in range(erster + fehlend, letzter + 1):
        tag = date.fromordinal(nummer)
        if tag.isoweekday() <= 5:
            yield tag
