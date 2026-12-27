# SPDX-License-Identifier: AGPL-3.0-or-later
"""Was der Nutzer zu einer eigenen Forderung angibt, geprüft (Fachkonzept Kap. 4.5, E-70).

Keine Meldung nennt einen Namen, einen Betrag oder einen anderen Wert.
"""

import uuid
from dataclasses import dataclass, field
from datetime import date
from decimal import Decimal
from typing import Final

from app.kern.geld import runde_auf_cent, speicherbar
from app.kern.stammdaten import LAENDER
from app.kern.zeit import heute, zukunftsmeldung
from app.module.forderungen.db import (
    ANRECHNUNGSREGELN,
    ANSCHRIFT_LAENGE,
    BESTANDTEILARTEN,
    EREIGNISTYPEN,
    NAME_LAENGE,
    NOTIZ_LAENGE,
    Forderungstitelart,
)
from app.module.forderungen.fehler import EingabeUngueltigError
from app.rechenwerk import (
    Aktenparameter,
    Bestandteil,
    Bestandteilart,
    Ereignis,
    Ereignistyp,
    Zinsregel,
)
from app.rechenwerk.verjaehrung import Pruefpunkte

# Nur bei diesen Ereignissen richtet sich eine Frist nach dem Land des Gerichts (Kap. 5.4, 5.5).
MIT_GERICHT: Final = frozenset(
    {
        Ereignistyp.ZUSTELLUNG_VOLLSTRECKUNGSBESCHEID,
        Ereignistyp.ZUSTELLUNG_URTEIL,
        Ereignistyp.ZUSTELLUNG_KOSTENFESTSETZUNGSBESCHLUSS,
    }
)


def _einzeilig(wert: str | None, was: str, *, pflicht: bool = False) -> str | None:
    text = " ".join((wert or "").split()) or None
    if text is None and pflicht:
        msg = f"{was} fehlt. Bitte ergänzen."
        raise EingabeUngueltigError(msg)
    if text is not None and len(text) > NAME_LAENGE:
        msg = f"{was} ist zu lang. Erlaubt sind höchstens {NAME_LAENGE} Zeichen."
        raise EingabeUngueltigError(msg)
    return text


def _mehrzeilig(wert: str | None, was: str, laenge: int) -> str | None:
    text = (wert or "").strip() or None
    if text is not None and len(text) > laenge:
        msg = f"{was} ist zu lang. Erlaubt sind höchstens {laenge} Zeichen."
        raise EingabeUngueltigError(msg)
    return text


def geprueft_betrag(wert: Decimal) -> Decimal:
    """Positiver Betrag mit höchstens zwei Nachkommastellen."""
    try:
        speicherbar(wert)
    except (TypeError, ValueError):
        msg = (
            "Der Betrag ist zu groß oder hat zu viele Nachkommastellen. Gib ihn auf den Cent "
            "genau an."
        )
        raise EingabeUngueltigError(msg) from None
    if wert <= 0 or runde_auf_cent(wert) != wert:
        msg = (
            "Der Betrag ist nicht größer als null oder hat mehr als zwei Nachkommastellen. Gib "
            "ihn auf den Cent genau an."
        )
        raise EingabeUngueltigError(msg)
    return wert


def nicht_in_zukunft(tag: date | None, was: str) -> None:
    if tag is not None and tag > heute():
        raise EingabeUngueltigError(zukunftsmeldung(was))


@dataclass(frozen=True, slots=True)
class Schuldnerangaben:
    name: str = field(repr=False)
    anschrift: str | None = field(default=None, repr=False)
    kontakt: str | None = field(default=None, repr=False)
    notiz: str | None = field(default=None, repr=False)

    def __post_init__(self) -> None:
        object.__setattr__(self, "name", _einzeilig(self.name, "Der Name", pflicht=True))
        for spalte, was, laenge in (
            ("anschrift", "Die Anschrift", ANSCHRIFT_LAENGE),
            ("kontakt", "Der Kontakt", ANSCHRIFT_LAENGE),
            ("notiz", "Die Notiz", NOTIZ_LAENGE),
        ):
            object.__setattr__(self, spalte, _mehrzeilig(getattr(self, spalte), was, laenge))


@dataclass(frozen=True, slots=True)
class Forderungsangaben:
    """Kopf einer Forderung; Rechenvorgaben und Prüfpunkte mit den Voreinstellungen des
    Moduls (Kap. 5.1, 5.5)."""

    schuldner_id: uuid.UUID
    bezeichnung: str = field(repr=False)
    rechtsgrund: str | None = field(default=None, repr=False)
    notiz: str | None = field(default=None, repr=False)
    parameter: Aktenparameter = field(default_factory=Aktenparameter)
    pruefpunkte: Pruefpunkte = field(default_factory=Pruefpunkte)

    def __post_init__(self) -> None:
        object.__setattr__(
            self, "bezeichnung", _einzeilig(self.bezeichnung, "Die Bezeichnung", pflicht=True)
        )
        object.__setattr__(self, "rechtsgrund", _einzeilig(self.rechtsgrund, "Der Rechtsgrund"))
        object.__setattr__(self, "notiz", _mehrzeilig(self.notiz, "Die Notiz", NOTIZ_LAENGE))
        if self.parameter.anrechnung not in ANRECHNUNGSREGELN:
            msg = "Diese Anrechnungsregel gibt es bei eigenen Forderungen nicht. Wähle eine andere."
            raise EingabeUngueltigError(msg)


@dataclass(frozen=True, slots=True)
class Bestandteilangaben:
    """Ein Teil der Forderung. Zinsen gibt es nur nach Regeln, die der Nutzer einträgt (E-70)."""

    art: Bestandteilart
    betrag: Decimal = field(repr=False)
    bezeichnung: str | None = field(default=None, repr=False)
    entstanden_am: date | None = None
    faellig_am: date | None = None
    kenntnis_am: date | None = None
    zinsregeln: tuple[Zinsregel, ...] = ()

    def __post_init__(self) -> None:
        object.__setattr__(self, "bezeichnung", _einzeilig(self.bezeichnung, "Die Bezeichnung"))
        if self.art not in BESTANDTEILARTEN:
            msg = "Diese Art gibt es bei eigenen Forderungen nicht. Wähle eine andere."
            raise EingabeUngueltigError(msg)
        geprueft_betrag(self.betrag)
        nicht_in_zukunft(self.entstanden_am, "Der Tag der Entstehung")
        pruefe_faelligkeit(self.entstanden_am, self.faellig_am)
        self.als_bestandteil("pruefung")

    def als_bestandteil(self, kennung: str) -> Bestandteil:
        """Für die Berechnung; prüft die Zinsregeln (Kap. 5.2)."""
        return Bestandteil(
            kennung,
            self.art,
            self.betrag,
            self.zinsregeln,
            self.entstanden_am,
            faellig_am=self.faellig_am,
            kenntnis_am=self.kenntnis_am,
        )


def pruefe_faelligkeit(entstanden_am: date | None, faellig_am: date | None) -> None:
    if entstanden_am is not None and faellig_am is not None and faellig_am < entstanden_am:
        msg = "Die Fälligkeit liegt vor dem Tag der Entstehung. Prüfe beide Tage."
        raise EingabeUngueltigError(msg)


@dataclass(frozen=True, slots=True)
class Titelangaben:
    art: Forderungstitelart
    stelle: str | None = field(default=None, repr=False)
    aktenzeichen: str | None = field(default=None, repr=False)
    land: str | None = None
    erlassen_am: date | None = None

    def __post_init__(self) -> None:
        object.__setattr__(self, "stelle", _einzeilig(self.stelle, "Gericht oder Stelle"))
        object.__setattr__(self, "aktenzeichen", _einzeilig(self.aktenzeichen, "Das Aktenzeichen"))
        if self.land is not None and self.land not in LAENDER:
            msg = "Dieses Bundesland gibt es nicht. Wähle eines aus der Liste."
            raise EingabeUngueltigError(msg)
        nicht_in_zukunft(self.erlassen_am, "Der Tag des Titels")


@dataclass(frozen=True, slots=True)
class Wiedervorlageangaben:
    betreff: str = field(repr=False)
    faellig_am: date
    notiz: str | None = field(default=None, repr=False)
    erledigt_am: date | None = None

    def __post_init__(self) -> None:
        object.__setattr__(self, "betreff", _einzeilig(self.betreff, "Der Betreff", pflicht=True))
        object.__setattr__(self, "notiz", _mehrzeilig(self.notiz, "Die Notiz", NOTIZ_LAENGE))
        nicht_in_zukunft(self.erledigt_am, "Der Tag der Erledigung")


@dataclass(frozen=True, slots=True)
class Schriftstueckangaben:
    bezeichnung: str | None = field(default=None, repr=False)
    datum_schreiben: date | None = None
    versendet_am: date | None = None

    def __post_init__(self) -> None:
        object.__setattr__(self, "bezeichnung", _einzeilig(self.bezeichnung, "Die Bezeichnung"))
        nicht_in_zukunft(self.versendet_am, "Der Tag des Versands")


def pruefe_ereignis(ereignis: Ereignis) -> None:
    """Ein Ereignis ohne Buchung, das auf die Forderung wirkt; mit Tag, nicht in der Zukunft.

    Raises:
        EingabeUngueltigError: bei einem anderen Typ oder unpassenden Angaben.
    """
    zurueckgegeben = ereignis.typ is Ereignistyp.ZAHLUNG and ereignis.zurueckgegeben
    if ereignis.typ not in EREIGNISTYPEN and not zurueckgegeben:
        msg = "Dieses Ereignis gibt es bei eigenen Forderungen nicht. Wähle ein anderes."
        raise EingabeUngueltigError(msg)
    if ereignis.datum is None:
        msg = "Der Tag fehlt. Gib ihn an."
        raise EingabeUngueltigError(msg)
    nicht_in_zukunft(ereignis.datum, "Der Tag")
    if ereignis.typ is Ereignistyp.RATENPLAN_VEREINBART and ereignis.rate is None:
        msg = "Beim Ratenplan fehlt die Rate. Gib an, wie viel jeweils gezahlt wird."
        raise EingabeUngueltigError(msg)
    if ereignis.gericht_land is not None and ereignis.typ not in MIT_GERICHT:
        msg = (
            "Das Land des Gerichts gibt es nur bei der Zustellung eines Titels. Lass das Feld leer."
        )
        raise EingabeUngueltigError(msg)
    for betrag in (ereignis.rate, ereignis.betrag):
        if betrag is not None:
            geprueft_betrag(betrag)
