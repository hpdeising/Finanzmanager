# SPDX-License-Identifier: AGPL-3.0-or-later
"""Anmeldung verschlüsselter Datensätze beim Kern (CLAUDE.md, Modulgrenzen; E-52).

Was ein Modul mit dem DEK verschlüsselt, etwa den gemerkten Absender der Schreiben, kennt nur
das Modul. Für den Schlüsselwechsel meldet es eine Funktion an, die alle Datensätze eines
Haushalts mit der alten Schlüsselversion mit dem neuen DEK neu verschlüsselt. Der Kern ruft sie
in jedem Abschnitt des Wechsels auf; sie muss deshalb wiederholbar sein und nur Datensätze der
alten Version anfassen. Was sich nicht öffnen lässt, bleibt, wie es ist: Es gilt dem Modul
ohnehin als nicht gespeichert.
"""

import re
import uuid
from collections.abc import Callable
from typing import Final

from sqlalchemy.orm import Session

from app.kern.sicherheit.schluesselbund import Schluesselbund

Neuverschluesselung = Callable[[Session, uuid.UUID, Schluesselbund], None]
"""(Session, Haushalt, Schlüsselbund mit altem und neuem DEK) → nichts; committet nicht."""

KENNUNG: Final = re.compile(r"[a-z_]+\.[a-z0-9_]+")


class Datensatzregister:
    """Angemeldete Neuverschlüsselungen; dieselbe Anmeldung zweimal ist harmlos."""

    def __init__(self) -> None:
        self._funktionen: dict[str, Neuverschluesselung] = {}

    def melde_an(self, kennung: str, funktion: Neuverschluesselung) -> None:
        """``kennung`` hat die Form ``<modul>.<name>`` (E-17)."""
        if KENNUNG.fullmatch(kennung) is None:
            msg = "Kennung muss die Form <modul>.<name> haben (Kleinbuchstaben, Ziffern, _)."
            raise ValueError(msg)
        vorhanden = self._funktionen.get(kennung)
        if vorhanden is not None and vorhanden is not funktion:
            msg = f"Unter {kennung} ist schon eine andere Neuverschlüsselung angemeldet."
            raise ValueError(msg)
        self._funktionen[kennung] = funktion

    def kennungen(self) -> tuple[str, ...]:
        return tuple(sorted(self._funktionen))

    def funktionen(self) -> tuple[Neuverschluesselung, ...]:
        return tuple(self._funktionen[k] for k in sorted(self._funktionen))


REGISTER: Final = Datensatzregister()
