# SPDX-License-Identifier: AGPL-3.0-or-later
"""Tabellen und Anmeldungen des Moduls Liquidität (Fachkonzept 4.5, 11.1; E-61, E-62, E-69).

Dieses Paket nennt ``pyproject.toml`` unter ``finanzmanager.module``: Sein Import meldet die
Tabellen für das Audit-Log und die verschlüsselten Texte beim Kern an, auch in Prozessen ohne die
Web-Anwendung wie der Wiederherstellung.
"""

from app.module.liquiditaet.db import protokoll as protokoll
from app.module.liquiditaet.db import texte as texte
from app.module.liquiditaet.db.modelle import (
    BEZEICHNUNG_LAENGE,
    NOTIZ_LAENGE,
    QUOTE_HOECHSTENS,
    TEXTE,
    Liquiditaetseinstellung,
    Liquiditaetsposten,
    Liquiditaetsstand,
    Postenrichtung,
    Rhythmus,
)

__all__ = [
    "BEZEICHNUNG_LAENGE",
    "NOTIZ_LAENGE",
    "QUOTE_HOECHSTENS",
    "TEXTE",
    "Liquiditaetseinstellung",
    "Liquiditaetsposten",
    "Liquiditaetsstand",
    "Postenrichtung",
    "Rhythmus",
]
