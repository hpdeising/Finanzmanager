# SPDX-License-Identifier: AGPL-3.0-or-later
"""Angaben der Person zu Depot, Wertpapier, Vorgang, Kurs und Sparplan, geprüft (Fachkonzept
Kap. 4.5, 5.7; E-71).

Alle Klassen werfen ``EingabeUngueltigError`` bei einer ungültigen Angabe.
"""

import re
import uuid
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import date
from decimal import Decimal
from typing import Final

from app.kern.geld import runde, runde_auf_cent, speicherbar, stueck_speicherbar
from app.kern.rhythmus import Rhythmus
from app.kern.zeit import heute, zukunftsmeldung
from app.module.depot.bestand import HUNDERT, NULL, Vorgangsart, Wertpapierart
from app.module.depot.db import NAME_LAENGE, NOTIZ_LAENGE
from app.module.depot.fehler import EingabeUngueltigError

_ISIN: Final = re.compile(r"[A-Z]{2}[A-Z0-9]{9}[0-9]")
_WAEHRUNG: Final = re.compile(r"[A-Z]{3}")

# Welche Angaben ein Vorgang braucht und welche er außerdem haben darf (Kap. 5.7).
_GELD: Final = frozenset({"gebuehr", "steuer", "fremdwaehrung", "umrechnungskurs"})
_FELDER: Final[dict[Vorgangsart, tuple[frozenset[str], frozenset[str]]]] = {
    Vorgangsart.KAUF: (frozenset({"stueck", "betrag"}), _GELD),
    Vorgangsart.VERKAUF: (frozenset({"stueck", "betrag"}), _GELD),
    Vorgangsart.AUSSCHUETTUNG: (frozenset({"betrag"}), _GELD),
    Vorgangsart.GEBUEHR: (frozenset({"gebuehr"}), frozenset()),
    Vorgangsart.STEUER: (frozenset({"steuer"}), frozenset()),
    Vorgangsart.EINBUCHUNG: (frozenset({"stueck"}), frozenset({"einstand", "angeschafft_am"})),
    Vorgangsart.AUSBUCHUNG: (frozenset({"stueck"}), frozenset()),
    Vorgangsart.TEILUNG: (frozenset({"neu", "alt"}), frozenset()),
}
OHNE_WERTPAPIER: Final = frozenset({Vorgangsart.GEBUEHR, Vorgangsart.STEUER})
_BEZEICHNUNG: Final = {
    "stueck": "Die Stückzahl",
    "betrag": "Der Betrag",
    "gebuehr": "Die Gebühr",
    "steuer": "Die Steuer",
    "einstand": "Der Einstand",
    "angeschafft_am": "Der Tag der Anschaffung",
    "neu": "Das Verhältnis",
    "alt": "Das Verhältnis",
    "fremdwaehrung": "Die Fremdwährung",
    "umrechnungskurs": "Der Umrechnungskurs",
}


def einzeilig(wert: str | None, was: str) -> str | None:
    text = " ".join((wert or "").split()) or None
    if text is not None and len(text) > NAME_LAENGE:
        msg = f"{was} ist zu lang. Erlaubt sind höchstens {NAME_LAENGE} Zeichen."
        raise EingabeUngueltigError(msg)
    return text


def _pflichtname(wert: str) -> str:
    text = einzeilig(wert, "Der Name")
    if text is None:
        msg = "Der Name fehlt. Gib einen ein."
        raise EingabeUngueltigError(msg)
    return text


def gepruefte_isin(isin: str) -> str:
    """ISIN ohne Leerzeichen, in Großbuchstaben und mit richtiger Prüfziffer (ISO 6166).

    Buchstaben werden zu zwei Ziffern (A = 10 bis Z = 35). Von rechts gezählt wird jede zweite
    Ziffer verdoppelt; die Summe aller Ziffern ist durch zehn teilbar.
    """
    normiert = "".join(isin.split()).upper()
    if _ISIN.fullmatch(normiert) is not None:
        ziffern = "".join(str(int(z, 36)) for z in normiert)
        summe = 0
        for stelle, ziffer in enumerate(reversed(ziffern)):
            wert = int(ziffer) * (2 if stelle % 2 else 1)
            summe += wert // 10 + wert % 10
        if summe % 10 == 0:
            return normiert
    msg = "Die ISIN stimmt nicht. Prüfe Buchstaben und Ziffern."
    raise EingabeUngueltigError(msg)


def _geld(wert: Decimal, was: str) -> None:
    """Betrag mit höchstens zwei Nachkommastellen."""
    try:
        speicherbar(wert)
        gerundet = runde_auf_cent(wert)
    except (TypeError, ValueError):
        gerundet = None
    if gerundet is None or gerundet != wert:
        msg = (
            f"{was} ist zu groß oder hat zu viele Stellen. Erlaubt sind zwei Nachkommastellen und "
            "15 Stellen vor dem Komma."
        )
        raise EingabeUngueltigError(msg)


def _zahl(wert: Decimal, was: str) -> None:
    """Stückzahl, Kurs oder Verhältnis mit höchstens acht Nachkommastellen."""
    try:
        stueck_speicherbar(wert)
    except ValueError:
        msg = (
            f"{was} ist zu groß oder hat zu viele Stellen. Erlaubt sind acht Nachkommastellen und "
            "elf Stellen vor dem Komma."
        )
        raise EingabeUngueltigError(msg) from None


def _positiv(wert: Decimal, was: str) -> None:
    if wert <= 0:
        msg = f"{was} muss größer als null sein. Bitte ändern."
        raise EingabeUngueltigError(msg)


def _bis_heute(tag: date, was: str) -> None:
    if tag > heute():
        raise EingabeUngueltigError(zukunftsmeldung(was))


def geprueftes_ziel(betrag: Decimal) -> Decimal:
    """Ziel im Monat in Euro (Kap. 5.7, E-82)."""
    _geld(betrag, "Das Ziel")
    _positiv(betrag, "Das Ziel")
    return betrag


def gepruefte_grenze(prozent: Decimal) -> Decimal:
    """Grenze für den Anteil eines Wertpapiers in Prozent (Kap. 5.7, E-82)."""
    if not 0 < prozent < HUNDERT or runde(prozent, 2) != prozent:
        msg = (
            "Die Grenze muss über 0 und unter 100 Prozent liegen und darf höchstens zwei "
            "Nachkommastellen haben."
        )
        raise EingabeUngueltigError(msg)
    return prozent


@dataclass(frozen=True, slots=True)
class Depotangaben:
    name: str = field(repr=False)
    bank: str | None = field(default=None, repr=False)
    geschlossen_am: date | None = None

    def __post_init__(self) -> None:
        object.__setattr__(self, "name", _pflichtname(self.name))
        object.__setattr__(self, "bank", einzeilig(self.bank, "Die Bank"))
        if self.geschlossen_am is not None:
            _bis_heute(self.geschlossen_am, "Der Tag der Schließung")


@dataclass(frozen=True, slots=True)
class Wertpapierangaben:
    isin: str
    name: str = field(repr=False)
    art: Wertpapierart

    def __post_init__(self) -> None:
        object.__setattr__(self, "isin", gepruefte_isin(self.isin))
        object.__setattr__(self, "name", _pflichtname(self.name))


@dataclass(frozen=True, slots=True)
class Vorgangsangaben:
    """Ein Vorgang im Depot (Kap. 5.7).

    Betrag, Gebühr und Steuer stehen in Euro. Eine Steuer kann negativ sein, wenn die Abrechnung
    eine Erstattung nennt. Fremdwährung und Umrechnungskurs sind nur Angabe.
    """

    art: Vorgangsart
    tag: date
    wertpapier_id: uuid.UUID | None = None
    stueck: Decimal | None = field(default=None, repr=False)
    betrag: Decimal | None = field(default=None, repr=False)
    gebuehr: Decimal | None = field(default=None, repr=False)
    steuer: Decimal | None = field(default=None, repr=False)
    neu: Decimal | None = None
    alt: Decimal | None = None
    einstand: Decimal | None = field(default=None, repr=False)
    angeschafft_am: date | None = None
    fremdwaehrung: str | None = None
    umrechnungskurs: Decimal | None = None
    notiz: str | None = field(default=None, repr=False)

    def __post_init__(self) -> None:
        # Null bei Gebühr und Steuer heißt: keine.
        for name in ("gebuehr", "steuer"):
            if getattr(self, name) == NULL:
                object.__setattr__(self, name, None)
        waehrung = (self.fremdwaehrung or "").strip().upper() or None
        object.__setattr__(self, "fremdwaehrung", waehrung)
        object.__setattr__(self, "notiz", (self.notiz or "").strip() or None)
        _bis_heute(self.tag, "Der Tag")
        self._pruefe_felder()
        for name in ("betrag", "gebuehr", "steuer", "einstand"):
            self._pruefe(name, _geld)
        for name in ("stueck", "neu", "alt", "umrechnungskurs"):
            self._pruefe(name, _zahl)
        for name in ("betrag", "gebuehr", "stueck", "neu", "alt", "umrechnungskurs"):
            self._pruefe(name, _positiv)
        self._pruefe_rest(waehrung)

    def _pruefe(self, name: str, regel: Callable[[Decimal, str], None]) -> None:
        wert = getattr(self, name)
        if wert is not None:
            regel(wert, _BEZEICHNUNG[name])

    def _pruefe_felder(self) -> None:
        pflicht, erlaubt = _FELDER[self.art]
        for name, was in _BEZEICHNUNG.items():
            wert = getattr(self, name)
            if wert is None and name in pflicht:
                msg = f"{was} fehlt. Bitte ergänzen."
                raise EingabeUngueltigError(msg)
            if wert is not None and name not in pflicht | erlaubt:
                msg = f"{was} gehört nicht zu diesem Vorgang. Lass das Feld leer."
                raise EingabeUngueltigError(msg)
        if self.wertpapier_id is None and self.art not in OHNE_WERTPAPIER:
            msg = "Das Wertpapier fehlt. Wähle eines aus."
            raise EingabeUngueltigError(msg)

    def _pruefe_rest(self, waehrung: str | None) -> None:
        if self.einstand is not None and self.einstand < 0:
            msg = "Der Einstand darf nicht negativ sein. Gib an, was du insgesamt bezahlt hast."
            raise EingabeUngueltigError(msg)
        if self.angeschafft_am is not None and self.angeschafft_am > self.tag:
            msg = "Der Tag der Anschaffung liegt nach dem Tag der Einbuchung. Prüfe beide Tage."
            raise EingabeUngueltigError(msg)
        if waehrung is not None and _WAEHRUNG.fullmatch(waehrung) is None:
            msg = "Die Fremdwährung ist nicht erkennbar. Gib drei Buchstaben an, etwa USD."
            raise EingabeUngueltigError(msg)
        if self.umrechnungskurs is not None and waehrung is None:
            msg = "Zum Umrechnungskurs fehlt die Fremdwährung. Gib sie an, etwa USD."
            raise EingabeUngueltigError(msg)
        if self.notiz is not None and len(self.notiz) > NOTIZ_LAENGE:
            msg = f"Die Notiz ist zu lang. Kürze sie auf höchstens {NOTIZ_LAENGE} Zeichen."
            raise EingabeUngueltigError(msg)


@dataclass(frozen=True, slots=True)
class Kursangaben:
    """Kurs in Euro je Stück, bei einer Anleihe in Prozent des Nennwerts."""

    tag: date
    kurs: Decimal

    def __post_init__(self) -> None:
        _bis_heute(self.tag, "Der Tag des Kurses")
        _zahl(self.kurs, "Der Kurs")
        if self.kurs < 0:
            msg = "Der Kurs darf nicht negativ sein. Prüfe das Vorzeichen."
            raise EingabeUngueltigError(msg)


@dataclass(frozen=True, slots=True)
class Sparplanangaben:
    wertpapier_id: uuid.UUID
    betrag: Decimal = field(repr=False)
    rhythmus: Rhythmus
    beginn: date
    ende: date | None = None

    def __post_init__(self) -> None:
        _geld(self.betrag, "Der Betrag")
        _positiv(self.betrag, "Der Betrag")
        if self.ende is not None and self.ende < self.beginn:
            msg = "Das Ende liegt vor dem Beginn. Prüfe beide Tage."
            raise EingabeUngueltigError(msg)
