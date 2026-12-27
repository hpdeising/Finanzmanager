# SPDX-License-Identifier: AGPL-3.0-or-later
"""Merkmal einer übernommenen Auszugszeile und die Reihenfolge am Tag (Fachkonzept Kap. 5.7,
E-74).

Das Merkmal ist ein Text am Vorgang, verschlüsselt wie die Notiz: Vorlage, Zeitpunkt, die übrigen
Angaben der Zeile und eine laufende Nummer für Zeilen, die in allem gleich sind.
"""

import json
from collections import Counter, defaultdict
from collections.abc import Iterable
from dataclasses import dataclass
from datetime import date, datetime
from typing import Any, cast


def baue(vorlage: str, angaben: Iterable[str], nummer: int) -> str:
    """``angaben`` beginnt mit dem Zeitpunkt (ISO 8601)."""
    return json.dumps([vorlage, *angaben, nummer], ensure_ascii=False, separators=(",", ":"))


def baue_alle(vorlage: str, zeilen: Iterable[tuple[str, ...]]) -> list[str]:
    """Ein Merkmal je Zeile; gleiche Zeilen einer Datei werden durchgezählt."""
    gesehen: Counter[tuple[str, ...]] = Counter()
    ergebnis: list[str] = []
    for angaben in zeilen:
        gesehen[angaben] += 1
        ergebnis.append(baue(vorlage, angaben, gesehen[angaben]))
    return ergebnis


def zeitpunkt(merkmal: str) -> datetime:
    return datetime.fromisoformat(cast("list[Any]", json.loads(merkmal))[1])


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
