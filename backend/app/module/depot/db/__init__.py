# SPDX-License-Identifier: AGPL-3.0-or-later
"""Datenbankschicht des Moduls Depot; der Import meldet Tabellen und Texte beim Kern an."""

from app.module.depot.db import protokoll
from app.module.depot.db.modelle import (
    NAME_LAENGE,
    NOTIZ_LAENGE,
    AuszugskuerzelZeile,
    Auszugsvorlage,
    DepotVorgang,
    DepotZeile,
    Kursherkunft,
    KurskennungZeile,
    KursOffenZeile,
    KursquelleZeile,
    KursZeile,
    Quellenart,
    SparplanZeile,
    WechselkursStandZeile,
    WechselkursZeile,
    WertpapierZeile,
)
from app.module.depot.db.texte import (
    AUSZUGSKUERZEL,
    DEPOT,
    KURSKENNUNG,
    KURSQUELLE,
    VORGANG,
    WERTPAPIER,
)

__all__ = [
    "AUSZUGSKUERZEL",
    "DEPOT",
    "KURSKENNUNG",
    "KURSQUELLE",
    "NAME_LAENGE",
    "NOTIZ_LAENGE",
    "VORGANG",
    "WERTPAPIER",
    "AuszugskuerzelZeile",
    "Auszugsvorlage",
    "DepotVorgang",
    "DepotZeile",
    "KursOffenZeile",
    "KursZeile",
    "Kursherkunft",
    "KurskennungZeile",
    "KursquelleZeile",
    "Quellenart",
    "SparplanZeile",
    "WechselkursStandZeile",
    "WechselkursZeile",
    "WertpapierZeile",
    "protokoll",
]
