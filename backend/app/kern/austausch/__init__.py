# SPDX-License-Identifier: AGPL-3.0-or-later
"""Schnittstellen, über die Module sich austauschen, ohne einander zu kennen (Fachkonzept
Kap. 4.6, E-72): Zuordnung von Umsätzen, Zahlungsplan, Regelzahlungen, Vermögenslage und
Geldbestände.

MCP-Server und Chat nutzen sie nicht (Kap. 11.1).
"""

from app.kern.austausch.regelzahlungen import REGELZAHLUNGEN, Regelquelle, Regelzahlung
from app.kern.austausch.register import Blick, Register
from app.kern.austausch.vermoegen import (
    GELDBESTAENDE,
    LAGEN,
    Geldbestand,
    Geldquelle,
    Lage,
    Lagequelle,
    Lagezeile,
    vermoegenslage,
)
from app.kern.austausch.zahlungsplan import (
    ZAHLUNGSPLAENE,
    ErwarteteZahlung,
    Planquelle,
    Zahlungsrichtung,
)
from app.kern.austausch.zuordnung import (
    ZUORDNUNGEN,
    Teilzuordnung,
    Ziel,
    ZielUnbekanntError,
    Zielvorschlag,
    Zuordnungsquelle,
    ZuordnungUngueltigError,
    pruefe_verknuepfung,
    uebernimm,
)

__all__ = [
    "GELDBESTAENDE",
    "LAGEN",
    "REGELZAHLUNGEN",
    "ZAHLUNGSPLAENE",
    "ZUORDNUNGEN",
    "Blick",
    "ErwarteteZahlung",
    "Geldbestand",
    "Geldquelle",
    "Lage",
    "Lagequelle",
    "Lagezeile",
    "Planquelle",
    "Regelquelle",
    "Regelzahlung",
    "Register",
    "Teilzuordnung",
    "Zahlungsrichtung",
    "Ziel",
    "ZielUnbekanntError",
    "Zielvorschlag",
    "ZuordnungUngueltigError",
    "Zuordnungsquelle",
    "pruefe_verknuepfung",
    "uebernimm",
    "vermoegenslage",
]
