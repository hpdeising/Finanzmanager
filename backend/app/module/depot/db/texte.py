# SPDX-License-Identifier: AGPL-3.0-or-later
"""Verschlüsselte Texte des Moduls, angemeldet beim Kern (Fachkonzept 11.1, E-62, E-71).

Schlüsselwechsel (E-52) und Stichprobe der Wiederherstellung (E-44) gehen sie durch.
"""

import uuid
from typing import Final

from sqlalchemy import ColumnElement, select

from app.kern.sicherheit import Benutzer
from app.kern.texte import REGISTER, Texttabelle
from app.module.depot.db.modelle import (
    AuszugskuerzelZeile,
    DepotVorgang,
    DepotZeile,
    KurskennungZeile,
    KursquelleZeile,
    WertpapierZeile,
)


def _depot_im_haushalt(haushalt_id: uuid.UUID) -> ColumnElement[bool]:
    return DepotZeile.haushalt_id == haushalt_id


def _wertpapier_im_haushalt(haushalt_id: uuid.UUID) -> ColumnElement[bool]:
    return WertpapierZeile.haushalt_id == haushalt_id


def _vorgang_im_haushalt(haushalt_id: uuid.UUID) -> ColumnElement[bool]:
    return DepotVorgang.depot_id.in_(
        select(DepotZeile.id).where(DepotZeile.haushalt_id == haushalt_id)
    )


def _quelle_im_haushalt(haushalt_id: uuid.UUID) -> ColumnElement[bool]:
    return KursquelleZeile.benutzer_id.in_(
        select(Benutzer.id).where(Benutzer.haushalt_id == haushalt_id)
    )


def _kennung_im_haushalt(haushalt_id: uuid.UUID) -> ColumnElement[bool]:
    return KurskennungZeile.wertpapier_id.in_(
        select(WertpapierZeile.id).where(WertpapierZeile.haushalt_id == haushalt_id)
    )


def _kuerzel_im_haushalt(haushalt_id: uuid.UUID) -> ColumnElement[bool]:
    return AuszugskuerzelZeile.wertpapier_id.in_(
        select(WertpapierZeile.id).where(WertpapierZeile.haushalt_id == haushalt_id)
    )


DEPOT: Final = Texttabelle(
    kennung="depot.depot",
    modell=DepotZeile,
    spalten=("name", "bank"),
    haushalt=_depot_im_haushalt,
)
WERTPAPIER: Final = Texttabelle(
    kennung="depot.wertpapier",
    modell=WertpapierZeile,
    spalten=("name",),
    haushalt=_wertpapier_im_haushalt,
)
VORGANG: Final = Texttabelle(
    kennung="depot.depot_vorgang",
    modell=DepotVorgang,
    spalten=("notiz", "merkmal"),
    haushalt=_vorgang_im_haushalt,
)
# Der Primärschlüssel ist die Person; er steht in den Zusatzdaten, und der API-Schlüssel öffnet
# sich nicht unter einer anderen (E-73).
KURSQUELLE: Final = Texttabelle(
    kennung="depot.kursquelle",
    modell=KursquelleZeile,
    spalten=("adresse", "schluessel"),
    haushalt=_quelle_im_haushalt,
)
KURSKENNUNG: Final = Texttabelle(
    kennung="depot.kurs_kennung",
    modell=KurskennungZeile,
    spalten=("kennung", "name", "boersenplatz"),
    haushalt=_kennung_im_haushalt,
)
AUSZUGSKUERZEL: Final = Texttabelle(
    kennung="depot.auszug_kuerzel",
    modell=AuszugskuerzelZeile,
    spalten=("kuerzel",),
    haushalt=_kuerzel_im_haushalt,
)
for _eintrag in (DEPOT, WERTPAPIER, VORGANG, KURSQUELLE, KURSKENNUNG, AUSZUGSKUERZEL):
    REGISTER.melde_an(_eintrag)
