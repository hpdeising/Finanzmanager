# SPDX-License-Identifier: AGPL-3.0-or-later
"""Reihenfolge der Vorgänge eines Tages nach dem Zeitpunkt im Merkmal (Fachkonzept Kap. 5.7,
E-74).

Das Merkmal einer Auszugszeile (``kern.import_``) beginnt nach der Vorlage mit Zeitpunkt und
Kürzel.
"""

from collections import defaultdict
from collections.abc import Iterable
from dataclasses import dataclass
from datetime import date, datetime

from app.kern.import_ import merkmalsangabe


def zeitpunkt(merkmal: str) -> datetime:
    return datetime.fromisoformat(merkmalsangabe(merkmal, 1))


def kuerzel(merkmal: str) -> str:
    return merkmalsangabe(merkmal, 2)


@dataclass(frozen=True, slots=True)
class Platz:
    """Platz eines geltenden Vorgangs; ``zeitpunkt`` nur, wenn er ein Merkmal hat."""

    tag: date
    laufnummer: int
    zeitpunkt: datetime | None


def ordne(plaetze: Iterable[Platz]) -> dict[int, int]:
    """Laufnummer, die in einem Depot gilt, je gespeicherter Laufnummer.

    Vorgänge mit Zeitpunkt tauschen an einem Tag ihre Plätze, bis sie ihm folgen; alle anderen
    behalten ihren.
    """
    ergebnis: dict[int, int] = {}
    je_tag: defaultdict[date, list[tuple[datetime, int]]] = defaultdict(list)
    for platz in plaetze:
        ergebnis[platz.laufnummer] = platz.laufnummer
        if platz.zeitpunkt is not None:
            je_tag[platz.tag].append((platz.zeitpunkt, platz.laufnummer))
    for gruppe in je_tag.values():
        nummern = sorted(nummer for _, nummer in gruppe)
        for (_, alt), neu in zip(sorted(gruppe), nummern, strict=True):
            ergebnis[alt] = neu
    return ergebnis
