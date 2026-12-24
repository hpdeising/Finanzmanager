# SPDX-License-Identifier: AGPL-3.0-or-later
"""Verschlüsselte Texte in Tabellen des Kerns (Fachkonzept 11.1, E-62).

- ``chat_einrichtung``: der API-Schlüssel einer Person für den Chat in der Akte (E-66). Die Zeile
  gehört zu genau einem Benutzer und trägt dessen ID als Primärschlüssel; die Zusatzdaten nennen
  damit Benutzer und Zweck, und der Schlüssel öffnet sich nicht unter einer anderen Person.
"""

import uuid
from typing import Final

from sqlalchemy import ColumnElement, select

from app.kern.sicherheit.modelle import Benutzer, ChatEinrichtung
from app.kern.texte.register import REGISTER, Texttabelle


def _einrichtung_im_haushalt(haushalt_id: uuid.UUID) -> ColumnElement[bool]:
    return ChatEinrichtung.benutzer_id.in_(
        select(Benutzer.id).where(Benutzer.haushalt_id == haushalt_id)
    )


CHAT_EINRICHTUNG: Final = Texttabelle(
    kennung="kern.chat_einrichtung",
    modell=ChatEinrichtung,
    spalten=("schluessel",),
    haushalt=_einrichtung_im_haushalt,
)

REGISTER.melde_an(CHAT_EINRICHTUNG)
