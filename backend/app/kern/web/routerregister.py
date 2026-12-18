# SPDX-License-Identifier: AGPL-3.0-or-later
"""Anmeldung der API-Router von Modulen beim Kern (CLAUDE.md, Modulgrenzen).

Ein Modul meldet seine Router hier an, wie seine Dashboard-Widgets (Fachkonzept Kap. 10). Die
Web-API lädt die Module über ``lade_module()`` und bindet die angemeldeten Router ein, jeden nur
mit Anmeldung (Fachkonzept 11.1). Weder Kern noch API kennen dabei einen Modulnamen; die
Abhängigkeit zeigt vom Modul zum Kern.
"""

import re
from dataclasses import dataclass, field
from typing import Final

from fastapi import APIRouter

KENNUNG: Final = re.compile(r"[a-z_]+\.[a-z_]+")


@dataclass(frozen=True, slots=True)
class Modulrouter:
    """Ein Router: ``kennung`` ist ``<modul>.<name>``; eingebunden wird nach ``reihenfolge``.

    Die Reihenfolge bestimmt die Reihenfolge der Pfade in der OpenAPI-Beschreibung, aus der die
    Oberfläche ihre Typen erzeugt.
    """

    kennung: str
    # Router vergleichen sich in Starlette nach ihren Routen; zwei leere wären gleich. Das
    # Register vergleicht deshalb ihre Identität.
    router: APIRouter = field(compare=False)
    reihenfolge: int

    def __post_init__(self) -> None:
        if KENNUNG.fullmatch(self.kennung) is None:
            msg = "Kennung muss die Form <modul>.<name> haben (Kleinbuchstaben, Unterstrich)."
            raise ValueError(msg)
        if not self.router.prefix.startswith("/api/"):
            msg = "Ein Router eines Moduls muss unter /api/ liegen."
            raise ValueError(msg)


class Routerregister:
    """Angemeldete Router; dieselbe Anmeldung zweimal ist harmlos, eine andere ein Fehler."""

    def __init__(self) -> None:
        self._router: dict[str, Modulrouter] = {}

    def melde_an(self, eintrag: Modulrouter) -> None:
        vorhanden = self._router.get(eintrag.kennung)
        if vorhanden is not None and (
            vorhanden.router is not eintrag.router or vorhanden.reihenfolge != eintrag.reihenfolge
        ):
            msg = f"Ein anderer Router ist unter {eintrag.kennung} schon angemeldet."
            raise ValueError(msg)
        self._router[eintrag.kennung] = eintrag

    def router(self) -> tuple[Modulrouter, ...]:
        """Alle Router nach Reihenfolge, bei Gleichstand nach Kennung."""
        return tuple(sorted(self._router.values(), key=lambda r: (r.reihenfolge, r.kennung)))


# Das Register der laufenden Anwendung; Module melden sich beim Laden an.
REGISTER: Final = Routerregister()

__all__ = ["REGISTER", "Modulrouter", "Routerregister"]
