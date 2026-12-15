# SPDX-License-Identifier: AGPL-3.0-or-later
"""Tabellen des Moduls Verbindlichkeiten."""

from app.module.verbindlichkeiten.db import protokoll as protokoll
from app.module.verbindlichkeiten.db import texte as texte
from app.module.verbindlichkeiten.db.modelle import (
    AKTENTEXTE,
    GLAEUBIGERTEXTE,
    KONTAKTANGABEN,
    QUELLEN_ZINSREGEL,
    RICHTUNGEN,
    STUFEN,
    ZEILE,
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
    "GLAEUBIGERTEXTE",
    "KONTAKTANGABEN",
    "QUELLEN_ZINSREGEL",
    "RICHTUNGEN",
    "STUFEN",
    "ZEILE",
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
