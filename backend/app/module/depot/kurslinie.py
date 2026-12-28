# SPDX-License-Identifier: AGPL-3.0-or-later
"""Kurslinien über zwölf Monate aus den gespeicherten Kursen (Fachkonzept Kap. 5.7 „Auswerten“
Nr. 7 und 8; E-82).

Nichts wird geschätzt, aufgefüllt oder von selbst abgerufen. Kurswert und Gewinn benutzen die
bereinigten Kurse nie.
"""

import uuid
from collections import defaultdict
from collections.abc import Collection, Iterable, Mapping, Sequence
from dataclasses import dataclass, field
from datetime import date, timedelta
from decimal import Decimal
from typing import Final

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.kern.geld import multipliziere, runde_stueck, teile
from app.module.depot.auswertung import zwoelf_monate
from app.module.depot.bestand import Vorgangsart, Wertpapierart
from app.module.depot.db import DepotVorgang, KursZeile
from app.module.depot.inhalt import Depot

LUECKE: Final = timedelta(days=31)


@dataclass(frozen=True, slots=True)
class Kurspunkt:
    tag: date
    kurs: Decimal = field(repr=False)


@dataclass(frozen=True, slots=True)
class Teilung:
    tag: date
    neu: Decimal
    alt: Decimal


Abschnitte = tuple[tuple[Kurspunkt, ...], ...]


def bereinige(kurse: Iterable[Kurspunkt], teilungen: Collection[Teilung]) -> list[Kurspunkt]:
    """Kurse von vor einer Teilung mal alt durch neu; dieselbe Teilung zählt einmal."""
    einmal = {(t.tag, teile(t.neu, t.alt)): t for t in teilungen}.values()
    if not einmal:
        return list(kurse)
    ergebnis: list[Kurspunkt] = []
    for k in kurse:
        spaeter = [t for t in einmal if t.tag > k.tag]
        zaehler = multipliziere(k.kurs, *(t.alt for t in spaeter))
        ergebnis.append(
            Kurspunkt(k.tag, runde_stueck(teile(zaehler, multipliziere(*(t.neu for t in spaeter)))))
        )
    return ergebnis


def zerlege(kurse: Iterable[Kurspunkt]) -> Abschnitte:
    """Aufsteigend geordnete Kurse; bei mehr als 31 Tagen dazwischen reißt die Linie."""
    abschnitte: list[list[Kurspunkt]] = []
    for k in kurse:
        if not abschnitte or k.tag - abschnitte[-1][-1].tag > LUECKE:
            abschnitte.append([])
        abschnitte[-1].append(k)
    return tuple(tuple(a) for a in abschnitte)


def lade_linien(
    session: Session, wertpapier_ids: Sequence[uuid.UUID], stichtag: date
) -> dict[uuid.UUID, Abschnitte]:
    """Linien eigener Wertpapiere; die Teilungen stammen aus allen Depots der Person, denn ein
    Wertpapier gehört genau einer."""
    teilungen: defaultdict[uuid.UUID, list[Teilung]] = defaultdict(list)
    for papier, tag, neu, alt in session.execute(
        select(
            DepotVorgang.wertpapier_id,
            DepotVorgang.tag,
            DepotVorgang.verhaeltnis_neu,
            DepotVorgang.verhaeltnis_alt,
        ).where(
            DepotVorgang.wertpapier_id.in_(wertpapier_ids),
            DepotVorgang.art == Vorgangsart.TEILUNG.value,
            DepotVorgang.storniert_am.is_(None),
            DepotVorgang.tag <= stichtag,
        )
    ):
        if papier is not None and neu is not None and alt is not None:
            teilungen[papier].append(Teilung(tag, neu, alt))
    kurse: defaultdict[uuid.UUID, list[Kurspunkt]] = defaultdict(list)
    for papier, tag, kurs in session.execute(
        select(KursZeile.wertpapier_id, KursZeile.tag, KursZeile.kurs)
        .where(
            KursZeile.wertpapier_id.in_(wertpapier_ids),
            KursZeile.tag.between(zwoelf_monate(stichtag), stichtag),
        )
        .order_by(KursZeile.wertpapier_id, KursZeile.tag)
    ):
        kurse[papier].append(Kurspunkt(tag, kurs))
    return {papier: zerlege(bereinige(k, teilungen[papier])) for papier, k in kurse.items()}


def aeltere_kurse_fehlen(
    depot: Depot, linien: Mapping[uuid.UUID, Abschnitte], stichtag: date
) -> bool:
    """Ob mindestens der Hälfte der Wertpapiere im Bestand ältere Kurse fehlen (Nr. 8).

    Anleihen zählen nicht, weil es für sie keinen Abruf gibt.
    """
    erster: dict[uuid.UUID, date] = {}
    for v in depot.vorgaenge:
        if v.wertpapier_id is not None and not v.storniert:
            erster[v.wertpapier_id] = min(v.tag, erster.get(v.wertpapier_id, v.tag))
    papiere = [
        p.wertpapier.id for p in depot.bestaende if p.wertpapier.art is not Wertpapierart.ANLEIHE
    ]
    fehlend = 0
    for papier in papiere:
        ab = max(zwoelf_monate(stichtag), erster[papier])
        linie = linien.get(papier)
        # Ohne Kurs bis zum Stichtag fehlt er erst, wenn er schon da sein müsste.
        fehlend += (linie[0][0].tag if linie else stichtag) - ab > LUECKE
    return fehlend > 0 and fehlend * 2 >= len(papiere)
