# SPDX-License-Identifier: AGPL-3.0-or-later
"""Verschlüsselte Texte des Moduls, angemeldet beim Kern (Fachkonzept 11.1, E-62, E-71).

Schlüsselwechsel (E-52) und Stichprobe der Wiederherstellung (E-44) gehen sie durch.
"""

import uuid
from typing import Final

from sqlalchemy import ColumnElement, select

from app.kern.texte import REGISTER, Texttabelle
from app.module.depot.db.modelle import DepotVorgang, DepotZeile, WertpapierZeile


def _depot_im_haushalt(haushalt_id: uuid.UUID) -> ColumnElement[bool]:
    return DepotZeile.haushalt_id == haushalt_id


def _wertpapier_im_haushalt(haushalt_id: uuid.UUID) -> ColumnElement[bool]:
    return WertpapierZeile.haushalt_id == haushalt_id


def _vorgang_im_haushalt(haushalt_id: uuid.UUID) -> ColumnElement[bool]:
    return DepotVorgang.depot_id.in_(
        select(DepotZeile.id).where(DepotZeile.haushalt_id == haushalt_id)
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
    spalten=("notiz",),
    haushalt=_vorgang_im_haushalt,
)
for _eintrag in (DEPOT, WERTPAPIER, VORGANG):
    REGISTER.melde_an(_eintrag)
