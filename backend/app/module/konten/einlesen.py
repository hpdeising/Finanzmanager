# SPDX-License-Identifier: AGPL-3.0-or-later
"""Kontoauszug in ein eigenes Konto einlesen (Fachkonzept Kap. 8, E-68).

Anders als der Import für Verbindlichkeiten speichert dieser jede Zeile, auch Gutschriften und
Rückbuchungen. Mögliche Dubletten werden markiert, nie verworfen, und zählen erst nach der
Bestätigung. Die Datei liest der Server nur im Speicher.
"""

import uuid
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import date, datetime
from decimal import Decimal
from typing import Final

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.kern.import_ import Format, Richtung, Schlusssaldo, Umsatz
from app.kern.ledger import saldo
from app.kern.sicherheit import Person, Schluesselbund
from app.kern.zeit import datum_text
from app.module.konten.db import Bankkonto, Umsatzimport, Umsatzstand, UmsatzZeile
from app.module.konten.fehler import EingabeUngueltigError, NichtMoeglichError, UnbekanntError
from app.module.konten.kategorien import sperre_eigene_konten
from app.module.konten.konten import eigenes_konto, sichtbares_konto
from app.module.konten.umsaetze import (
    Umsatzangaben,
    dublettenschluessel,
    neuer_umsatz,
    pruefe_offen,
    storniere_zeile,
    vorhandene_schluessel,
)

HOECHSTENS_ZEILEN: Final = 5_000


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
    umsaetze: Sequence[Umsatz],
    dateiformat: Format,
    schlusssaldo: Schlusssaldo | None,
) -> uuid.UUID:
    """Alle Zeilen einer Datei speichern und buchen, ganz oder gar nicht. Liefert die ID.

    Raises:
        UnbekanntError, KeinRechtError: wenn die Person das Konto nicht ändern darf.
        NichtMoeglichError: wenn das Konto geschlossen ist.
        EingabeUngueltigError: ohne Umsätze, bei zu vielen oder bei Umsätzen vor dem Tag des
            Anfangsbestands.
    """
    konto = eigenes_konto(session, person, konto_id)
    pruefe_offen(konto)
    if not umsaetze:
        msg = "Die Datei enthält keine Umsätze."
        raise EingabeUngueltigError(msg)
    if len(umsaetze) > HOECHSTENS_ZEILEN:
        msg = (
            f"Die Datei enthält mehr als {HOECHSTENS_ZEILEN:_} Umsätze. Teile den Zeitraum auf"
            " mehrere Dateien auf."
        ).replace("_", ".")
        raise EingabeUngueltigError(msg)
    tage = [u.buchungstag for u in umsaetze]
    if min(tage) < konto.anfang_am:
        msg = (
            f"Die Datei enthält Umsätze ab dem {datum_text(min(tage))}, der Anfangsbestand des"
            f" Kontos ist vom {datum_text(konto.anfang_am)}. Ändere den Anfangsbestand auf den"
            " Stand vor dem ersten Umsatz, oder exportiere einen kürzeren Zeitraum."
        )
        raise EingabeUngueltigError(msg)
    lauf = Umsatzimport(
        id=uuid.uuid4(),
        haushalt_id=konto.haushalt_id,
        bankkonto_id=konto.id,
        format=dateiformat.value,
        zeilen=len(umsaetze),
        von=min(tage),
        bis=max(tage),
        schlusssaldo=None if schlusssaldo is None else schlusssaldo.betrag,
        schlusssaldo_am=None if schlusssaldo is None else schlusssaldo.tag,
    )
    session.add(lauf)
    session.flush()
    bekannt = vorhandene_schluessel(session, bund, konto.id, tage)
    for position, umsatz in enumerate(umsaetze, start=1):
        angaben = _angaben(umsatz, position)
        schluessel = dublettenschluessel(
            angaben.buchungstag, angaben.betrag, angaben.gegen_iban, angaben.verwendungszweck
        )
        neuer_umsatz(
            session,
            konto=konto,
            bund=bund,
            angaben=angaben,
            dublette=schluessel in bekannt,
            import_id=lauf.id,
            position=position,
        )
        bekannt.add(schluessel)
    session.flush()
    return lauf.id


def _angaben(umsatz: Umsatz, position: int) -> Umsatzangaben:
    try:
        return Umsatzangaben(
            buchungstag=umsatz.buchungstag,
            valuta=umsatz.valuta,
            betrag=-umsatz.betrag if umsatz.richtung is Richtung.BELASTUNG else umsatz.betrag,
            gegenueber=umsatz.gegen_name,
            gegen_iban=umsatz.gegen_iban,
            verwendungszweck=umsatz.verwendungszweck,
        )
    except EingabeUngueltigError as fehler:
        msg = f"Umsatz Nr. {position}: {fehler}"
        raise EingabeUngueltigError(msg) from fehler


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
    laeufe = session.scalars(
        select(Umsatzimport)
        .where(Umsatzimport.bankkonto_id == konto.id)
        .order_by(Umsatzimport.angelegt_am.desc(), Umsatzimport.id)
    )
    return [_daten(session, konto, lauf, zahlen.get(lauf.id, {})) for lauf in laeufe]


def _daten(
    session: Session, konto: Bankkonto, lauf: Umsatzimport, zahlen: dict[str, int]
) -> Importdaten:
    tag = lauf.schlusssaldo_am
    # Vor dem Anfangsbestand kennt das Programm keinen Stand.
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
        storniert=zahlen.get(Umsatzstand.STORNIERT.value, 0),
        schlusssaldo=lauf.schlusssaldo,
        schlusssaldo_am=tag,
        berechnet=(
            saldo(session, konto_id=konto.konto_id, stichtag=tag)
            if tag is not None and vergleichbar
            else None
        ),
    )


def nimm_zurueck(session: Session, *, person: Person, import_id: uuid.UUID) -> int:
    """Alle Umsätze eines Imports stornieren, etwa nach einer Datei des falschen Kontos.

    Liefert die Zahl der stornierten Umsätze.

    Raises:
        UnbekanntError, KeinRechtError: wenn die Person das Konto nicht ändern darf.
        NichtMoeglichError: wenn schon alle storniert sind.
    """
    lauf = session.get(Umsatzimport, import_id)
    if lauf is None or lauf.haushalt_id != person.haushalt_id:
        raise UnbekanntError(str(import_id))
    sperre_eigene_konten(session, person)
    eigenes_konto(session, person, lauf.bankkonto_id)
    zeilen = session.scalars(
        select(UmsatzZeile)
        .where(UmsatzZeile.import_id == import_id, UmsatzZeile.stand != Umsatzstand.STORNIERT.value)
        .order_by(UmsatzZeile.position)
        .execution_options(populate_existing=True)
    ).all()
    if not zeilen:
        msg = "Alle Umsätze dieses Imports sind schon storniert."
        raise NichtMoeglichError(msg)
    for zeile in zeilen:
        storniere_zeile(session, zeile)
    return len(zeilen)
