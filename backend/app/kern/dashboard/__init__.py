# SPDX-License-Identifier: AGPL-3.0-or-later
"""Registrierung der Dashboard-Widgets (Fachkonzept Kap. 10).

Widgets sind registrierte Komponenten mit eigener API-Abfrage. Ein Modul meldet seine Widgets
beim Kern an (CLAUDE.md, Modulgrenzen); das Dashboard kennt keine Fachlogik und wird für ein
neues Widget nicht geändert. Die Oberfläche fragt die Liste ab und zeigt die Widgets, für die
ein Modul eine Komponente registriert hat.

Jedes Widget meldet einen Bereich an; nur danach ordnet die Übersicht (Kap. 10, Festlegung vom
22.12.2026). Sie gehört der ganzen Finanzverwaltung: Was nur ein Modul betrifft, steht im Bereich
``modul`` in der Gruppe dieses Moduls. Ein Widget kann eine Bedingung nennen, unter der es für
eine Person erscheint (E-83).
"""

import re
from collections.abc import Callable
from dataclasses import dataclass
from enum import StrEnum
from typing import Final

from app.kern.austausch import Blick

KENNUNG: Final = re.compile(r"[a-z_]+\.[a-z_]+")


class Bereich(StrEnum):
    """Bereiche der Übersicht in ihrer Reihenfolge (Fachkonzept Kap. 10).

    ``aufgaben``, ``verlauf`` und ``tabelle`` stehen links, ``lage``, ``modul`` und
    ``system`` rechts; in einer Spalte stehen sie in dieser Reihenfolge untereinander.
    """

    AUFGABEN = "aufgaben"
    VERLAUF = "verlauf"
    TABELLE = "tabelle"
    LAGE = "lage"
    MODUL = "modul"
    SYSTEM = "system"


_RANG: Final = {bereich: rang for rang, bereich in enumerate(Bereich)}


@dataclass(frozen=True, slots=True)
class Widget:
    """Ein Widget: ``kennung`` ist ``<modul>.<name>`` (E-17), ``pfad`` die eigene Abfrage.

    ``bereich`` ordnet das Widget in der Übersicht ein; das Modul entscheidet das bei der
    Anmeldung, weil der Rahmen des Dashboards kein Modul kennt. ``modulname`` ist die Überschrift
    der Gruppe des Moduls; ihn nennt jedes Widget im Bereich ``modul`` und nur dort.

    ``erscheint`` entscheidet je Person, ob das Widget in der Übersicht steht; ohne Angabe steht es
    immer dort. Die Übersicht wartet darauf, die Antwort muss also schnell sein.
    """

    kennung: str
    titel: str
    pfad: str
    reihenfolge: int
    bereich: Bereich
    modulname: str | None = None
    erscheint: Callable[[Blick], bool] | None = None

    def __post_init__(self) -> None:
        if KENNUNG.fullmatch(self.kennung) is None:
            msg = "Kennung muss die Form <modul>.<name> haben (Kleinbuchstaben, Unterstrich)."
            raise ValueError(msg)
        if not self.pfad.startswith("/api/"):
            msg = "Pfad der Abfrage muss unter /api/ liegen."
            raise ValueError(msg)
        if (self.bereich is Bereich.MODUL) != bool(self.modulname):
            msg = "Den Modulnamen nennt ein Widget im Bereich modul, und nur dort."
            raise ValueError(msg)

    @property
    def modul(self) -> str:
        """Erster Teil der Kennung."""
        return self.kennung.partition(".")[0]


class Widgetregister:
    """Angemeldete Widgets; dieselbe Anmeldung zweimal ist harmlos, eine andere ein Fehler."""

    def __init__(self) -> None:
        self._widgets: dict[str, Widget] = {}

    def melde_an(self, widget: Widget) -> None:
        vorhanden = self._widgets.get(widget.kennung)
        if vorhanden is not None and vorhanden != widget:
            msg = f"Ein anderes Widget ist unter {widget.kennung} schon angemeldet."
            raise ValueError(msg)
        if widget.modulname is not None and any(
            w.modul == widget.modul and w.modulname not in (None, widget.modulname)
            for w in self._widgets.values()
        ):
            msg = f"Das Modul {widget.modul} ist schon unter einem anderen Namen angemeldet."
            raise ValueError(msg)
        self._widgets[widget.kennung] = widget

    def widgets(self) -> tuple[Widget, ...]:
        """Alle Widgets nach Bereich, darin nach Reihenfolge, bei Gleichstand nach Kennung.

        Im Bereich ``modul`` bleiben die Widgets eines Moduls beisammen; vorn steht das Modul mit
        der kleinsten Reihenfolge.
        """
        gruppen: dict[str, int] = {}
        for w in self._widgets.values():
            if w.bereich is Bereich.MODUL:
                gruppen[w.modul] = min(w.reihenfolge, gruppen.get(w.modul, w.reihenfolge))

        def schluessel(w: Widget) -> tuple[int, int, str, int, str]:
            rang, modul = (gruppen[w.modul], w.modul) if w.bereich is Bereich.MODUL else (0, "")
            return (_RANG[w.bereich], rang, modul, w.reihenfolge, w.kennung)

        return tuple(sorted(self._widgets.values(), key=schluessel))


# Das Register der laufenden Anwendung; Module melden sich beim Import an.
REGISTER: Final = Widgetregister()

__all__ = ["REGISTER", "Bereich", "Widget", "Widgetregister"]
