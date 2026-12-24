# SPDX-License-Identifier: AGPL-3.0-or-later
"""Zahlungsplan: erwartete Ein- und Auszahlungen der Module (Fachkonzept Kap. 4.6, E-72).

Die Liquiditätsrechnung (E-69) nutzt ihn. Erwartet heißt vereinbart oder geplant, nicht sicher;
gebucht wird daraus nichts.
"""

from collections.abc import Callable
from dataclasses import dataclass
from datetime import date
from decimal import Decimal
from enum import StrEnum
from typing import Final

from app.kern.austausch.register import Blick, Register


class Zahlungsrichtung(StrEnum):
    EINGANG = "eingang"
    AUSGANG = "ausgang"


@dataclass(frozen=True, slots=True)
class ErwarteteZahlung:
    """``herkunft`` sagt der Person, woher die Zahlung kommt, etwa der Name des Gläubigers."""

    tag: date
    betrag: Decimal
    richtung: Zahlungsrichtung
    herkunft: str

    def __post_init__(self) -> None:
        if self.betrag <= 0:
            msg = "Der Betrag einer erwarteten Zahlung ist positiv; die Richtung steht daneben."
            raise ValueError(msg)


@dataclass(frozen=True, slots=True)
class Planquelle:
    """``richtung`` bestimmt die Vorgabe der Liquidität: Erwartete Eingänge sind anfangs aus.

    ``lies`` liefert die Zahlungen von ``von`` bis ``bis``, beide eingeschlossen.
    """

    kennung: str
    name: str
    reihenfolge: int
    richtung: Zahlungsrichtung
    lies: Callable[[Blick, date, date], tuple[ErwarteteZahlung, ...]]


ZAHLUNGSPLAENE: Final = Register[Planquelle]()
