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

Findet ``lade_module`` keinen Eintrag, ist das Backend-Paket nicht richtig installiert. Dann
scheitert es laut, statt ohne Fachmodul weiterzulaufen.
"""

from importlib.metadata import entry_points
from typing import Final

GRUPPE: Final = "finanzmanager.module"


class ModuleFehlenError(RuntimeError):
    """Kein Modul der Gruppe ``finanzmanager.module`` ist installiert."""


def lade_module() -> tuple[str, ...]:
    """Anmeldungen aller installierten Module laden; liefert ihre Namen.

    Raises:
        ModuleFehlenError: wenn kein Modul der Gruppe ``finanzmanager.module`` installiert ist.
    """
    eintraege = sorted(entry_points(group=GRUPPE), key=lambda e: e.name)
    if not eintraege:
        msg = (
            f"Es ist kein Modul der Gruppe {GRUPPE} installiert; ohne Fachmodul läuft der"
            " Finanzmanager nicht. Bitte das Backend-Paket neu installieren, in der"
            " Entwicklungsumgebung im Ordner backend mit „uv sync“."
        )
        raise ModuleFehlenError(msg)
    geladen: list[str] = []
    for eintrag in eintraege:
        eintrag.load()
        geladen.append(eintrag.name)
    return tuple(geladen)
