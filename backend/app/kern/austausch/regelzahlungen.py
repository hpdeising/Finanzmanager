# SPDX-License-Identifier: AGPL-3.0-or-later
"""Regelzahlungen: was sich in den Daten eines Moduls regelmäßig wiederholt (Fachkonzept
Kap. 4.6, E-72).

Die Liquidität schlägt daraus Posten vor. Erkannt heißt nicht vereinbart: Eingetragen wird erst,
was die Person übernimmt.
"""

from collections.abc import Callable
from dataclasses import dataclass
from datetime import date
from decimal import Decimal
from typing import Final

from app.kern.austausch.register import Blick, Register
from app.kern.austausch.zahlungsplan import Zahlungsrichtung
from app.kern.rhythmus import Rhythmus


@dataclass(frozen=True, slots=True)
class Regelzahlung:
    """``betrag`` ist positiv und der letzte; ``schwankt``, wenn die davor anders waren."""

    bezeichnung: str
    richtung: Zahlungsrichtung
    betrag: Decimal
    rhythmus: Rhythmus
    zuletzt: date
    schwankt: bool


@dataclass(frozen=True, slots=True)
class Regelquelle:
    """``lies`` liefert, was sich bis zum Stichtag wiederholt und noch nicht aufgehört hat."""

    kennung: str
    name: str
    reihenfolge: int
    lies: Callable[[Blick, date], tuple[Regelzahlung, ...]]


REGELZAHLUNGEN: Final = Register[Regelquelle]()
