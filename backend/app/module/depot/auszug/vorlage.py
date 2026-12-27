# SPDX-License-Identifier: AGPL-3.0-or-later
"""Was jede Auszugsvorlage liefert, und wie aus einer Zeile Euro werden (Fachkonzept Kap. 5.7,
E-74).

Der Gesamtbetrag einer Zeile ist maßgeblich. Meldungen nennen Spalten, nie Werte.
"""

import uuid
from collections.abc import Mapping
from dataclasses import dataclass, field
from datetime import date, datetime
from decimal import Decimal, localcontext
from typing import Final, Protocol

from app.kern.geld import RECHENGENAUIGKEIT, multipliziere, runde_auf_cent, teile
from app.kern.zeit import tag_von
from app.module.depot.angaben import Vorgangsangaben
from app.module.depot.bestand import NULL, Vorgangsart
from app.module.depot.fehler import EingabeUngueltigError

ZEILEN_HOECHSTENS: Final = 5_000
_HALB: Final = Decimal("0.5")
_STELLEN_MINDESTENS: Final = 2
"""Ein Auszug kann Nullen am Ende weglassen; „5“ ist so genau wie „5.00“."""
# Anfang einer Datei .xlsx (ZIP) und einer Datei .xls (OLE).
_EXCEL: Final = (b"PK\x03\x04", b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1")
AUS_EXCEL: Final = (
    "Die Datei wurde in Excel gespeichert. Bitte lade den Auszug neu herunter und öffne ihn nicht."
)


@dataclass(frozen=True, slots=True)
class Auszugszeile:
    """Eine Zeile, aus der ein Vorgang werden kann. Beträge in Euro."""

    nummer: int
    zeitpunkt: datetime
    kuerzel: str = field(repr=False)
    art: Vorgangsart
    stueck: Decimal | None = field(repr=False)
    gesamt: Decimal = field(repr=False)
    gebuehr: Decimal = field(repr=False)
    """Aus der Differenz berechnet; null, wenn es keine gibt."""
    waehrung: str | None
    """Nur eine fremde."""
    kurs: Decimal | None
    abweichung: bool
    """Stück mal Preis passt nicht zum Gesamtbetrag, und eine Gebühr erklärt es nicht."""
    merkmal: tuple[str, ...] = field(repr=False)
    """Woran die Zeile in einem anderen Auszug wiederzuerkennen ist; zuerst der Zeitpunkt."""

    @property
    def tag(self) -> date:
        return tag_von(self.zeitpunkt)

    @property
    def betrag(self) -> Decimal:
        """Betrag des Vorgangs neben der vermuteten Gebühr."""
        if self.art is Vorgangsart.VERKAUF:
            return self.gesamt + self.gebuehr
        return self.gesamt - self.gebuehr

    def angaben(self, wertpapier_id: uuid.UUID, *, mit_gebuehr: bool = True) -> Vorgangsangaben:
        """Raises:
        EingabeUngueltigError: siehe ``Vorgangsangaben``.
        """
        return Vorgangsangaben(
            self.art,
            self.tag,
            wertpapier_id,
            stueck=self.stueck,
            betrag=self.betrag if mit_gebuehr else self.gesamt,
            gebuehr=self.gebuehr if mit_gebuehr else None,
            fremdwaehrung=self.waehrung,
            umrechnungskurs=self.kurs,
        )


@dataclass(frozen=True, slots=True)
class Fehlerzeile:
    nummer: int
    fehler: str


@dataclass(frozen=True, slots=True)
class Auszug:
    """Alles, was in der Datei steht; keine Zeile fehlt darin."""

    zeilen: tuple[Auszugszeile, ...]
    """In der Reihenfolge der Zeitpunkte."""
    fehler: tuple[Fehlerzeile, ...]
    ein_auszahlungen: int
    unbekannt: Mapping[str, int]
    """Art, wie sie in der Datei steht, und Zahl ihrer Zeilen."""


class Vorlage(Protocol):
    def passt(self, daten: bytes) -> bool:
        """Ob die Kopfzeile zu dieser Vorlage gehört."""
        ...

    def lies(self, daten: bytes) -> Auszug:
        """Raises:
        EingabeUngueltigError: wenn die Datei kein solcher Auszug ist.
        """
        ...


@dataclass(frozen=True, slots=True)
class Zahl:
    """Eine Zahl und wie viele Nachkommastellen der Auszug schreibt."""

    wert: Decimal = field(repr=False)
    stellen: int

    @property
    def rundung(self) -> Decimal:
        """Eine halbe Einheit der letzten Stelle, mindestens der zweiten nach dem Komma."""
        return multipliziere(_HALB, Decimal(1).scaleb(-max(self.stellen, _STELLEN_MINDESTENS)))


def pruefe_datei(daten: bytes) -> None:
    """Raises:
    EingabeUngueltigError: bei einer Excel-Datei, gleich welcher Endung.
    """
    if daten.startswith(_EXCEL):
        raise EingabeUngueltigError(AUS_EXCEL)


def in_euro(wert: Decimal, kurs: Decimal | None) -> Decimal:
    """Einmal am Ende auf Cent gerundet; ``kurs`` nennt die Einheiten der Währung je Euro."""
    return runde_auf_cent(wert if kurs is None else teile(wert, kurs))


def vermutete_gebuehr(
    art: Vorgangsart, stueck: Decimal, preis: Zahl, gesamt: Zahl, kurs: Decimal | None
) -> tuple[Decimal, bool]:
    """Gebühr in Euro aus der Differenz zwischen Gesamtbetrag und Stück mal Preis.

    Was die Rundung des Preises und des Betrags erklären kann, ist keine. Der zweite Wert sagt, ob
    der Gesamtbetrag in die andere Richtung abweicht.
    """
    with localcontext(prec=2 * RECHENGENAUIGKEIT):
        differenz = gesamt.wert - multipliziere(stueck, preis.wert)
        if art is Vorgangsart.VERKAUF:
            differenz = -differenz
        erklaerbar = multipliziere(stueck, preis.rundung) + gesamt.rundung
        if abs(differenz) <= erklaerbar:
            return NULL, False
    if differenz < 0:
        return NULL, True
    gebuehr = in_euro(differenz, kurs)
    if art is Vorgangsart.KAUF and gebuehr >= in_euro(gesamt.wert, kurs):
        return NULL, False  # Neben der Gebühr bliebe kein Betrag.
    return gebuehr, False
