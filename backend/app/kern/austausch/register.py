# SPDX-License-Identifier: AGPL-3.0-or-later
"""Register der Schnittstellen zwischen Modulen (Fachkonzept Kap. 4.6, E-72).

Ein Modul meldet sich mit einer Kennung ``<modul>.<name>`` an. Wer eine Schnittstelle nutzt,
fragt ihr Register und kennt das andere Modul nicht (E-17).
"""

import re
from dataclasses import dataclass, field
from typing import Final, Protocol

from sqlalchemy.orm import Session

from app.kern.sicherheit import Person, Schluesselbund
from app.kern.stammdaten import Stammdaten

KENNUNG: Final = re.compile(r"[a-z_]+\.[a-z_]+")


@dataclass(frozen=True, slots=True)
class Blick:
    """Für wen eine Schnittstelle abgefragt wird, mit allem, was ein Modul dafür braucht.

    Jedes Modul liefert nur, was ``person`` nach Betriebsart, Eigentum und Freigaben sehen darf.
    """

    session: Session
    person: Person
    bund: Schluesselbund = field(repr=False)
    stammdaten: Stammdaten


class Angemeldet(Protocol):
    """Was sich anmelden lässt: eine Kennung und ein Platz in der Reihenfolge."""

    @property
    def kennung(self) -> str: ...

    @property
    def reihenfolge(self) -> int: ...


def pruefe_kennung(kennung: str) -> None:
    """Raises:
    ValueError: wenn die Kennung nicht die Form ``<modul>.<name>`` hat.
    """
    if KENNUNG.fullmatch(kennung) is None:
        msg = "Kennung muss die Form <modul>.<name> haben (Kleinbuchstaben, Unterstrich)."
        raise ValueError(msg)


class Register[T: Angemeldet]:
    """Angemeldete Einträge; dieselbe Anmeldung zweimal ist harmlos, eine andere ein Fehler."""

    def __init__(self) -> None:
        self._eintraege: dict[str, T] = {}

    def melde_an(self, eintrag: T) -> None:
        pruefe_kennung(eintrag.kennung)
        vorhanden = self._eintraege.get(eintrag.kennung)
        if vorhanden is not None and vorhanden != eintrag:
            msg = f"Unter {eintrag.kennung} ist schon etwas anderes angemeldet."
            raise ValueError(msg)
        self._eintraege[eintrag.kennung] = eintrag

    def finde(self, kennung: str) -> T | None:
        return self._eintraege.get(kennung)

    def alle(self) -> tuple[T, ...]:
        """Alle Einträge nach Reihenfolge, bei Gleichstand nach Kennung."""
        return tuple(sorted(self._eintraege.values(), key=lambda e: (e.reihenfolge, e.kennung)))
