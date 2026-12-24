# SPDX-License-Identifier: AGPL-3.0-or-later
"""Tabellen und Anmeldungen des Moduls Konten (Fachkonzept 4.5, 11.1; E-68, E-62)."""

from app.module.konten.db import protokoll as protokoll
from app.module.konten.db.modelle import (
    GEGENUEBER_LAENGE,
    NAME_LAENGE,
    NOTIZ_LAENGE,
    ZWECK_LAENGE,
    Bankkonto,
    Budget,
    Herkunft,
    Kategorie,
    Kategorieregel,
    Kategorierichtung,
    Kontotyp,
    Suchfeld,
    Umbuchung,
    Umsatzimport,
    UmsatzKategorie,
    Umsatzstand,
    UmsatzVerknuepfung,
    UmsatzZeile,
)
from app.module.konten.db.texte import BANKKONTO, KATEGORIE, REGEL, UMSATZ

__all__ = [
    "BANKKONTO",
    "GEGENUEBER_LAENGE",
    "KATEGORIE",
    "NAME_LAENGE",
    "NOTIZ_LAENGE",
    "REGEL",
    "UMSATZ",
    "ZWECK_LAENGE",
    "Bankkonto",
    "Budget",
    "Herkunft",
    "Kategorie",
    "Kategorieregel",
    "Kategorierichtung",
    "Kontotyp",
    "Suchfeld",
    "Umbuchung",
    "UmsatzKategorie",
    "UmsatzVerknuepfung",
    "UmsatzZeile",
    "Umsatzimport",
    "Umsatzstand",
]
