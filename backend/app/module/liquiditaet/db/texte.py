# SPDX-License-Identifier: AGPL-3.0-or-later
"""Verschlüsselte Texte des Moduls, angemeldet beim Kern (Fachkonzept 11.1; E-61, E-62, E-69).

Die Notiz eines Liquiditätsstands und die Bezeichnung eines Postens; Schlüsselwechsel (E-52) und
Stichprobe der Wiederherstellung (E-44) gehen sie mit den Texten der anderen Module durch.
"""

import uuid
from typing import Final

from sqlalchemy import ColumnElement

from app.kern.texte import REGISTER, Texttabelle
from app.module.liquiditaet.db.modelle import TEXTE, Liquiditaetsposten, Liquiditaetsstand


def _stand_im_haushalt(haushalt_id: uuid.UUID) -> ColumnElement[bool]:
    return Liquiditaetsstand.haushalt_id == haushalt_id


def _posten_im_haushalt(haushalt_id: uuid.UUID) -> ColumnElement[bool]:
    return Liquiditaetsposten.haushalt_id == haushalt_id


STAND: Final = Texttabelle(
    kennung="liquiditaet.liquiditaetsstand",
    modell=Liquiditaetsstand,
    spalten=TEXTE,
    haushalt=_stand_im_haushalt,
)

POSTEN: Final = Texttabelle(
    kennung="liquiditaet.liquiditaet_posten",
    modell=Liquiditaetsposten,
    spalten=("bezeichnung",),
    haushalt=_posten_im_haushalt,
)

REGISTER.melde_an(STAND)
REGISTER.melde_an(POSTEN)
