# SPDX-License-Identifier: AGPL-3.0-or-later
"""Wie sich ein Geldmarktfonds entwickelt hat (Fachkonzept Kap. 5.11, E-84): eingezahlt, ausgezahlt,
Zinsen, Gebühren und bei fremder Währung der Einfluss des Wechselkurses in Euro.

Gespeichert wird davon nichts. Steuern berechnet das Programm nicht.
"""

import uuid
from collections.abc import Sequence
from dataclasses import dataclass, field
from datetime import date, timedelta
from decimal import Decimal
from enum import StrEnum
from typing import Final

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.kern.geld import EURO
from app.kern.sicherheit import Person
from app.kern.wechselkurse import Kursbuch, lade_kursbuch
from app.kern.zeit import monate_spaeter
from app.module.konten.db import Kontotyp, Umsatzstand, UmsatzZeile
from app.module.konten.fehler import NichtMoeglichError
from app.module.konten.kategorien import zugeordnet
from app.module.konten.konten import sichtbares_konto

NULL: Final = Decimal(0)


class Fondszeitraum(StrEnum):
    DIESES_JAHR = "dieses_jahr"
    ZWOELF_MONATE = "zwoelf_monate"
    GESAMT = "gesamt"


@dataclass(frozen=True, slots=True)
class Bewegung:
    tag: date
    betrag: Decimal = field(repr=False)
    gebuehr: Decimal = field(repr=False)
    """Im Betrag enthalten, positiv."""
    ertrag: bool
    """Zins oder Gebühr; sonst Geld, das nur von einem Konto zum anderen geht."""


@dataclass(frozen=True, slots=True)
class Entwicklung:
    """Beträge in der Währung des Kontos, nur ``wechselkurs`` in Euro."""

    von: date
    bis: date
    waehrung: str
    bestand: Decimal = field(repr=False)
    """Zu Beginn des ersten Tages."""
    eingezahlt: Decimal = field(repr=False)
    ausgezahlt: Decimal = field(repr=False)
    zinsen: Decimal = field(repr=False)
    """Vor Abzug der Gebühren."""
    gebuehren: Decimal = field(repr=False)
    stand: Decimal = field(repr=False)
    wechselkurs: Decimal | None = field(default=None, repr=False)
    """Fehlt bei einem Konto in Euro und ohne Kurs."""
    kurs_fehlt_am: date | None = None
    """Der erste Tag, für den ein Kurs gebraucht wird und fehlt."""


def erster_tag(zeitraum: Fondszeitraum, stichtag: date) -> date | None:
    match zeitraum:
        case Fondszeitraum.DIESES_JAHR:
            return stichtag.replace(month=1, day=1)
        case Fondszeitraum.ZWOELF_MONATE:
            return monate_spaeter(stichtag, -12) + timedelta(days=1)
        case Fondszeitraum.GESAMT:
            return None


def berechne(
    bewegungen: Sequence[Bewegung],
    *,
    anfang: Decimal,
    anfang_am: date,
    von: date | None,
    bis: date,
    waehrung: str,
    kursbuch: Kursbuch,
) -> Entwicklung:
    """``anfang`` ist der Bestand zu Beginn von ``anfang_am``; ohne ``von`` zählt alles.

    Wechselkurs in Euro = Stand am Ende - Bestand zu Beginn - Einzahlungen + Auszahlungen -
    Nettozinsen, jeder Umsatz zum Kurs seines Tages und einzeln gerundet (Kap. 5.9, Nummer 4), der
    Bestand zum Kurs des Tages vor dem ersten.
    """
    beginn = min([anfang_am, *(b.tag for b in bewegungen)]) if von is None else von
    im_zeitraum = [b for b in bewegungen if beginn <= b.tag <= bis]
    bestand = anfang + sum((b.betrag for b in bewegungen if b.tag < beginn), NULL)
    stand = bestand + sum((b.betrag for b in im_zeitraum), NULL)
    ertraege = [b for b in im_zeitraum if b.ertrag]
    andere = [b.betrag for b in im_zeitraum if not b.ertrag]
    # Ein negativer Ertrag ohne genannte Gebühr ist selbst eine, etwa von Hand erfasst.
    gebuehren = [-b.betrag if not b.gebuehr and b.betrag < 0 else b.gebuehr for b in ertraege]
    wechselkurs, fehlt_am = None, None
    if waehrung != EURO:
        werte = [
            (bis, stand),
            (beginn - timedelta(days=1), -bestand),
            *((b.tag, -b.betrag) for b in im_zeitraum),
        ]
        euro = [(tag, kursbuch.in_euro(betrag, waehrung, tag)) for tag, betrag in werte]
        ohne = [tag for tag, wert in euro if wert is None]
        if ohne:
            fehlt_am = min(ohne)
        else:
            wechselkurs = sum((wert for _, wert in euro if wert is not None), NULL)
    return Entwicklung(
        von=beginn,
        bis=bis,
        waehrung=waehrung,
        bestand=bestand,
        eingezahlt=sum((b for b in andere if b > 0), NULL),
        ausgezahlt=-sum((b for b in andere if b < 0), NULL),
        zinsen=sum((b.betrag for b in ertraege), NULL) + sum(gebuehren, NULL),
        gebuehren=sum(gebuehren, NULL),
        stand=stand,
        wechselkurs=wechselkurs,
        kurs_fehlt_am=fehlt_am,
    )


def entwicklung(
    session: Session,
    *,
    person: Person,
    konto_id: uuid.UUID,
    zeitraum: Fondszeitraum,
    stichtag: date,
) -> Entwicklung:
    """Raises:
    UnbekanntError: wenn die Person das Konto nicht sieht.
    NichtMoeglichError: wenn es kein Geldmarktfonds ist.
    """
    konto = sichtbares_konto(session, person, konto_id)
    if konto.art != Kontotyp.GELDMARKTFONDS.value:
        msg = "Die Entwicklung gibt es nur für einen Geldmarktfonds."
        raise NichtMoeglichError(msg)
    bewegungen = [
        Bewegung(tag, betrag, gebuehr or NULL, ertrag)
        for tag, betrag, gebuehr, ertrag in session.execute(
            select(
                UmsatzZeile.buchungstag, UmsatzZeile.betrag, UmsatzZeile.gebuehr, ~zugeordnet()
            ).where(
                UmsatzZeile.bankkonto_id == konto.id,
                UmsatzZeile.stand == Umsatzstand.GEBUCHT.value,
                UmsatzZeile.buchungstag <= stichtag,
            )
        )
    ]
    von = erster_tag(zeitraum, stichtag)
    fruehester = min([stichtag, konto.anfang_am, *(b.tag for b in bewegungen)])
    return berechne(
        bewegungen,
        anfang=konto.anfangsbestand,
        anfang_am=konto.anfang_am,
        von=von,
        bis=stichtag,
        waehrung=konto.waehrung,
        kursbuch=lade_kursbuch(
            session,
            person.benutzer_id,
            {konto.waehrung: (von or fruehester) - timedelta(days=1)},
        ),
    )
