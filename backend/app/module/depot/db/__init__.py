# SPDX-License-Identifier: AGPL-3.0-or-later
"""Datenbankschicht des Moduls Depot; der Import meldet Tabellen und Texte beim Kern an."""

from app.module.depot.db import protokoll
from app.module.depot.db.modelle import (
    NAME_LAENGE,
    NOTIZ_LAENGE,
    DepotVorgang,
    DepotZeile,
    KursZeile,
    SparplanZeile,
    WertpapierZeile,
)
from app.module.depot.db.texte import DEPOT, VORGANG, WERTPAPIER

__all__ = [
    "DEPOT",
    "NAME_LAENGE",
    "NOTIZ_LAENGE",
    "VORGANG",
    "WERTPAPIER",
    "DepotVorgang",
    "DepotZeile",
    "KursZeile",
    "SparplanZeile",
    "WertpapierZeile",
    "protokoll",
]
