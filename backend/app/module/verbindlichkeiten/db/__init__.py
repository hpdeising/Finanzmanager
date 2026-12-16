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
    VERTRETERTEXTE,
    ZEILE,
    Absender,
    Akte,
    AkteAktenzeichen,
    AkteDokument,
    AkteFreigabe,
    AkteKonto,
    AkteTeilungstag,
    BestandteilZeile,
    EreignisBeleg,
    EreignisZeile,
    Glaeubiger,
    TitelZeile,
    Vertreter,
    ZinsregelZeile,
)

__all__ = [
    "AKTENTEXTE",
    "GLAEUBIGERTEXTE",
    "KONTAKTANGABEN",
    "QUELLEN_ZINSREGEL",
    "RICHTUNGEN",
    "STUFEN",
    "VERTRETERTEXTE",
    "ZEILE",
    "Absender",
    "Akte",
    "AkteAktenzeichen",
    "AkteDokument",
    "AkteFreigabe",
    "AkteKonto",
    "AkteTeilungstag",
    "BestandteilZeile",
    "EreignisBeleg",
    "EreignisZeile",
    "Glaeubiger",
    "TitelZeile",
    "Vertreter",
    "ZinsregelZeile",
]
