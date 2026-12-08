# SPDX-License-Identifier: AGPL-3.0-or-later
"""Schreiben V-01 bis V-06 (Fachkonzept Kap. 9).

Ein Schreiben entsteht als Word-Dokument aus der Vorlage und auf Wunsch als PDF. Es wird nur
heruntergeladen, nicht gespeichert, und erzeugt kein Ereignis; versendet der Nutzer es, erfasst
er das Ereignis selbst (Entscheidung vom 06.12.2026).

Den Absender merkt sich das Programm nur auf Wunsch, verschlüsselt am Benutzer (E-47).
"""

from app.module.verbindlichkeiten.schreiben.absender import (
    lies_absender,
    merke_absender,
    vergiss_absender,
)
from app.module.verbindlichkeiten.schreiben.katalog import (
    SCHREIBEN,
    V06_HINWEIS,
    Empfaengerart,
    Feld,
    Feldtyp,
    Schreibenart,
    schreibenart,
)
from app.module.verbindlichkeiten.schreiben.kontext import Aktenangaben, Postanschrift, kontext
from app.module.verbindlichkeiten.schreiben.vorbelegung import (
    Empfaengervorschlag,
    Vorbelegung,
    aus_freitext,
    vorbelegung,
)

__all__ = [
    "SCHREIBEN",
    "V06_HINWEIS",
    "Aktenangaben",
    "Empfaengerart",
    "Empfaengervorschlag",
    "Feld",
    "Feldtyp",
    "Postanschrift",
    "Schreibenart",
    "Vorbelegung",
    "aus_freitext",
    "kontext",
    "lies_absender",
    "merke_absender",
    "schreibenart",
    "vergiss_absender",
    "vorbelegung",
]
