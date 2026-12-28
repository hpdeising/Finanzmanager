# SPDX-License-Identifier: AGPL-3.0-or-later
"""Beträge in fremder Währung für die Anzeige in Euro umrechnen (Fachkonzept Kap. 5.9; E-77).

Gespeichert wird kein umgerechneter Betrag. Ein Kurs nennt Einheiten der Währung je Euro.
"""

import uuid
from bisect import bisect_right
from collections import defaultdict
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass, field
from datetime import date
from decimal import Decimal
from typing import Final

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.kern.geld import EURO, runde_auf_cent, teile
from app.kern.wechselkurse.modelle import (
    EigenerWechselkurs,
    WechselkursStandZeile,
    WechselkursZeile,
)
from app.kern.wechselkurse.referenz import FRIST

Reihe = Sequence[tuple[date, Decimal]]
_NULL: Final = Decimal(0)


@dataclass(frozen=True, slots=True)
class Kurs:
    """Kurs, mit dem umgerechnet wurde, und sein Tag."""

    kurs: Decimal
    tag: date
    eigener: bool
    """Von der Person eingetragen, nicht von der EZB."""


@dataclass(frozen=True, slots=True)
class Umrechnung:
    """Betrag in Euro mit dem Kurs dahinter (Kap. 5.9, Nummer 10)."""

    betrag: Decimal
    kurs: Decimal
    tag: date
    eigener: bool


@dataclass(frozen=True, slots=True)
class Fremdbetrag:
    """Betrag in seiner Währung, der ohne Kurs in einer Summe fehlt."""

    waehrung: str
    betrag: Decimal


def _letzter(reihe: Reihe, tag: date) -> tuple[date, Decimal] | None:
    stelle = bisect_right(reihe, tag, key=lambda eintrag: eintrag[0])
    return reihe[stelle - 1] if stelle else None


@dataclass(frozen=True, slots=True)
class Kursbuch:
    """Kurse, die für eine Person gelten, je Währung nach Tag geordnet.

    ``bis`` ist der letzte Tag, für den die Kurse der EZB geladen sind.
    """

    bis: date | None = None
    ezb: Mapping[str, Reihe] = field(default_factory=dict[str, Reihe])
    eigene: Mapping[str, Reihe] = field(default_factory=dict[str, Reihe])

    def referenzkurs(self, waehrung: str, tag: date) -> Kurs | None:
        """Kurs der EZB, höchstens ``FRIST`` älter als der Tag; enden die geladenen Kurse früher,
        zählt die Frist ab ihrem Ende."""
        if self.bis is None:
            return None
        bis = min(tag, self.bis)
        gefunden = _letzter(self.ezb.get(waehrung, ()), bis)
        if gefunden is None or gefunden[0] < bis - FRIST:
            return None
        return Kurs(gefunden[1], gefunden[0], eigener=False)

    def eigener_kurs(self, waehrung: str, tag: date) -> Kurs | None:
        """Der letzte eigene Kurs bis zu diesem Tag, gleich wie alt."""
        eigener = _letzter(self.eigene.get(waehrung, ()), tag)
        return None if eigener is None else Kurs(eigener[1], eigener[0], eigener=True)

    def kurs(self, waehrung: str, tag: date) -> Kurs | None:
        """Kurs der EZB, sonst der letzte eigene, sonst keiner."""
        return self.referenzkurs(waehrung, tag) or self.eigener_kurs(waehrung, tag)

    def rechne_um(self, betrag: Decimal, waehrung: str, tag: date) -> Umrechnung | None:
        """Betrag in Euro, einmal am Ende auf Cent gerundet; ``None`` ohne Kurs und bei Euro."""
        kurs = None if waehrung == EURO else self.kurs(waehrung, tag)
        if kurs is None:
            return None
        return Umrechnung(
            runde_auf_cent(teile(betrag, kurs.kurs)), kurs.kurs, kurs.tag, kurs.eigener
        )

    def in_euro(self, betrag: Decimal, waehrung: str, tag: date) -> Decimal | None:
        """Wie ``rechne_um``, nur der Betrag; Euro und null brauchen keinen Kurs."""
        if waehrung == EURO or not betrag:
            return betrag
        umgerechnet = self.rechne_um(betrag, waehrung, tag)
        return None if umgerechnet is None else umgerechnet.betrag


@dataclass(slots=True)
class Eurosumme:
    """Summe in Euro aus gerundeten Beträgen, und was ihr fehlt, weil es keinen Kurs gibt."""

    kursbuch: Kursbuch
    betrag: Decimal = _NULL
    umgerechnet: bool = False
    ohne_kurs: dict[str, Decimal] = field(default_factory=dict[str, Decimal])

    def nimm(self, betrag: Decimal, waehrung: str, tag: date) -> Decimal | None:
        """Betrag dazuzählen und in Euro zurückgeben; ``None``, wenn er fehlt."""
        euro = self.kursbuch.in_euro(betrag, waehrung, tag)
        if euro is None:
            self.ohne_kurs[waehrung] = self.ohne_kurs.get(waehrung, _NULL) + betrag
            return None
        self.umgerechnet = self.umgerechnet or (waehrung != EURO and bool(betrag))
        self.betrag += euro
        return euro

    @property
    def fehlt(self) -> tuple[Fremdbetrag, ...]:
        """Was ohne Kurs in der Summe fehlt, je Währung."""
        return tuple(Fremdbetrag(w, b) for w, b in sorted(self.ohne_kurs.items()))


def aelteste_tage(tage: Iterable[tuple[str, date]]) -> dict[str, date]:
    """Bedarf für ``lade_kursbuch``: je Währung der älteste Tag."""
    ergebnis: dict[str, date] = {}
    for waehrung, tag in tage:
        ergebnis[waehrung] = min(tag, ergebnis.get(waehrung, tag))
    return ergebnis


def lade_kursbuch(session: Session, benutzer_id: uuid.UUID, bedarf: Mapping[str, date]) -> Kursbuch:
    """Kurse der Person für diese Währungen, jeweils ab dem ältesten Tag, der gebraucht wird."""
    fremd = {w: tag for w, tag in bedarf.items() if w != EURO}
    if not fremd:
        return Kursbuch()
    stand = session.get(WechselkursStandZeile, 1, populate_existing=True)
    bis = None if stand is None else stand.bis
    ezb: dict[str, list[tuple[date, Decimal]]] = defaultdict(list)
    if bis is not None:
        for waehrung, tag, kurs in session.execute(
            select(WechselkursZeile.waehrung, WechselkursZeile.tag, WechselkursZeile.kurs)
            .where(
                WechselkursZeile.waehrung.in_(fremd),
                WechselkursZeile.tag >= min(bis, *fremd.values()) - FRIST,
            )
            .order_by(WechselkursZeile.tag)
        ):
            ezb[waehrung].append((tag, kurs))
    eigene: dict[str, list[tuple[date, Decimal]]] = defaultdict(list)
    for zeile in session.scalars(
        select(EigenerWechselkurs)
        .where(
            EigenerWechselkurs.benutzer_id == benutzer_id, EigenerWechselkurs.waehrung.in_(fremd)
        )
        .order_by(EigenerWechselkurs.tag)
    ):
        eigene[zeile.waehrung].append((zeile.tag, zeile.kurs))
    return Kursbuch(bis, ezb, eigene)
