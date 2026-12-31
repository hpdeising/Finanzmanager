# SPDX-License-Identifier: AGPL-3.0-or-later
"""Vermögenslage und Geldbestände (Fachkonzept Kap. 4.6, 10; E-72).

Vermögenslage: Ein Modul meldet seinen Wert zu einem Stichtag, Schulden negativ. Daraus entsteht
das Widget „Vermögen und Schulden“. Geldbestände: Ein Modul meldet einzelne Bestände, aus denen
eine Person den Startbestand der Liquidität wählt (E-69).
"""

from collections.abc import Callable, Collection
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
    teil_von: str | None = None
    """Kennung des Bestands derselben Quelle, in dessen Betrag dieser schon steckt. Ist der ganze
    gewählt, zählt der Teil nicht noch einmal. Ein Teil hat selbst keine Teile."""


@dataclass(frozen=True, slots=True)
class Geldquelle:
    """``lies`` bekommt die Kennungen, die die Person schon gewählt hat: Einen Bestand, den die
    Quelle sonst nicht anbietet, meldet sie dann trotzdem. Teile folgen auf ihren Bestand."""

    kennung: str
    name: str
    reihenfolge: int
    lies: Callable[[Blick, date, Collection[str]], tuple[Geldbestand, ...]]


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
