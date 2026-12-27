# SPDX-License-Identifier: AGPL-3.0-or-later
"""Auszüge einzelner Banken mit fester Vorlage einlesen (Fachkonzept Kap. 5.7, E-74).

Eine weitere Bank bekommt einen Wert in ``Auszugsvorlage``, eine Umsetzung von ``Vorlage`` und
einen Eintrag in ``VORLAGEN``.
"""

from collections.abc import Mapping
from typing import Final

from app.module.depot.auszug import revolut
from app.module.depot.auszug.vorlage import Vorlage
from app.module.depot.db import Auszugsvorlage

VORLAGEN: Final[Mapping[Auszugsvorlage, Vorlage]] = {Auszugsvorlage.REVOLUT: revolut.VORLAGE}

__all__ = ["VORLAGEN"]
