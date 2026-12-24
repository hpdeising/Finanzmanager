# SPDX-License-Identifier: AGPL-3.0-or-later
"""Verschlüsselte Texte des Moduls, angemeldet beim Kern (Fachkonzept 11.1, E-62, E-70).

Schlüsselwechsel (E-52) und Stichprobe der Wiederherstellung (E-44) gehen sie durch.
"""

import uuid
from typing import Final

from sqlalchemy import ColumnElement, select

from app.kern.texte import REGISTER, Texttabelle
from app.module.forderungen.db.modelle import (
    ForderungBestandteil,
    ForderungDokument,
    ForderungTitel,
    ForderungWiedervorlage,
    ForderungZeile,
    Schuldner,
)


def _schuldner_im_haushalt(haushalt_id: uuid.UUID) -> ColumnElement[bool]:
    return Schuldner.haushalt_id == haushalt_id


def _forderung_im_haushalt(haushalt_id: uuid.UUID) -> ColumnElement[bool]:
    return ForderungZeile.haushalt_id == haushalt_id


def _bestandteil_im_haushalt(haushalt_id: uuid.UUID) -> ColumnElement[bool]:
    return ForderungBestandteil.forderung_id.in_(
        select(ForderungZeile.id).where(ForderungZeile.haushalt_id == haushalt_id)
    )


def _titel_im_haushalt(haushalt_id: uuid.UUID) -> ColumnElement[bool]:
    return ForderungTitel.forderung_id.in_(
        select(ForderungZeile.id).where(ForderungZeile.haushalt_id == haushalt_id)
    )


def _dokument_im_haushalt(haushalt_id: uuid.UUID) -> ColumnElement[bool]:
    return ForderungDokument.forderung_id.in_(
        select(ForderungZeile.id).where(ForderungZeile.haushalt_id == haushalt_id)
    )


def _wiedervorlage_im_haushalt(haushalt_id: uuid.UUID) -> ColumnElement[bool]:
    return ForderungWiedervorlage.forderung_id.in_(
        select(ForderungZeile.id).where(ForderungZeile.haushalt_id == haushalt_id)
    )


SCHULDNER: Final = Texttabelle(
    kennung="forderungen.schuldner",
    modell=Schuldner,
    spalten=("name", "anschrift", "kontakt", "notiz"),
    haushalt=_schuldner_im_haushalt,
)
FORDERUNG: Final = Texttabelle(
    kennung="forderungen.forderung",
    modell=ForderungZeile,
    spalten=("bezeichnung", "rechtsgrund", "notiz"),
    haushalt=_forderung_im_haushalt,
)
BESTANDTEIL: Final = Texttabelle(
    kennung="forderungen.bestandteil",
    modell=ForderungBestandteil,
    spalten=("bezeichnung",),
    haushalt=_bestandteil_im_haushalt,
)
TITEL: Final = Texttabelle(
    kennung="forderungen.titel",
    modell=ForderungTitel,
    spalten=("stelle", "aktenzeichen"),
    haushalt=_titel_im_haushalt,
)
DOKUMENT: Final = Texttabelle(
    kennung="forderungen.dokument",
    modell=ForderungDokument,
    spalten=("bezeichnung",),
    haushalt=_dokument_im_haushalt,
)
WIEDERVORLAGE: Final = Texttabelle(
    kennung="forderungen.wiedervorlage",
    modell=ForderungWiedervorlage,
    spalten=("betreff", "notiz"),
    haushalt=_wiedervorlage_im_haushalt,
)

for _tabelle in (SCHULDNER, FORDERUNG, BESTANDTEIL, TITEL, DOKUMENT, WIEDERVORLAGE):
    REGISTER.melde_an(_tabelle)
