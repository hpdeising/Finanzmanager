# SPDX-License-Identifier: AGPL-3.0-or-later
"""Bestand, Einstand und Gewinn eines Wertpapiers in einem Depot: reine Rechnung (Fachkonzept
Kap. 5.7, E-71).

„Zuerst gekauft, zuerst verkauft“ (FIFO) ist hier ein Rechenverfahren, keine Aussage zur Steuer.
Ohne Datenbank; stornierte Vorgänge gibt der Aufrufer nicht hinein.
"""

import uuid
from collections import deque
from collections.abc import Iterable, Iterator
from dataclasses import dataclass, field, replace
from datetime import date
from decimal import Decimal
from enum import StrEnum
from typing import Final

from app.kern.geld import multipliziere, runde_auf_cent, runde_stueck, teile

NULL: Final = Decimal(0)
HUNDERT: Final = Decimal(100)
SPRUNG_PROZENT: Final = Decimal(25)
"""Ab dieser Abweichung vom vorigen Kurs gilt ein abgerufener als auffällig; eine
Produkteinstellung (Kap. 5.7, E-73)."""


class Wertpapierart(StrEnum):
    ETF = "etf"
    FONDS = "fonds"
    AKTIE = "aktie"
    ANLEIHE = "anleihe"
    SONSTIGES = "sonstiges"


class Vorgangsart(StrEnum):
    KAUF = "kauf"
    VERKAUF = "verkauf"
    AUSSCHUETTUNG = "ausschuettung"
    GEBUEHR = "gebuehr"
    STEUER = "steuer"
    EINBUCHUNG = "einbuchung"
    AUSBUCHUNG = "ausbuchung"
    TEILUNG = "teilung"


class BestandUeberschrittenError(ValueError):
    """An ``tag`` ginge mehr hinaus, als im Depot ist (Kap. 5.7 Nr. 6)."""

    def __init__(self, tag: date) -> None:
        super().__init__("Verkauf oder Ausbuchung über den Bestand hinaus.")
        self.tag = tag


@dataclass(frozen=True, slots=True)
class Vorgang:
    """Ein geltender Vorgang. ``stueck`` ist bei einer Anleihe der Nennbetrag in Euro."""

    id: uuid.UUID
    art: Vorgangsart
    tag: date
    laufnummer: int
    stueck: Decimal = NULL
    betrag: Decimal = NULL
    """Betrag ohne Gebühr und Steuer."""
    gebuehr: Decimal = NULL
    steuer: Decimal = NULL
    neu: Decimal | None = None
    alt: Decimal | None = None
    einstand: Decimal | None = None
    angeschafft_am: date | None = None


@dataclass(frozen=True, slots=True)
class Posten:
    """Stücke mit gleichem Tag der Anschaffung aus einem Vorgang; ``einstand`` ``None`` heißt
    unbekannt."""

    vorgang_id: uuid.UUID
    angeschafft_am: date
    stueck: Decimal
    einstand: Decimal | None


@dataclass(frozen=True, slots=True)
class Verbrauch:
    """Teil eines Postens, den ein Verkauf oder eine Ausbuchung verbraucht."""

    vorgang_id: uuid.UUID
    angeschafft_am: date
    stueck: Decimal
    einstand: Decimal | None


@dataclass(frozen=True, slots=True)
class Abgang:
    """Verkauf oder Ausbuchung mit den verbrauchten Posten.

    ``gewinn`` fehlt bei einer Ausbuchung und wenn der Einstand eines verbrauchten Stücks
    unbekannt ist.
    """

    vorgang_id: uuid.UUID
    art: Vorgangsart
    tag: date
    stueck: Decimal
    erloes: Decimal
    """Betrag des Verkaufs abzüglich seiner Gebühr."""
    verbrauch: tuple[Verbrauch, ...]

    @property
    def einstand(self) -> Decimal | None:
        return _summe(self.verbrauch)

    @property
    def gewinn(self) -> Decimal | None:
        einstand = self.einstand
        if self.art is not Vorgangsart.VERKAUF or einstand is None:
            return None
        return self.erloes - einstand


@dataclass(frozen=True, slots=True)
class Bestand:
    posten: tuple[Posten, ...]
    abgaenge: tuple[Abgang, ...]
    geteilt_am: date | None = None
    """Tag der letzten Teilung; ein Kurs von davor zählt nicht (Kap. 5.7 Nr. 7)."""

    @property
    def stueck(self) -> Decimal:
        return sum((p.stueck for p in self.posten), NULL)

    @property
    def stueck_ohne_einstand(self) -> Decimal:
        return sum((p.stueck for p in self.posten if p.einstand is None), NULL)

    @property
    def einstand(self) -> Decimal | None:
        """Einstand der Stücke, für die er bekannt ist; ``None``, wenn es keine gibt."""
        bekannt = [p.einstand for p in self.posten if p.einstand is not None]
        return sum(bekannt, NULL) if bekannt else None


def _summe(teile_: Iterable[Verbrauch]) -> Decimal | None:
    summe = NULL
    for teil in teile_:
        if teil.einstand is None:
            return None
        summe += teil.einstand
    return summe


def rechne_bestand(vorgaenge: Iterable[Vorgang], stichtag: date | None = None) -> Bestand:
    """Vorgänge eines Wertpapiers in einem Depot nach Tag und Laufnummer abarbeiten (Kap. 5.7).

    Mit ``stichtag`` zählen nur Vorgänge bis zu diesem Tag.

    Raises:
        BestandUeberschrittenError: wenn mehr hinausgeht, als da ist.
    """
    return next(rechne_bestaende(vorgaenge, (stichtag or date.max,)))


def rechne_bestaende(vorgaenge: Iterable[Vorgang], tage: Iterable[date]) -> Iterator[Bestand]:
    """Der Bestand am Ende jedes dieser Tage, die aufsteigend geordnet sind (E-83).

    Raises:
        BestandUeberschrittenError: siehe ``rechne_bestand``.
    """
    posten: list[Posten] = []
    abgaenge: list[Abgang] = []
    geteilt_am: date | None = None
    offen = deque(sorted(vorgaenge, key=lambda v: (v.tag, v.laufnummer)))
    for tag in tage:
        while offen and offen[0].tag <= tag:
            geteilt_am = _verarbeite(offen.popleft(), posten, abgaenge) or geteilt_am
        yield Bestand(tuple(posten), tuple(abgaenge), geteilt_am)


def _verarbeite(v: Vorgang, posten: list[Posten], abgaenge: list[Abgang]) -> date | None:
    """Einen Vorgang auf den Bestand anwenden; bei einer Teilung ist das Ergebnis ihr Tag."""
    if v.art is Vorgangsart.KAUF:
        _lege_dazu(posten, Posten(v.id, v.tag, v.stueck, v.betrag + v.gebuehr))
    elif v.art is Vorgangsart.EINBUCHUNG:
        _lege_dazu(posten, Posten(v.id, v.angeschafft_am or v.tag, v.stueck, v.einstand))
    elif v.art in (Vorgangsart.VERKAUF, Vorgangsart.AUSBUCHUNG):
        verkauf = v.art is Vorgangsart.VERKAUF
        abgaenge.append(
            Abgang(
                v.id,
                v.art,
                v.tag,
                v.stueck,
                v.betrag - v.gebuehr if verkauf else NULL,
                _verbrauche(posten, v.stueck, v.tag),
            )
        )
    elif v.art is Vorgangsart.TEILUNG and v.neu is not None and v.alt is not None:
        posten[:] = [
            replace(p, stueck=runde_stueck(teile(multipliziere(p.stueck, v.neu), v.alt)))
            for p in posten
        ]
        return v.tag
    return None


def _lege_dazu(posten: list[Posten], neu: Posten) -> None:
    """Hinter alle Posten mit demselben oder einem früheren Tag der Anschaffung."""
    stelle = len(posten)
    while stelle and posten[stelle - 1].angeschafft_am > neu.angeschafft_am:
        stelle -= 1
    posten.insert(stelle, neu)


def _verbrauche(posten: list[Posten], stueck: Decimal, tag: date) -> tuple[Verbrauch, ...]:
    """Die ältesten Posten zuerst. Der Einstand eines Teils wird auf Cent gerundet, der Rest
    bleibt beim Posten, damit nichts verloren geht."""
    if stueck > sum((p.stueck for p in posten), NULL):
        raise BestandUeberschrittenError(tag)
    ergebnis: list[Verbrauch] = []
    offen = stueck
    while offen > 0:
        p = posten[0]
        if p.stueck <= offen:
            posten.pop(0)
            ergebnis.append(Verbrauch(p.vorgang_id, p.angeschafft_am, p.stueck, p.einstand))
            offen -= p.stueck
            continue
        anteil = (
            None
            if p.einstand is None
            else runde_auf_cent(teile(multipliziere(p.einstand, offen), p.stueck))
        )
        ergebnis.append(Verbrauch(p.vorgang_id, p.angeschafft_am, offen, anteil))
        posten[0] = replace(
            p,
            stueck=p.stueck - offen,
            einstand=None if p.einstand is None or anteil is None else p.einstand - anteil,
        )
        offen = NULL
    return tuple(ergebnis)


def kurswert(art: Wertpapierart, stueck: Decimal, kurs: Decimal) -> Decimal:
    """Bestand mal Kurs, auf Cent gerundet (Kap. 5.7 Nr. 7).

    Der Kurs einer Anleihe steht in Prozent des Nennwerts: Nennbetrag mal Kurs durch 100.
    """
    if art is Wertpapierart.ANLEIHE:
        return runde_auf_cent(teile(multipliziere(stueck, kurs), HUNDERT))
    return runde_auf_cent(multipliziere(stueck, kurs))


@dataclass(frozen=True, slots=True)
class Umrechnung:
    """Woraus ein Kurs in Euro entstand (E-75): Kurs und Währung laut Quelle, dazu der
    Wechselkurs in Einheiten je Euro und sein Tag."""

    kurs: Decimal = field(repr=False)
    waehrung: str
    referenzkurs: Decimal
    tag: date
    vorlaeufig: bool = False
    """Vom Kurstag oder später gab es noch keinen Referenzkurs."""
    eigener: bool = False
    """``referenzkurs`` ist ein eigener Kurs der Person, keiner der EZB (E-81)."""


@dataclass(frozen=True, slots=True)
class AbgerufenerKurs:
    """Kurs der Quelle in Euro. ``vorlaeufig``: geholt an dem Tag, für den er gilt (E-73)."""

    kurs: Decimal = field(repr=False)
    vorlaeufig: bool = False
    umrechnung: Umrechnung | None = None


def ist_sprung(voriger: Decimal, kurs: Decimal) -> bool:
    """Ob ein Kurs um mindestens ``SPRUNG_PROZENT`` vom vorigen abweicht (Kap. 5.7, E-73)."""
    if voriger <= 0:
        return False
    abweichung = (kurs - voriger).copy_abs()
    return multipliziere(abweichung, HUNDERT) >= multipliziere(voriger, SPRUNG_PROZENT)
