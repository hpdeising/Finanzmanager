# SPDX-License-Identifier: AGPL-3.0-or-later
"""Verschlüsselter Text des Moduls, angemeldet beim Kern (Fachkonzept 11.1, E-61, E-62).

Die Notiz eines Liquiditätsstands; Schlüsselwechsel (E-52) und Stichprobe der
Wiederherstellung (E-44) gehen sie mit den Texten der anderen Module durch.
"""

import uuid
from typing import Final

from sqlalchemy import ColumnElement

from app.kern.texte import REGISTER, Texttabelle
from app.module.liquiditaet.db.modelle import TEXTE, Liquiditaetsstand


def _stand_im_haushalt(haushalt_id: uuid.UUID) -> ColumnElement[bool]:
    return Liquiditaetsstand.haushalt_id == haushalt_id


STAND: Final = Texttabelle(
    kennung="liquiditaet.liquiditaetsstand",
    modell=Liquiditaetsstand,
    spalten=TEXTE,
    haushalt=_stand_im_haushalt,
)

REGISTER.melde_an(STAND)
