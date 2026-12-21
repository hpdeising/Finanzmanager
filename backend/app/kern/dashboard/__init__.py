# SPDX-License-Identifier: AGPL-3.0-or-later
"""Registrierung der Dashboard-Widgets (Fachkonzept Kap. 10).

Widgets sind registrierte Komponenten mit eigener API-Abfrage. Ein Modul meldet seine Widgets
beim Kern an (CLAUDE.md, Modulgrenzen); das Dashboard kennt keine Fachlogik und wird für ein
neues Widget nicht geändert. Die Oberfläche fragt die Liste ab und zeigt die Widgets, für die
ein Modul eine Komponente registriert hat.
"""

import re
from dataclasses import dataclass
from typing import Final

KENNUNG: Final = re.compile(r"[a-z_]+\.[a-z_]+")


@dataclass(frozen=True, slots=True)
class Widget:
    """Ein Widget: ``kennung`` ist ``<modul>.<name>`` (E-17), ``pfad`` die eigene Abfrage.

    ``breit`` meldet ein Widget mit breiter Tabelle; die Übersicht gibt ihm im Raster zwei
    Spalten, wo zwei nebeneinander passen. Das Modul entscheidet das bei der Anmeldung, weil der
    Rahmen des Dashboards kein Modul kennt.
    """

    kennung: str
    titel: str
    pfad: str
    reihenfolge: int
    breit: bool = False

    def __post_init__(self) -> None:
        if KENNUNG.fullmatch(self.kennung) is None:
            msg = "Kennung muss die Form <modul>.<name> haben (Kleinbuchstaben, Unterstrich)."
            raise ValueError(msg)
        if not self.pfad.startswith("/api/"):
            msg = "Pfad der Abfrage muss unter /api/ liegen."
            raise ValueError(msg)


class Widgetregister:
    """Angemeldete Widgets; dieselbe Anmeldung zweimal ist harmlos, eine andere ein Fehler."""

    def __init__(self) -> None:
        self._widgets: dict[str, Widget] = {}

    def melde_an(self, widget: Widget) -> None:
        vorhanden = self._widgets.get(widget.kennung)
        if vorhanden is not None and vorhanden != widget:
            msg = f"Ein anderes Widget ist unter {widget.kennung} schon angemeldet."
            raise ValueError(msg)
        self._widgets[widget.kennung] = widget

    def widgets(self) -> tuple[Widget, ...]:
        """Alle Widgets nach Reihenfolge, bei Gleichstand nach Kennung."""
        return tuple(sorted(self._widgets.values(), key=lambda w: (w.reihenfolge, w.kennung)))


# Das Register der laufenden Anwendung; Module melden sich beim Import an.
REGISTER: Final = Widgetregister()

__all__ = ["REGISTER", "Widget", "Widgetregister"]
