# SPDX-License-Identifier: AGPL-3.0-or-later
"""Schreiben zur Akte mit einem Sprachmodell auslesen (Fachkonzept 11.1, E-67; M9e).

- ``anweisung.md``: die feste Anweisung an das Modell; der Server ergänzt nichts.
- ``eingang``: was von einem Dokument gesendet wird: sein Text oder die Datei.
- ``antwort``: das Schema der Antwort und seine Prüfung.
- ``ablage``: geprüfte Ergebnisse, verschlüsselt mit dem DEK.
- ``abgleich``: Vergleich mit den Werten der Akte, Summe und mögliche Dubletten.
- ``lauf``: ein Aufruf des Modells nach der Freigabe der Person.

Nichts davon trägt etwas in die Akte ein; das tut erst die Person (S5, ``api.auslesen``).
"""

from pathlib import Path
from typing import Final

_DATEI: Final = Path(__file__).with_name("anweisung.md")


def anweisung() -> str:
    """Feste Anweisung aus ``anweisung.md``."""
    return _DATEI.read_text(encoding="utf-8").strip()
