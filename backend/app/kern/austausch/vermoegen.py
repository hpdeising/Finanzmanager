# SPDX-License-Identifier: AGPL-3.0-or-later
"""Vermögenslage und Geldbestände (Fachkonzept Kap. 4.6, 10; E-72).

Vermögenslage: Ein Modul meldet seinen Wert zu einem Stichtag, Schulden negativ. Daraus entsteht
das Widget „Vermögen und Schulden“. Geldbestände: Ein Modul meldet einzelne Bestände, aus denen
eine Person den Startbestand der Liquidität wählt (E-69).
"""

from collections.abc import Callable
from dataclasses import dataclass
from datetime import date
from decimal import Decimal
from typing import Final

from app.kern.austausch.register import Blick, Register


@dataclass(frozen=True, slots=True)
class Lage:
    """Wert eines Moduls in Euro, Schulden negativ; ``hinweis`` nennt, was darin fehlt."""

    betrag: Decimal
    hinweis: str | None = None


@dataclass(frozen=True, slots=True)
class Lagequelle:
    """``lies`` liefert ``None``, solange die Person in diesem Modul keine Daten hat."""

    kennung: str
    name: str
    reihenfolge: int
    lies: Callable[[Blick, date], Lage | None]


@dataclass(frozen=True, slots=True)
class Lagezeile:
    kennung: str
    name: str
    lage: Lage


@dataclass(frozen=True, slots=True)
class Geldbestand:
    """Ein Bestand zum Stichtag; ``kennung`` ist innerhalb seiner Quelle eindeutig."""

    kennung: str
    bezeichnung: str
    betrag: Decimal | None
    """In Euro; ``None``, wenn der Wechselkurs fehlt. Wählbar ist er dann nicht (E-77)."""
    unklar: bool = False
    """Der Betrag allein ist kein verlässlicher Stand und wird nicht genannt (E-78)."""


@dataclass(frozen=True, slots=True)
class Geldquelle:
    kennung: str
    name: str
    reihenfolge: int
    lies: Callable[[Blick, date], tuple[Geldbestand, ...]]


LAGEN: Final = Register[Lagequelle]()
GELDBESTAENDE: Final = Register[Geldquelle]()


def vermoegenslage(
    blick: Blick, stichtag: date, register: Register[Lagequelle] = LAGEN
) -> tuple[Lagezeile, ...]:
    """Eine Zeile je Modul, das für die Person etwas meldet (Kap. 10)."""
    return tuple(
        Lagezeile(quelle.kennung, quelle.name, lage)
        for quelle in register.alle()
        if (lage := quelle.lies(blick, stichtag)) is not None
    )
