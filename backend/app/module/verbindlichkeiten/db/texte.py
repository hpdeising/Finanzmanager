# SPDX-License-Identifier: AGPL-3.0-or-later
"""Verschlüsselte Texte des Moduls, angemeldet beim Kern (Fachkonzept 11.1, E-62).

Schlüsselwechsel (E-52) und Stichprobe der Wiederherstellung (E-44) gehen diese Liste durch.

- ``akte``: Rechtsgrund, Notiz und Einschätzung der Akte (E-57), eine Schlüsselversion für
  alle drei.
- ``absender``: der gemerkte Absender der Schreiben (Kap. 9, E-47), eine Zeile je Benutzer.
  Bestand aus der Zeit vor E-62 ist mit dem Zweck
  ``verbindlichkeiten/absender/<Benutzer>/<Version>`` verschlüsselt, ohne Spalte in den
  Zusatzdaten; er bleibt lesbar und kommt beim nächsten Merken oder Schlüsselwechsel ins neue
  Format.
"""

import uuid
from typing import Final

from sqlalchemy import ColumnElement, select

from app.kern.sicherheit import Benutzer
from app.kern.texte import REGISTER, Texttabelle
from app.module.verbindlichkeiten.db.modelle import AKTENTEXTE, Absender, Akte


def _absender_im_haushalt(haushalt_id: uuid.UUID) -> ColumnElement[bool]:
    return Absender.benutzer_id.in_(select(Benutzer.id).where(Benutzer.haushalt_id == haushalt_id))


def _akte_im_haushalt(haushalt_id: uuid.UUID) -> ColumnElement[bool]:
    return Akte.haushalt_id == haushalt_id


def _absender_altes_format(zeile: str, version: int) -> str:
    return f"verbindlichkeiten/absender/{zeile}/{version}"


AKTE: Final = Texttabelle(
    kennung="verbindlichkeiten.akte",
    modell=Akte,
    spalten=tuple(AKTENTEXTE),
    haushalt=_akte_im_haushalt,
)

ABSENDER: Final = Texttabelle(
    kennung="verbindlichkeiten.absender",
    modell=Absender,
    spalten=("inhalt",),
    haushalt=_absender_im_haushalt,
    altes_format=_absender_altes_format,
)

REGISTER.melde_an(AKTE)
REGISTER.melde_an(ABSENDER)
