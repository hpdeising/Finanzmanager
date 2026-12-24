# SPDX-License-Identifier: AGPL-3.0-or-later
"""Tabellen und Anmeldungen des Moduls Forderungen (Fachkonzept 4.5, 11.1; E-70, E-62)."""

from app.module.forderungen.db import protokoll as protokoll
from app.module.forderungen.db.modelle import (
    ANRECHNUNGSREGELN,
    ANSCHRIFT_LAENGE,
    BESTANDTEILARTEN,
    EREIGNISTYPEN,
    NAME_LAENGE,
    NOTIZ_LAENGE,
    ZURUECKGEGEBEN,
    ForderungBestandteil,
    ForderungDokument,
    ForderungEreignis,
    ForderungKonto,
    Forderungstitelart,
    ForderungTitel,
    ForderungWiedervorlage,
    ForderungZeile,
    ForderungZinsregel,
    Schuldner,
)
from app.module.forderungen.db.texte import (
    BESTANDTEIL,
    DOKUMENT,
    FORDERUNG,
    SCHULDNER,
    TITEL,
    WIEDERVORLAGE,
)

__all__ = [
    "ANRECHNUNGSREGELN",
    "ANSCHRIFT_LAENGE",
    "BESTANDTEIL",
    "BESTANDTEILARTEN",
    "DOKUMENT",
    "EREIGNISTYPEN",
    "FORDERUNG",
    "NAME_LAENGE",
    "NOTIZ_LAENGE",
    "SCHULDNER",
    "TITEL",
    "WIEDERVORLAGE",
    "ZURUECKGEGEBEN",
    "ForderungBestandteil",
    "ForderungDokument",
    "ForderungEreignis",
    "ForderungKonto",
    "ForderungTitel",
    "ForderungWiedervorlage",
    "ForderungZeile",
    "ForderungZinsregel",
    "Forderungstitelart",
    "Schuldner",
]
