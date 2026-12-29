# SPDX-License-Identifier: AGPL-3.0-or-later
"""Importe eines Kontos lesen, ihre Dubletten bestätigen und sie zurücknehmen (Fachkonzept
Kap. 8; E-68, E-76, E-78)."""

import uuid
from collections import Counter
from collections.abc import Iterable
from dataclasses import dataclass
from datetime import date, datetime
from decimal import Decimal

from sqlalchemy import delete, func, select
from sqlalchemy.orm import Session

from app.kern.ledger import salden
from app.kern.sicherheit import Person
from app.kern.zeit import tag_von
from app.module.konten.auszug.plan import glieder_von
from app.module.konten.db import (
    Auszugsformat,
    Bankkonto,
    Fondszeile,
    Umsatzimport,
    Umsatzstand,
    UmsatzZeile,
)
from app.module.konten.dubletten import steht_in_frueherem_import
from app.module.konten.fehler import NichtMoeglichError, UnbekanntError
from app.module.konten.kategorien import sperre_eigene_konten
from app.module.konten.konten import eigenes_konto, sichtbares_konto
from app.module.konten.stand import Fixpunkt, gruppe_von, setze_fixpunkt, ziehe_anfang_nach
from app.module.konten.zeilen import storniere_zeilen


@dataclass(frozen=True, slots=True)
class Importdaten:
    """Ein Import mit dem Vergleich seines Schlusssaldos.

    ``berechnet`` ist der Stand des Kontos samt Töpfen am Tag des Schlusssaldos, jetzt berechnet:
    Bestätigt die Person eine mögliche Dublette, ändert er sich.
    """

    id: uuid.UUID
    angelegt_am: datetime
    format: Auszugsformat
    zeilen: int
    von: date
    bis: date
    gebucht: int
    moegliche_dubletten: int
    aus_frueherem_import: int
    """Davon solche, die sich zusammen als doppelt bestätigen lassen."""
    storniert: int
    """Zeilen, für die kein Umsatz mehr gilt; ein verschobener gilt in seinem Topf weiter."""
    schlusssaldo: Decimal | None
    schlusssaldo_am: date | None
    berechnet: Decimal | None
    weitere_konten: int
    """In so viele andere Konten ging dieselbe Datei; zurücknehmen lässt sich nur alles."""


def uebernimm_stand(session: Session, *, person: Person, import_id: uuid.UUID) -> None:
    """Schlusssaldo eines Imports als bekannten Stand des Kontos eintragen (Kap. 8, E-76).

    Raises:
        UnbekanntError, KeinRechtError: wenn die Person das Konto nicht ändern darf.
        NichtMoeglichError: wenn die Datei keinen nannte.
    """
    lauf = _eigener_import(session, person, import_id)
    if lauf.schlusssaldo is None or lauf.schlusssaldo_am is None:
        msg = "Die Datei nannte keinen Saldo. Gib den Stand am Konto selbst an."
        raise NichtMoeglichError(msg)
    konto = session.get_one(Bankkonto, lauf.bankkonto_id)
    offen = lauf.schlusssaldo_am >= tag_von(lauf.angelegt_am)
    setze_fixpunkt(session, konto, Fixpunkt(lauf.schlusssaldo_am, lauf.schlusssaldo, offen))
    ziehe_anfang_nach(session, konto)


def importe(session: Session, *, person: Person, konto_id: uuid.UUID) -> list[Importdaten]:
    """Importe eines Kontos, das die Person sieht, der jüngste zuerst. Ein Topf hat keine: Die
    Bank nennt ihn nur im Auszug des Kontos darüber.

    Raises:
        UnbekanntError: wenn die Person das Konto nicht sieht.
    """
    konto = sichtbares_konto(session, person, konto_id)
    laeufe = session.scalars(
        select(Umsatzimport)
        .where(Umsatzimport.bankkonto_id == konto.id)
        .order_by(Umsatzimport.angelegt_am.desc(), Umsatzimport.id)
    ).all()
    if not laeufe:
        return []
    zahlen: dict[uuid.UUID | None, Counter[str]] = {}
    for import_id, stand, anzahl in session.execute(
        select(UmsatzZeile.import_id, UmsatzZeile.stand, func.count())
        .where(UmsatzZeile.import_id.in_([lauf.id for lauf in laeufe]))
        .group_by(UmsatzZeile.import_id, UmsatzZeile.stand)
    ):
        zahlen.setdefault(import_id, Counter())[stand] = anzahl
    gemeinsam: Counter[uuid.UUID | None] = Counter()
    if any(z[Umsatzstand.MOEGLICHE_DUBLETTE.value] for z in zahlen.values()):
        glieder = glieder_von(session, gruppe_von(session, konto).ids)
        gemeinsam.update(
            glied.import_id
            for umsatz_id, glied in glieder.items()
            if steht_in_frueherem_import(umsatz_id, glieder)
        )
    andere = {
        datei_id: anzahl - 1
        for datei_id, anzahl in session.execute(
            select(Umsatzimport.datei_id, func.count())
            .where(Umsatzimport.datei_id.in_([lauf.datei_id for lauf in laeufe]))
            .group_by(Umsatzimport.datei_id)
        )
    }
    staende = _staende(session, konto, {lauf.schlusssaldo_am for lauf in laeufe})
    return [
        _daten(
            lauf,
            zahlen.get(lauf.id, Counter()),
            gemeinsam[lauf.id],
            staende.get(lauf.schlusssaldo_am),
            andere[lauf.datei_id],
        )
        for lauf in laeufe
    ]


def _staende(
    session: Session, konto: Bankkonto, tage: Iterable[date | None]
) -> dict[date | None, Decimal]:
    """Stand des Kontos samt Töpfen am Ende der Tage; vor dem Beginn kennt das Programm keinen."""
    konto_ids = [k.konto_id for k in gruppe_von(session, konto).alle]
    return {
        tag: sum(salden(session, konto_ids=konto_ids, stichtag=tag).values(), Decimal(0))
        for tag in tage
        if tag is not None and tag >= konto.anfang_am
    }


def _daten(
    lauf: Umsatzimport,
    zahlen: Counter[str],
    aus_frueherem_import: int,
    berechnet: Decimal | None,
    weitere_konten: int,
) -> Importdaten:
    gelten = sum(n for stand, n in zahlen.items() if stand != Umsatzstand.STORNIERT.value)
    return Importdaten(
        id=lauf.id,
        angelegt_am=lauf.angelegt_am,
        format=Auszugsformat(lauf.format),
        zeilen=lauf.zeilen,
        von=lauf.von,
        bis=lauf.bis,
        gebucht=zahlen[Umsatzstand.GEBUCHT.value],
        moegliche_dubletten=zahlen[Umsatzstand.MOEGLICHE_DUBLETTE.value],
        aus_frueherem_import=aus_frueherem_import,
        storniert=lauf.zeilen - gelten,
        schlusssaldo=lauf.schlusssaldo,
        schlusssaldo_am=lauf.schlusssaldo_am,
        berechnet=berechnet,
        weitere_konten=weitere_konten,
    )


def _eigener_import(session: Session, person: Person, import_id: uuid.UUID) -> Umsatzimport:
    """Import in ein eigenes Konto zum Ändern; alle Konten der Person sind gesperrt."""
    lauf = session.get(Umsatzimport, import_id)
    if lauf is None or lauf.haushalt_id != person.haushalt_id:
        raise UnbekanntError(str(import_id))
    sperre_eigene_konten(session, person)
    eigenes_konto(session, person, lauf.bankkonto_id)
    return lauf


def bestaetige_dubletten(
    session: Session, *, person: Person, import_id: uuid.UUID, anzahl: int
) -> None:
    """Alle offenen Zeilen, die einem Umsatz aus einem anderen Import gleichen, als doppelt
    bestätigen (Kap. 8). Jede Entscheidung lässt sich einzeln zurücknehmen.

    ``anzahl`` ist die Zahl, die die Person gesehen und bestätigt hat.

    Raises:
        UnbekanntError, KeinRechtError: wenn die Person das Konto nicht ändern darf.
        NichtMoeglichError: wenn es keine gibt oder inzwischen eine andere Zahl.
    """
    lauf = _eigener_import(session, person, import_id)
    gruppe = gruppe_von(session, session.get_one(Bankkonto, lauf.bankkonto_id))
    glieder = glieder_von(session, gruppe.ids)
    ids = [
        umsatz_id
        for umsatz_id, glied in glieder.items()
        if glied.import_id == import_id and steht_in_frueherem_import(umsatz_id, glieder)
    ]
    if not ids or len(ids) != anzahl:
        msg = "Die Umsätze haben sich inzwischen geändert. Lade die Seite neu."
        raise NichtMoeglichError(msg)
    for zeile in session.scalars(
        select(UmsatzZeile)
        .where(UmsatzZeile.id.in_(ids))
        .order_by(UmsatzZeile.position)
        .execution_options(populate_existing=True)
    ):
        zeile.stand = Umsatzstand.DUBLETTE.value
    session.flush()


def nimm_zurueck(session: Session, *, person: Person, import_id: uuid.UUID) -> int:
    """Alle Umsätze einer Datei stornieren, in allen Konten, in die sie ging, etwa nach einer Datei
    des falschen Kontos. Angelegte Konten bleiben.

    Liefert die Zahl der stornierten Umsätze.

    Raises:
        UnbekanntError, KeinRechtError: wenn die Person das Konto nicht ändern darf.
        NichtMoeglichError: wenn schon alle storniert sind.
    """
    lauf = _eigener_import(session, person, import_id)
    zeilen = session.scalars(
        select(UmsatzZeile)
        .join(Umsatzimport, Umsatzimport.id == UmsatzZeile.import_id)
        .where(
            Umsatzimport.datei_id == lauf.datei_id,
            UmsatzZeile.stand != Umsatzstand.STORNIERT.value,
        )
        .order_by(UmsatzZeile.import_id, UmsatzZeile.position)
        .execution_options(populate_existing=True)
    ).all()
    if not zeilen:
        msg = "Alle Umsätze dieses Imports sind schon storniert. Lade die Seite neu."
        raise NichtMoeglichError(msg)
    storniere_zeilen(session, zeilen)
    session.execute(delete(Fondszeile).where(Fondszeile.datei_id == lauf.datei_id))
    for konto in session.scalars(
        select(Bankkonto)
        .join(Umsatzimport, Umsatzimport.bankkonto_id == Bankkonto.id)
        .where(Umsatzimport.datei_id == lauf.datei_id)
        .distinct()
    ).all():
        ziehe_anfang_nach(session, konto)
    return len(zeilen)
