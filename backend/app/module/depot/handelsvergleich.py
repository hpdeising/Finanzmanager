# SPDX-License-Identifier: AGPL-3.0-or-later
"""Kurs einer Kennung mit dem Preis des letzten Handels vergleichen (Fachkonzept Kap. 5.7, E-81).

Ein Hinterlegungsschein trägt fast denselben Namen wie die Aktie, sein Kurs weicht aber oft um ein
Vielfaches ab. Der Vergleich liest nur: Er ändert keinen Bestand, keinen Einstand und keinen Kurs.
"""

import uuid
from collections.abc import Sequence
from dataclasses import dataclass, field
from datetime import date
from decimal import Decimal
from typing import Final

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.kern.geld import multipliziere, runde_auf_cent, runde_stueck, runde_ungefaehr, teile
from app.kern.sicherheit import Person, Schluesselbund
from app.module.depot.bestand import Vorgang, Vorgangsart
from app.module.depot.db import DepotVorgang, DepotZeile
from app.module.depot.depots import eigenes_wertpapier
from app.module.depot.inhalt import als_vorgaenge

AUFFAELLIG_AB: Final = Decimal(3)
"""Ab diesem Faktor zwischen Kurs und Preis je Stück warnt das Programm; eine Produkteinstellung."""


@dataclass(frozen=True, slots=True)
class Auffaelligkeit:
    """Der letzte Handel, zu dem ein Kurs nicht passt. Gerundet ist nur für die Anzeige."""

    preis: Decimal = field(repr=False)
    """In Euro je Stück, ohne Gebühr und Steuer, auf den Stand des Kurstags gebracht."""
    tag: date
    art: Vorgangsart
    faktor: Decimal
    kurs_hoeher: bool
    bereinigt: bool
    """Eine Teilung zwischen Handel und Kurs ist eingerechnet."""


def vergleiche(
    depots: Sequence[Sequence[Vorgang]], kurs: Decimal, kurstag: date
) -> Auffaelligkeit | None:
    """``depots`` enthält je Depot die geltenden Vorgänge des Wertpapiers; ``None``, wenn der Kurs
    passt oder es keinen Handel mit einem Preis gibt."""
    handel = max(
        (
            (v.tag, depot, v.laufnummer, v)
            for depot, vorgaenge in enumerate(depots)
            for v in vorgaenge
            if v.art in (Vorgangsart.KAUF, Vorgangsart.VERKAUF)
        ),
        key=lambda eintrag: eintrag[:3],
        default=None,
    )
    if handel is None:
        return None
    _, depot, _, letzter = handel
    if letzter.betrag <= 0 or letzter.stueck <= 0:
        return None
    # Der Preis bleibt bis zum Schluss ein Bruch, damit an der Grenze nichts gerundet ist.
    betrag, stueck, bereinigt = letzter.betrag, letzter.stueck, False
    for neu, alt in _teilungen(depots, depot, letzter, kurstag):
        betrag, stueck = multipliziere(betrag, alt), multipliziere(stueck, neu)
        bereinigt = True
    wert = multipliziere(kurs, stueck)
    groesser, kleiner = max(wert, betrag), min(wert, betrag)
    if kleiner <= 0 or groesser < multipliziere(AUFFAELLIG_AB, kleiner):
        return None
    preis = teile(betrag, stueck)
    return Auffaelligkeit(
        preis=runde_auf_cent(preis) if preis >= 1 else runde_stueck(preis),
        tag=letzter.tag,
        art=letzter.art,
        faktor=runde_ungefaehr(teile(groesser, kleiner)),
        kurs_hoeher=wert > betrag,
        bereinigt=bereinigt,
    )


def _teilungen(
    depots: Sequence[Sequence[Vorgang]], depot: int, handel: Vorgang, kurstag: date
) -> list[tuple[Decimal, Decimal]]:
    """Verhältnisse neu zu alt zwischen Handel und Kurs. Liegt die Teilung erst nach dem Kurs und
    vor dem Handel, ist das Verhältnis umgekehrt; dieselbe in mehreren Depots zählt einmal."""
    gefunden: dict[tuple[date, Decimal], tuple[Decimal, Decimal]] = {}
    for nummer, vorgaenge in enumerate(depots):
        for v in vorgaenge:
            if v.art is not Vorgangsart.TEILUNG or v.neu is None or v.alt is None:
                continue
            nach_handel = v.tag > handel.tag or (
                nummer == depot and (v.tag, v.laufnummer) > (handel.tag, handel.laufnummer)
            )
            nach_kurs = v.tag > kurstag
            if nach_handel == nach_kurs:
                continue
            verhaeltnis = (v.neu, v.alt) if nach_handel else (v.alt, v.neu)
            gefunden[v.tag, teile(*verhaeltnis)] = verhaeltnis
    return list(gefunden.values())


def pruefe(
    session: Session,
    *,
    person: Person,
    bund: Schluesselbund,
    wertpapier_id: uuid.UUID,
    kurs: Decimal,
    kurstag: date,
    datei: Sequence[Vorgang] = (),
) -> Auffaelligkeit | None:
    """Wie ``vergleiche``, mit den geltenden Vorgängen aus allen eigenen Depots.

    ``datei`` enthält dazu die Zeilen eines Auszugs, der gerade eingelesen wird; am selben Tag geht
    das Depot vor.

    Raises:
        UnbekanntError: siehe ``eigenes_wertpapier``.
    """
    papier = eigenes_wertpapier(session, person, wertpapier_id)
    zeilen: dict[uuid.UUID, list[DepotVorgang]] = {}
    for zeile in session.scalars(
        select(DepotVorgang)
        .join(DepotZeile, DepotZeile.id == DepotVorgang.depot_id)
        .where(
            DepotZeile.haushalt_id == person.haushalt_id,
            DepotZeile.eigentuemer_id == person.benutzer_id,
            DepotVorgang.storniert_am.is_(None),
        )
        .order_by(DepotZeile.angelegt_am, DepotZeile.id)
    ):
        zeilen.setdefault(zeile.depot_id, []).append(zeile)
    reihen: list[Sequence[Vorgang]] = [datei]
    for vorgaenge in zeilen.values():
        # Die Reihenfolge am Tag ergibt sich aus allen Vorgängen des Depots (E-74).
        paare = zip(vorgaenge, als_vorgaenge(bund, vorgaenge), strict=True)
        reihen.append([v for zeile, v in paare if zeile.wertpapier_id == papier.id])
    return vergleiche(reihen, kurs, kurstag)
