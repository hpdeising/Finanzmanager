# SPDX-License-Identifier: AGPL-3.0-or-later
"""Umsätze aus einem früheren freien Import in einer Vorlage wiederfinden (Fachkonzept Kap. 8,
E-78).

Reine Rechnung ohne Datenbank. Solche Umsätze tragen kein Merkmal. Jeder steht höchstens einer Zeile
gegenüber und jede Zeile höchstens einem Umsatz: zuerst über Tag und Betrag, bei mehreren über das
Gegenüber.
"""

import uuid
from collections.abc import Hashable, Iterable, Sequence
from dataclasses import dataclass, field
from datetime import date
from decimal import Decimal


@dataclass(frozen=True, slots=True)
class Freier:
    """Gebuchter Umsatz aus einem Import, noch ohne Merkmal."""

    id: uuid.UUID
    ort: Hashable
    """Konto samt seinen Töpfen, in dem er steht."""
    tag: date
    betrag: Decimal = field(repr=False)
    texte: frozenset[str] = field(repr=False)


@dataclass(frozen=True, slots=True)
class Gesucht:
    """Zeile der Vorlage. Eine frei zugeordnete Spalte kann den Tag des Beginns enthalten oder den
    Betrag ohne die Gebühr."""

    ort: Hashable
    andere_orte: tuple[Hashable, ...]
    """Weitere Konten derselben Währung, in die die Person die ganze Datei eingelesen haben kann."""
    tag: date
    beginn: date
    betrag: Decimal = field(repr=False)
    ohne_gebuehr: Decimal = field(repr=False)
    texte: frozenset[str] = field(repr=False)

    @property
    def varianten(self) -> tuple[tuple[date, Decimal], ...]:
        """Tag und Betrag, wie der freie Import sie gelesen haben kann; das Wahrscheinliche
        zuerst."""
        return (
            (self.tag, self.betrag),
            (self.tag, self.ohne_gebuehr),
            (self.beginn, self.betrag),
            (self.beginn, self.ohne_gebuehr),
        )


def vergleichbar(texte: Iterable[str | None]) -> frozenset[str]:
    return frozenset(" ".join(t.split()).casefold() for t in texte if t and t.strip())


def gleiche_ab(gesucht: Sequence[Gesucht], freie: Sequence[Freier]) -> dict[int, uuid.UUID]:
    """Je Platz in ``gesucht`` der gefundene Umsatz; wer fehlt, ist neu."""
    vorrat: dict[tuple[Hashable, date, Decimal], list[Freier]] = {}
    for f in freie:
        vorrat.setdefault((f.ort, f.tag, f.betrag), []).append(f)
    ergebnis: dict[int, uuid.UUID] = {}

    def stufe(schluessel: list[tuple[int, tuple[Hashable, date, Decimal]]]) -> None:
        # Erst alle, deren Gegenüber passt: Sonst nähme eine Zeile einer anderen den Umsatz weg.
        for mit_text in (True, False):
            for platz, wo in schluessel:
                if platz in ergebnis:
                    continue
                kandidaten = vorrat.get(wo, [])
                texte = gesucht[platz].texte
                treffer = next(
                    (i for i, f in enumerate(kandidaten) if not mit_text or f.texte & texte), None
                )
                if treffer is not None:
                    ergebnis[platz] = kandidaten.pop(treffer).id

    for eigener_ort in (True, False):
        for variante in range(4):
            schluessel: list[tuple[int, tuple[Hashable, date, Decimal]]] = []
            for platz, g in enumerate(gesucht):
                for ort in (g.ort,) if eigener_ort else g.andere_orte:
                    schluessel.append((platz, (ort, *g.varianten[variante])))
            stufe(schluessel)
    return ergebnis
