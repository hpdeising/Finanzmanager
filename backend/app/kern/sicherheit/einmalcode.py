# SPDX-License-Identifier: AGPL-3.0-or-later
"""Einmalcode für die Einrichtung des Haushalts (Fachkonzept 11.1, 11.2).

Bis der Haushalt eingerichtet ist, kann jeder, der die Oberfläche erreicht, ihn einrichten und
damit den Zugang anlegen. Deshalb verlangt die Einrichtung einen Code, den ``install.sh`` und
``ausprobieren.sh`` erzeugen, in die ``.env`` schreiben und nur im Terminal anzeigen. Der
Server liest ihn aus ``FINANZMANAGER_EINMALCODE``. Er gilt, bis der Haushalt eingerichtet ist;
danach lehnt der Server jede weitere Einrichtung ab, der Code verfällt damit.

Der Code erscheint in keiner Antwort und in keinem Protokoll. Er hat 60 Bit (zwölf Zeichen aus
32); Raten lohnt nicht, eine Sperre nach Fehlversuchen ist deshalb nicht nötig.
"""

import hmac
from typing import Final

EINMALCODE_VARIABLE: Final = "FINANZMANAGER_EINMALCODE"
MINDESTLAENGE_EINMALCODE: Final = 12


class EinmalcodeFehltError(Exception):
    """Der Server hat keinen brauchbaren Einmalcode; die Einrichtung bleibt gesperrt."""


def _normalform(code: str) -> str:
    """Wie im Terminal angezeigt oder abgeschrieben: Gruppen, Leerzeichen und Kleinbuchstaben
    zählen nicht."""
    return "".join(zeichen for zeichen in code.upper() if zeichen not in " -")


def einmalcode_stimmt(eingabe: str, erwartet: str | None) -> bool:
    """Prüft den eingegebenen Einmalcode in konstanter Zeit gegen den des Servers.

    Fehlt der Code des Servers oder ist er kürzer als zwölf Zeichen, wirft die Funktion
    ``EinmalcodeFehltError``: Ohne brauchbaren Code nimmt der Server keine Einrichtung an,
    statt sie jedem zu öffnen.
    """
    soll = _normalform(erwartet or "")
    if len(soll) < MINDESTLAENGE_EINMALCODE:
        raise EinmalcodeFehltError
    return hmac.compare_digest(_normalform(eingabe).encode(), soll.encode())
