# SPDX-License-Identifier: AGPL-3.0-or-later
"""Chat in der Akte mit einem Sprachmodell nach Wahl der Person (Fachkonzept 11.1, E-66; M9d).

- ``anweisung.md``: die feste Anweisung an das Modell; der Server ergänzt nur das Datum.
- ``werkzeuge``: bindet die Werkzeuge des MCP-Servers an die Akte des Gesprächs.
- ``verlauf``: Gespräche und Nachrichten, verschlüsselt mit dem DEK.
- ``ablauf``: eine Antwort des Modells mit ihren Werkzeugrunden.
"""

from datetime import date
from pathlib import Path
from typing import Final

_DATEI: Final = Path(__file__).with_name("anweisung.md")


def anweisung(heute: date) -> str:
    """Feste Anweisung aus ``anweisung.md`` mit dem heutigen Datum, sonst nichts."""
    return f"{_DATEI.read_text(encoding='utf-8').strip()}\n\nHeute ist der {heute:%d.%m.%Y}."
