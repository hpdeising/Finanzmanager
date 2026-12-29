# SPDX-License-Identifier: AGPL-3.0-or-later
"""Was in einem Geldmarktfonds geschieht, und welche Käufe Wiederanlagen sind (Fachkonzept
Kap. 5.11; E-84).

Reine Rechnung ohne Datei und Datenbank. Ein Ereignis ist eine Zeile der Bank. Aus welcher Datei es
kommt, ist gleich: Gerechnet wird immer über alles, was bekannt ist.
"""

from collections import Counter
from collections.abc import Collection, Iterable
from dataclasses import dataclass, field
from datetime import date, datetime
from decimal import Decimal
from enum import StrEnum
from typing import Final

from app.kern.geld import als_text, betrag, ohne_nullen
from app.kern.import_ import Fehlerzeile

NULL: Final = Decimal(0)


class Fondsart(StrEnum):
    """Die Reihenfolge gilt für Zeilen derselben Sekunde."""

    ERTRAG = "ertrag"
    GEBUEHR = "gebuehr"
    WIEDERANLAGE = "wiederanlage"
    """Die Bank legt Ertrag wieder an; es folgt ein gleich hoher Kauf oder eine Auszahlung."""
    KAUF = "kauf"
    AUSZAHLUNG = "auszahlung"
    """Ausgezahlter Ertrag."""
    VERKAUF = "verkauf"


RANG: Final = {art: rang for rang, art in enumerate(Fondsart)}
ZINSARTEN: Final = (Fondsart.ERTRAG, Fondsart.GEBUEHR)


@dataclass(frozen=True, slots=True)
class Ereignis:
    art: Fondsart
    zeitpunkt: datetime
    """Ohne Zeitzone, wie es in der Datei steht."""
    betrag: Decimal = field(repr=False)
    lfd: int = 1
    """Zählt gleiche Zeilen derselben Sekunde."""

    @property
    def tag(self) -> date:
        return self.zeitpunkt.date()

    @property
    def folge(self) -> tuple[datetime, int, Decimal, int]:
        return self.zeitpunkt, RANG[self.art], self.betrag, self.lfd

    def als_text(self) -> str:
        zeit = self.zeitpunkt.isoformat(sep=" ")
        return "|".join((self.art.value, zeit, als_text(ohne_nullen(self.betrag)), str(self.lfd)))

    @classmethod
    def aus_text(cls, text: str) -> "Ereignis":
        art, zeit, wert, lfd = text.split("|")
        return cls(Fondsart(art), datetime.fromisoformat(zeit), betrag(wert), int(lfd))


@dataclass(frozen=True, slots=True)
class Fondsauszug:
    """Die lesbaren Zeilen einer Datei, bevor feststeht, welche davon Umsätze sind."""

    isin: str = field(repr=False)
    waehrung: str
    zeilen: dict[Ereignis, int] = field(repr=False)
    """Je Ereignis die Zeile der Datei."""
    unbekannte: Counter[str] = field(repr=False)
    fehler: tuple[Fehlerzeile, ...] = ()

    @property
    def ereignisse(self) -> Collection[Ereignis]:
        return self.zeilen.keys()


def wiederangelegt(ereignisse: Iterable[Ereignis]) -> frozenset[Ereignis]:
    """Käufe, mit denen die Bank Ertrag wieder anlegt. Sie sind kein Zugang, weil der Ertrag schon
    im Stand steckt.

    Nach „Return Reinvested“ folgt in derselben Höhe ein Kauf oder eine Auszahlung, auch erst nach
    Tagen; der frühere von beiden schließt sie.
    """
    offen: Counter[Decimal] = Counter()
    ergebnis: set[Ereignis] = set()
    for e in sorted(set(ereignisse), key=lambda e: e.folge):
        hoehe = e.betrag.copy_abs()
        if e.art is Fondsart.WIEDERANLAGE:
            offen[hoehe] += 1
        elif e.art in (Fondsart.KAUF, Fondsart.AUSZAHLUNG) and offen[hoehe]:
            offen[hoehe] -= 1
            if e.art is Fondsart.KAUF:
                ergebnis.add(e)
    return frozenset(ergebnis)


def anfang_fehlt(ereignisse: Iterable[Ereignis]) -> bool:
    """Ob die Anteile irgendwann unter null fielen: Dann gab es vorher schon welche."""
    anteile = NULL
    for e in sorted(set(ereignisse), key=lambda e: e.folge):
        if e.art in (Fondsart.KAUF, Fondsart.VERKAUF):
            anteile += e.betrag
            if anteile < 0:
                return True
    return False
