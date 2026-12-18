# SPDX-License-Identifier: AGPL-3.0-or-later
"""Tabelle und Anmeldungen des Moduls Liquidität (Fachkonzept 4.5, 11.1; E-61, E-62).

Dieses Paket nennt ``pyproject.toml`` unter ``finanzmanager.module``: Sein Import meldet die
Tabelle für das Audit-Log und die verschlüsselte Notiz beim Kern an, auch in Prozessen ohne die
Web-Anwendung wie der Wiederherstellung.
"""

from app.module.liquiditaet.db import protokoll as protokoll
from app.module.liquiditaet.db import texte as texte
from app.module.liquiditaet.db.modelle import (
    NOTIZ_LAENGE,
    QUOTE_HOECHSTENS,
    TEXTE,
    Liquiditaetsstand,
)

__all__ = ["NOTIZ_LAENGE", "QUOTE_HOECHSTENS", "TEXTE", "Liquiditaetsstand"]
