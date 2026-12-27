# SPDX-License-Identifier: AGPL-3.0-or-later
"""Anbindung von Sprachmodellen für den Chat in der Akte (Fachkonzept 11.1, E-66).

Der Kern kennt hier nur Anbieter, Netz und Einrichtung der Person, keine Akten. Den Ablauf des
Gesprächs mit den Werkzeugen steuert das Fachmodul. Ausgehende Verbindungen baut im ganzen
Programm nur ``netz`` auf, auch für den Kursabruf im Depot (E-73).
"""

from typing import Final

from app.kern.sprachmodell.anthropic import Anthropic
from app.kern.sprachmodell.chat_completions import ChatCompletions
from app.kern.sprachmodell.fehler import MELDUNGEN, AnbieterError, Fehlerart
from app.kern.sprachmodell.gespraech import (
    ADRESSEN,
    ANBIETER,
    PDF_ANBIETER,
    Adapter,
    Anbieter,
    Anlage,
    Beitrag,
    Ereignis,
    Ergebnisse,
    Grund,
    Modell,
    ModellText,
    PersonText,
    Schluss,
    Schritt,
    TextStueck,
    Werkzeugangabe,
    Werkzeugaufruf,
    Werkzeugergebnis,
    Ziel,
)
from app.kern.sprachmodell.netz import Ausgang, Grenzen, Leitung, Netzregel, pruefe_adresse
from app.kern.sprachmodell.openai import OpenAI

_CHAT_COMPLETIONS: Final = ChatCompletions()
ADAPTER: Final[dict[Anbieter, Adapter]] = {
    "anthropic": Anthropic(),
    "google": _CHAT_COMPLETIONS,
    "mistral": _CHAT_COMPLETIONS,
    "openai": OpenAI(),
    "anderer": _CHAT_COMPLETIONS,
}

__all__ = [
    "ADAPTER",
    "ADRESSEN",
    "ANBIETER",
    "MELDUNGEN",
    "PDF_ANBIETER",
    "Adapter",
    "Anbieter",
    "AnbieterError",
    "Anlage",
    "Ausgang",
    "Beitrag",
    "Ereignis",
    "Ergebnisse",
    "Fehlerart",
    "Grenzen",
    "Grund",
    "Leitung",
    "Modell",
    "ModellText",
    "Netzregel",
    "PersonText",
    "Schluss",
    "Schritt",
    "TextStueck",
    "Werkzeugangabe",
    "Werkzeugaufruf",
    "Werkzeugergebnis",
    "Ziel",
    "pruefe_adresse",
]
