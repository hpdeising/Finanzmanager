# SPDX-License-Identifier: AGPL-3.0-or-later
"""Tabellen des Moduls Verbindlichkeiten."""

from app.module.verbindlichkeiten.db import protokoll as protokoll
from app.module.verbindlichkeiten.db import texte as texte
from app.module.verbindlichkeiten.db.modelle import (
    AKTENTEXTE,
    QUELLEN_ZINSREGEL,
    RICHTUNGEN,
    STUFEN,
    Absender,
    Akte,
    AkteDokument,
    AkteFreigabe,
    AkteKonto,
    AkteTeilungstag,
    BestandteilZeile,
    EreignisBeleg,
    EreignisZeile,
    Glaeubiger,
    ZinsregelZeile,
)

__all__ = [
    "AKTENTEXTE",
    "QUELLEN_ZINSREGEL",
    "RICHTUNGEN",
    "STUFEN",
    "Absender",
    "Akte",
    "AkteDokument",
    "AkteFreigabe",
    "AkteKonto",
    "AkteTeilungstag",
    "BestandteilZeile",
    "EreignisBeleg",
    "EreignisZeile",
    "Glaeubiger",
    "ZinsregelZeile",
]
