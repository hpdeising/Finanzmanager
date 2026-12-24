# SPDX-License-Identifier: AGPL-3.0-or-later
"""Die Stammdaten, die beim Start geladen werden, zusammen (Fachkonzept Kap. 7)."""

from dataclasses import dataclass

from app.kern.stammdaten.anschriften import Auskunfteien, Vollstreckungsgerichte
from app.kern.stammdaten.basiszinssatz import Basiszinsreihe
from app.kern.stammdaten.feiertage import Feiertagskalender


@dataclass(frozen=True, slots=True)
class Stammdaten:
    """Beim Start geladene Stammdaten (Fachkonzept Kap. 7)."""

    basiszinsreihe: Basiszinsreihe
    feiertage: Feiertagskalender
    vollstreckungsgerichte: Vollstreckungsgerichte
    auskunfteien: Auskunfteien
