# SPDX-License-Identifier: AGPL-3.0-or-later
"""Treffer einer Suche ordnen (Fachkonzept Kap. 5.7; E-75, E-81). Ausgewählt wird nichts."""

from collections.abc import Iterable, Mapping
from collections.abc import Set as AbstractSet
from dataclasses import dataclass, field

from app.kern.geld import EURO
from app.module.depot.kursabruf.quelle import Treffer
from app.module.depot.kursabruf.umrechnung import referenzwaehrung

Auszugsangaben = Mapping[str, AbstractSet[str]]
"""Währungen, in denen ein Auszug mit Vorlage ein Börsenkürzel führt, je Kürzel."""


@dataclass(frozen=True, slots=True)
class Geordnet:
    """Ein Treffer und wie er zum Auszug passt; ``None`` heißt, das ist nicht bekannt."""

    treffer: Treffer = field(repr=False)
    kuerzel_passt: bool | None = None
    waehrung_passt: bool | None = None


def _vergleiche(treffer: Treffer, auszug: Auszugsangaben) -> Geordnet:
    kuerzel = (treffer.kuerzel or "").upper()
    waehrungen = auszug.get(kuerzel) or {w for alle in auszug.values() for w in alle}
    waehrung = treffer.waehrung
    return Geordnet(
        treffer,
        kuerzel in auszug,
        None if waehrung is None else referenzwaehrung(waehrung.upper()) in waehrungen,
    )


def _rang(geordnet: Geordnet) -> int:
    if not geordnet.kuerzel_passt:
        return 2
    return 0 if geordnet.waehrung_passt else 1


def ordne(treffer: Iterable[Treffer], auszug: Auszugsangaben) -> list[Geordnet]:
    """Zuerst Kürzel und Währung wie im Auszug, dann nur das Kürzel, dann der Rest, jeweils in der
    Reihenfolge der Quelle. Ohne Angaben aus einem Auszug stehen Treffer in Euro zuerst."""
    if not auszug:
        ohne = [Geordnet(t) for t in treffer]
        return sorted(ohne, key=lambda g: (g.treffer.waehrung or "").upper() != EURO)
    bekannt = {kuerzel.upper(): waehrungen for kuerzel, waehrungen in auszug.items()}
    geordnet = [_vergleiche(t, bekannt) for t in treffer]
    return sorted(geordnet, key=_rang)
