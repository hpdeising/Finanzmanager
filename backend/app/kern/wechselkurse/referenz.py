# SPDX-License-Identifier: AGPL-3.0-or-later
"""Vorhandene Referenzkurse der EZB (Fachkonzept Kap. 5.7, 5.9; E-75)."""

from collections.abc import Mapping
from dataclasses import dataclass, field
from datetime import date, timedelta
from decimal import Decimal
from typing import Final

FRIST: Final = timedelta(days=7)
"""So alt darf der Referenzkurs an seinem Tag höchstens sein."""


@dataclass(frozen=True, slots=True)
class Referenzkurse:
    """Referenzkurse der EZB, soweit sie vorliegen.

    Von ``von`` bis ``bis`` ist jeder Tag bekannt; fehlt dort einer in ``kurse``, gab es keinen
    Referenzkurs. ``kurse`` darf sich auf die gefragten Währungen beschränken, nennt aber jeden Tag.
    """

    von: date | None = None
    bis: date | None = None
    heute_geladen: bool = False
    kurse: Mapping[date, Mapping[str, Decimal]] = field(
        default_factory=dict[date, dict[str, Decimal]]
    )

    def reicht_zurueck(self, tag: date) -> bool:
        return self.von is not None and self.von <= tag - FRIST

    def steht_fest(self, tag: date) -> bool:
        """Ob es für ``tag`` oder einen späteren Tag schon Referenzkurse gibt."""
        return self.bis is not None and tag <= self.bis

    def genuegt(self, tag: date) -> bool:
        return self.reicht_zurueck(tag) and self.steht_fest(tag)
