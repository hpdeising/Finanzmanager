# SPDX-License-Identifier: AGPL-3.0-or-later
"""Regelmäßige Zahlungen: Rhythmus und Fälligkeiten (Fachkonzept Kap. 5.6; E-69, E-71)."""

from collections.abc import Iterator
from datetime import date
from enum import StrEnum
from typing import Final

from app.kern.zeit import monate_spaeter


class Rhythmus(StrEnum):
    MONATLICH = "monatlich"
    VIERTELJAEHRLICH = "vierteljaehrlich"
    HALBJAEHRLICH = "halbjaehrlich"
    JAEHRLICH = "jaehrlich"
    EINMALIG = "einmalig"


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
    """
    if ende is not None:
        bis = min(bis, ende)
    if rhythmus is Rhythmus.EINMALIG:
        if von <= beginn <= bis:
            yield beginn
        return
    schritt = ABSTAND[rhythmus]
    # Der Monat davor reicht als Anfang; so braucht auch ein alter Beginn keine lange Schleife.
    abstand = (von.year - beginn.year) * 12 + von.month - beginn.month
    nummer = max(0, abstand // schritt)
    while (tag := monate_spaeter(beginn, nummer * schritt)) <= bis:
        if tag >= von:
            yield tag
        nummer += 1
