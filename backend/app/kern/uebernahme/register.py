# SPDX-License-Identifier: AGPL-3.0-or-later
"""Abschnitte des Übernahmepakets, die Module beim Kern anmelden (Fachkonzept Kap. 8, E-63).

Fachlogik bleibt in den Modulen: Der Kern liest Archiv und ``paket.json``, prüft den Rahmen und
reicht jeden Abschnitt an das Modul, das ihn angemeldet hat. Module melden ihre Abschnitte beim
Import an wie ihre Router; geladen werden sie über ``lade_module()``. Ein Feld auf oberster
Ebene, das kein Modul angemeldet hat, bricht ab.

Ein Abschnitt nennt:

- ``feld``: den Namen auf oberster Ebene von ``paket.json``, etwa ``akten``;
- ``modell``: das Pydantic-Modell seines Werts (für Listen ein ``RootModel``). Daraus prüft der
  Kern den Abschnitt und setzt das Schema des Pakets zusammen;
- ``einheiten``: zerlegt den geprüften Wert in Einheiten. Je Einheit führt der Kern eine
  Transaktion; scheitert eine, bleiben die übrigen. Bei Verbindlichkeiten ist die Einheit die
  Akte;
- ``nach``: Abschnitte, deren Einheiten vorher laufen müssen, etwa ``("glaeubiger",)`` für die
  Akten. Benannt wird das Feld im Paket, nicht das Modul: So hängen Module nur am Format,
  nicht aneinander;
- ``pflicht``: ob das Feld im Paket stehen muss.

Eine Einheit liefert ``Ausgang.UEBERNOMMEN`` oder ``Ausgang.UEBERSPRUNGEN`` (etwa, weil ihr
Herkunftsschlüssel schon übernommen ist) und meldet ein Scheitern mit ``EinheitGescheitertError``.
"""

import re
from collections.abc import Callable, Iterable
from dataclasses import dataclass, field
from typing import Any, Final

from pydantic import BaseModel

from app.kern.uebernahme.bericht import Ausgang
from app.kern.uebernahme.kontext import Kontext

FELD: Final = re.compile(r"[a-z][a-z_]*")
RAHMEN: Final = frozenset({"format", "fassung"})


def zeiger(*teile: str | int) -> str:
    """JSON-Pointer nach RFC 6901 aus Feldnamen und Positionen, etwa ``/akten/0``."""
    return "".join("/" + str(teil).replace("~", "~0").replace("/", "~1") for teil in teile)


@dataclass(frozen=True, slots=True)
class Einheit:
    """Was in einer Transaktion übernommen wird, mit Stelle im Paket und Herkunftsschlüssel."""

    zeiger: str
    uebernimm: Callable[[Kontext], Ausgang] = field(compare=False)
    schluessel: str | None = None


@dataclass(frozen=True, slots=True)
class Abschnitt[M: BaseModel]:
    """Ein Feld auf oberster Ebene von ``paket.json`` und das Modul, das es übernimmt."""

    feld: str
    modell: type[M]
    einheiten: Callable[[M], Iterable[Einheit]] = field(compare=False)
    nach: tuple[str, ...] = ()
    pflicht: bool = False

    def __post_init__(self) -> None:
        if not FELD.fullmatch(self.feld) or self.feld in RAHMEN:
            msg = f"Ungültiges Feld für einen Abschnitt: {self.feld!r}"
            raise ValueError(msg)
        if self.feld in self.nach:
            msg = f"Der Abschnitt {self.feld} kann nicht nach sich selbst laufen."
            raise ValueError(msg)


class Abschnittsregister:
    """Angemeldete Abschnitte; ``abschnitte()`` liefert sie in der Reihenfolge des Laufs."""

    def __init__(self) -> None:
        self._abschnitte: dict[str, Abschnitt[Any]] = {}

    def melde_an(self, abschnitt: Abschnitt[Any]) -> None:
        """Abschnitt anmelden; dasselbe Feld zweimal geht nur mit demselben Abschnitt.

        Raises:
            ValueError: wenn ein anderer Abschnitt dasselbe Feld schon angemeldet hat.
        """
        vorhanden = self._abschnitte.get(abschnitt.feld)
        if vorhanden is not None and vorhanden is not abschnitt:
            msg = f"Das Feld {abschnitt.feld} ist schon angemeldet."
            raise ValueError(msg)
        self._abschnitte[abschnitt.feld] = abschnitt

    def abschnitte(self) -> tuple[Abschnitt[Any], ...]:
        """Alle Abschnitte so geordnet, dass jeder nach denen läuft, die er unter ``nach`` nennt.

        Unter sonst Gleichen entscheidet der Name des Felds; so ist die Reihenfolge fest.

        Raises:
            ValueError: wenn ``nach`` ein Feld ohne Abschnitt nennt oder einen Kreis bildet.
        """
        offen = dict(self._abschnitte)
        for abschnitt in offen.values():
            unbekannt = sorted(set(abschnitt.nach) - offen.keys())
            if unbekannt:
                msg = f"Der Abschnitt {abschnitt.feld} läuft nach unbekannten: {unbekannt}"
                raise ValueError(msg)
        geordnet: list[Abschnitt[Any]] = []
        erledigt: set[str] = set()
        while offen:
            bereit = sorted(f for f, a in offen.items() if erledigt.issuperset(a.nach))
            if not bereit:
                msg = f"Die Abschnitte {sorted(offen)} warten im Kreis aufeinander."
                raise ValueError(msg)
            geordnet.append(offen.pop(bereit[0]))
            erledigt.add(bereit[0])
        return tuple(geordnet)


REGISTER: Final = Abschnittsregister()
