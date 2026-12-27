# SPDX-License-Identifier: AGPL-3.0-or-later
"""Kontoauszug in ein eigenes Konto einlesen (Fachkonzept Kap. 8, E-68).

Anders als der Import für Verbindlichkeiten speichert dieser jede Zeile, auch Gutschriften und
Rückbuchungen. Mögliche Dubletten werden markiert, nie verworfen, und zählen erst nach der
Bestätigung. Die Datei liest der Server nur im Speicher.
"""

import uuid
from dataclasses import dataclass
from datetime import date, datetime
from decimal import Decimal

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.kern.import_ import Format
from app.kern.ledger import saldo
from app.kern.sicherheit import Person, Schluesselbund
from app.kern.zeit import tag_von
from app.module.konten.auszug import Antwort, Auszug, Plan, glieder_von, plane
from app.module.konten.db import Bankkonto, Umsatzimport, Umsatzstand, UmsatzZeile
from app.module.konten.dubletten import steht_in_frueherem_import
from app.module.konten.fehler import EingabeUngueltigError, NichtMoeglichError, UnbekanntError
from app.module.konten.kategorien import sperre_eigene_konten
from app.module.konten.konten import eigenes_konto, sichtbares_konto
from app.module.konten.stand import Fixpunkt, setze_fixpunkt, ziehe_anfang_nach
from app.module.konten.umsaetze import frage_enthalten, neuer_umsatz, storniere_zeile


@dataclass(frozen=True, slots=True)
class Importdaten:
    """Ein Import mit dem Vergleich seines Schlusssaldos.

    ``berechnet`` ist der Stand des Kontos am Tag des Schlusssaldos, jetzt berechnet: Bestätigt
    die Person eine mögliche Dublette, ändert er sich.
    """

    id: uuid.UUID
    angelegt_am: datetime
    format: Format
    zeilen: int
    von: date
    bis: date
    gebucht: int
    moegliche_dubletten: int
    aus_frueherem_import: int
    """Davon solche, die sich zusammen als doppelt bestätigen lassen."""
    storniert: int
    schlusssaldo: Decimal | None
    schlusssaldo_am: date | None
    berechnet: Decimal | None


def lies_ein(
    session: Session,
    *,
    person: Person,
    bund: Schluesselbund,
    konto_id: uuid.UUID,
    auszug: Auszug,
) -> uuid.UUID:
    """Alle Zeilen einer Datei speichern und buchen, ganz oder gar nicht. Liefert die ID.

    Raises:
        UnbekanntError, KeinRechtError: wenn die Person das Konto nicht ändern darf.
        NichtMoeglichError, EingabeUngueltigError: siehe ``plane``.
        EingabeUngueltigError: auch, wenn die Antwort zum Tag des bekannten Stands fehlt.
    """
    konto = eigenes_konto(session, person, konto_id)
    plan = plane(session, bund, konto, auszug)
    if plan.frage is not None and plan.frage.antwort is Antwort.OFFEN:
        raise EingabeUngueltigError(frage_enthalten(plan.frage.tag))
    schluss = auszug.salden.schlusssaldo
    lauf = Umsatzimport(
        id=uuid.uuid4(),
        haushalt_id=konto.haushalt_id,
        bankkonto_id=konto.id,
        format=auszug.dateiformat.value,
        zeilen=len(plan.zeilen),
        von=plan.von,
        bis=plan.bis,
        schlusssaldo=None if schluss is None else schluss.betrag,
        schlusssaldo_am=None if schluss is None else schluss.tag,
    )
    session.add(lauf)
    session.flush()
    if auszug.stand_uebernehmen:
        setze_fixpunkt(session, konto, plan.fixpunkt)
    ids: list[uuid.UUID] = []
    for position, zeile in enumerate(plan.zeilen, start=1):
        umsatz = neuer_umsatz(
            session,
            konto=konto,
            bund=bund,
            angaben=zeile.angaben,
            gleicht_id=ids[zeile.gleicht] if isinstance(zeile.gleicht, int) else zeile.gleicht,
            import_id=lauf.id,
            position=position,
            nach_stand=zeile.nach_stand,
        )
        ids.append(umsatz.id)
    ziehe_anfang_nach(session, konto)
    return lauf.id


def zeige_vorschau(
    session: Session, *, person: Person, bund: Schluesselbund, konto_id: uuid.UUID, auszug: Auszug
) -> Plan:
    """Was ``lies_ein`` mit dieser Datei täte; gespeichert wird nichts.

    Raises:
        UnbekanntError, KeinRechtError, NichtMoeglichError, EingabeUngueltigError: siehe
            ``lies_ein``. Eine fehlende Antwort ist hier kein Fehler, der Plan nennt die Frage.
    """
    return plane(session, bund, eigenes_konto(session, person, konto_id), auszug)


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
    """Importe eines Kontos, das die Person sieht, der jüngste zuerst.

    Raises:
        UnbekanntError: wenn die Person das Konto nicht sieht.
    """
    konto = sichtbares_konto(session, person, konto_id)
    zahlen: dict[uuid.UUID | None, dict[str, int]] = {}
    for import_id, stand, anzahl in session.execute(
        select(UmsatzZeile.import_id, UmsatzZeile.stand, func.count())
        .where(UmsatzZeile.bankkonto_id == konto.id, UmsatzZeile.import_id.is_not(None))
        .group_by(UmsatzZeile.import_id, UmsatzZeile.stand)
    ):
        zahlen.setdefault(import_id, {})[stand] = anzahl
    gemeinsam: dict[uuid.UUID | None, int] = {}
    if any(Umsatzstand.MOEGLICHE_DUBLETTE.value in z for z in zahlen.values()):
        glieder = glieder_von(session, konto.id)
        for umsatz_id, glied in glieder.items():
            if steht_in_frueherem_import(umsatz_id, glieder):
                gemeinsam[glied.import_id] = gemeinsam.get(glied.import_id, 0) + 1
    laeufe = session.scalars(
        select(Umsatzimport)
        .where(Umsatzimport.bankkonto_id == konto.id)
        .order_by(Umsatzimport.angelegt_am.desc(), Umsatzimport.id)
    )
    return [
        _daten(session, konto, lauf, zahlen.get(lauf.id, {}), gemeinsam.get(lauf.id, 0))
        for lauf in laeufe
    ]


def _daten(
    session: Session,
    konto: Bankkonto,
    lauf: Umsatzimport,
    zahlen: dict[str, int],
    aus_frueherem_import: int,
) -> Importdaten:
    tag = lauf.schlusssaldo_am
    # Vor dem Beginn kennt das Programm keinen Stand.
    vergleichbar = tag is not None and tag >= konto.anfang_am
    return Importdaten(
        id=lauf.id,
        angelegt_am=lauf.angelegt_am,
        format=Format(lauf.format),
        zeilen=lauf.zeilen,
        von=lauf.von,
        bis=lauf.bis,
        gebucht=zahlen.get(Umsatzstand.GEBUCHT.value, 0),
        moegliche_dubletten=zahlen.get(Umsatzstand.MOEGLICHE_DUBLETTE.value, 0),
        aus_frueherem_import=aus_frueherem_import,
        storniert=zahlen.get(Umsatzstand.STORNIERT.value, 0),
        schlusssaldo=lauf.schlusssaldo,
        schlusssaldo_am=tag,
        berechnet=(
            saldo(session, konto_id=konto.konto_id, stichtag=tag)
            if tag is not None and vergleichbar
            else None
        ),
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
    glieder = glieder_von(session, lauf.bankkonto_id)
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
    """Alle Umsätze eines Imports stornieren, etwa nach einer Datei des falschen Kontos.

    Liefert die Zahl der stornierten Umsätze.

    Raises:
        UnbekanntError, KeinRechtError: wenn die Person das Konto nicht ändern darf.
        NichtMoeglichError: wenn schon alle storniert sind.
    """
    lauf = _eigener_import(session, person, import_id)
    zeilen = session.scalars(
        select(UmsatzZeile)
        .where(UmsatzZeile.import_id == import_id, UmsatzZeile.stand != Umsatzstand.STORNIERT.value)
        .order_by(UmsatzZeile.position)
        .execution_options(populate_existing=True)
    ).all()
    if not zeilen:
        msg = "Alle Umsätze dieses Imports sind schon storniert. Lade die Seite neu."
        raise NichtMoeglichError(msg)
    for zeile in zeilen:
        storniere_zeile(session, zeile)
    ziehe_anfang_nach(session, session.get_one(Bankkonto, lauf.bankkonto_id))
    return len(zeilen)
