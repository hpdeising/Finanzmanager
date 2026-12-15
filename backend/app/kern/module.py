# SPDX-License-Identifier: AGPL-3.0-or-later
"""Module für Befehle des Kerns laden (CLAUDE.md, Modulgrenzen; Fachkonzept 11.1, E-62).

Module melden sich beim Import beim Kern an, etwa mit ihren verschlüsselten Texten. In der
Anwendung importiert die API-Schicht alle Module. Befehle des Kerns, die ohne die Anwendung
laufen, wie die Wiederherstellung im Dienst ``werkzeug``, brauchen diese Anmeldungen ebenfalls;
der Kern darf die Module aber nicht importieren.

Deshalb nennt jedes Modul in ``pyproject.toml`` unter
``[project.entry-points."finanzmanager.module"]`` das Python-Modul, das seine Anmeldungen beim
Kern enthält. ``lade_module`` lädt diese Einträge über die Paketmetadaten. Der Kern kennt dabei
keinen Modulnamen; die Abhängigkeit zeigt weiter vom Modul zum Kern.
"""

from importlib.metadata import entry_points
from typing import Final

GRUPPE: Final = "finanzmanager.module"


def lade_module() -> tuple[str, ...]:
    """Anmeldungen aller installierten Module laden; liefert ihre Namen."""
    geladen: list[str] = []
    for eintrag in sorted(entry_points(group=GRUPPE), key=lambda e: e.name):
        eintrag.load()
        geladen.append(eintrag.name)
    return tuple(geladen)
