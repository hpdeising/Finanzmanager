# SPDX-License-Identifier: AGPL-3.0-or-later
"""Treffer der letzten Suche, kurz im Speicher (Fachkonzept 11.1, E-73).

„Kurs testen“ braucht die Währung einer Kennung. Kommt sie aus einer Suche, ist sie schon bekannt
und kostet keine zweite Abfrage. Der Browser schickt nur die Kennung; was die Quelle dazu nannte,
weiß der Server selbst. Jede Person hat nur ihre eigenen Treffer, je Quelle. Das Backend läuft in
einem Prozess, deshalb genügt der Speicher; nach einem Neustart fragt der Test wieder zweimal.
"""

import time
import uuid
from collections.abc import Iterable
from dataclasses import dataclass, field
from typing import Final

from app.module.depot.db import Quellenart
from app.module.depot.kursabruf.quelle import Treffer

GILT_SEKUNDEN: Final = 15 * 60
HOECHSTENS: Final = 500
"""So viele Treffer je Person; danach fallen die ältesten weg."""


@dataclass(frozen=True, slots=True)
class _Eintrag:
    bis: int
    treffer: Treffer = field(repr=False)


_GEMERKT: Final[dict[uuid.UUID, dict[tuple[Quellenart, str], _Eintrag]]] = {}


def _jetzt() -> int:
    return time.monotonic_ns() // 1_000_000_000


def _raeume_auf() -> None:
    jetzt = _jetzt()
    for person, eintraege in list(_GEMERKT.items()):
        gueltig = {k: e for k, e in list(eintraege.items()) if e.bis > jetzt}
        if gueltig:
            _GEMERKT[person] = gueltig
        else:
            _GEMERKT.pop(person, None)


def merke(benutzer_id: uuid.UUID, quelle: Quellenart, treffer: Iterable[Treffer]) -> None:
    """Treffer einer Suche dieser Person merken; abgelaufene aller Personen verschwinden."""
    _raeume_auf()
    eintraege = dict(_GEMERKT.get(benutzer_id, {}))
    bis = _jetzt() + GILT_SEKUNDEN
    for t in treffer:
        eintraege.pop((quelle, t.kennung), None)
        eintraege[quelle, t.kennung] = _Eintrag(bis, t)
    if eintraege:
        _GEMERKT[benutzer_id] = dict(list(eintraege.items())[-HOECHSTENS:])


def gemerkter(benutzer_id: uuid.UUID, quelle: Quellenart, kennung: str | None) -> Treffer | None:
    """Was die Quelle dieser Person zu der Kennung zuletzt genannt hat."""
    _raeume_auf()
    eintrag = _GEMERKT.get(benutzer_id, {}).get((quelle, kennung or ""))
    return None if eintrag is None else eintrag.treffer


def vergiss(benutzer_id: uuid.UUID) -> None:
    """Beim Entfernen und bei jeder neuen Einrichtung."""
    _GEMERKT.pop(benutzer_id, None)
