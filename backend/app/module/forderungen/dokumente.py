# SPDX-License-Identifier: AGPL-3.0-or-later
"""Dokumente einer Forderung (Fachkonzept Kap. 4.5, 11.1; E-43, E-60, E-70).

Die Ablage verschlüsselt den Inhalt wie bei Akten. Ein Dokument gehört zu genau einer Forderung;
das und den Haushalt prüft die Datenbank (Migration 0047).
"""

import uuid
from dataclasses import dataclass
from datetime import date, datetime

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.kern.dokumente import (
    Ablage,
    Dateiart,
    Dokument,
    lege_dokument_an,
    lies_dokument,
    loesche_dokument,
)
from app.kern.sicherheit import Person, Schluesselbund
from app.kern.texte import NICHT_LESBAR, lies_texte, setze_texte
from app.module.forderungen.angaben import Schriftstueckangaben
from app.module.forderungen.db import DOKUMENT, ForderungDokument
from app.module.forderungen.fehler import UnbekanntError
from app.module.forderungen.forderungen import eigene_forderung, offene_forderung


@dataclass(frozen=True, slots=True)
class Dokumentdaten:
    id: uuid.UUID
    art: Dateiart
    dateiname: str
    groesse: int
    angelegt_am: datetime
    entwurf: bool
    bezeichnung: str | None
    nicht_lesbar: bool
    datum_schreiben: date | None
    versendet_am: date | None


def _daten(bund: Schluesselbund, dokument: Dokument, zeile: ForderungDokument) -> Dokumentdaten:
    text = lies_texte(bund, DOKUMENT, zeile)["bezeichnung"]
    return Dokumentdaten(
        id=dokument.id,
        art=Dateiart(dokument.art),
        dateiname=dokument.dateiname,
        groesse=dokument.groesse,
        angelegt_am=dokument.angelegt_am,
        entwurf=zeile.entwurf,
        bezeichnung=text if isinstance(text, str) else None,
        nicht_lesbar=text is NICHT_LESBAR,
        datum_schreiben=zeile.datum_schreiben,
        versendet_am=zeile.versendet_am,
    )


def dokumente_der(
    session: Session, bund: Schluesselbund, forderung_id: uuid.UUID
) -> list[Dokumentdaten]:
    """Dokumente der Forderung, das neueste zuerst; das Recht prüft der Aufrufer."""
    zeilen = session.execute(
        select(Dokument, ForderungDokument)
        .join(ForderungDokument, ForderungDokument.dokument_id == Dokument.id)
        .where(ForderungDokument.forderung_id == forderung_id)
        .order_by(Dokument.angelegt_am.desc(), Dokument.id)
    )
    return [_daten(bund, dokument, zeile) for dokument, zeile in zeilen]


def _zuordnung(
    session: Session, forderung_id: uuid.UUID, dokument_id: uuid.UUID
) -> ForderungDokument:
    zeile = session.scalars(
        select(ForderungDokument).where(
            ForderungDokument.forderung_id == forderung_id,
            ForderungDokument.dokument_id == dokument_id,
        )
    ).one_or_none()
    if zeile is None:
        raise UnbekanntError(str(dokument_id))
    return zeile


def lege_ab(
    session: Session,
    ablage: Ablage,
    *,
    person: Person,
    dek: bytes,
    forderung_id: uuid.UUID,
    dateiname: str,
    daten: bytes,
    entwurf: bool = False,
) -> uuid.UUID:
    """Dokument ablegen und der Forderung zuordnen, mit Commit.

    Der Commit gehört hierher, weil die Datei schon in der Ablage liegt: Scheitert er, wird sie
    wieder entfernt.
    """
    offene_forderung(session, person, forderung_id)
    neu = lege_dokument_an(
        session, ablage, haushalt_id=person.haushalt_id, dek=dek, dateiname=dateiname, daten=daten
    )
    try:
        session.add(
            ForderungDokument(forderung_id=forderung_id, dokument_id=neu.id, entwurf=entwurf)
        )
        session.commit()
    except BaseException:
        session.rollback()
        ablage.loesche(neu.id)
        raise
    return neu.id


def aendere_schriftstueck(
    session: Session,
    *,
    person: Person,
    bund: Schluesselbund,
    forderung_id: uuid.UUID,
    dokument_id: uuid.UUID,
    angaben: Schriftstueckangaben,
) -> None:
    """Bezeichnung, Datum des Schreibens und Tag des Versands ersetzen (E-60)."""
    eigene_forderung(session, person, forderung_id)
    zeile = _zuordnung(session, forderung_id, dokument_id)
    setze_texte(bund, DOKUMENT, zeile, {"bezeichnung": angaben.bezeichnung})
    zeile.datum_schreiben = angaben.datum_schreiben
    zeile.versendet_am = angaben.versendet_am
    session.flush()


def lies(
    session: Session,
    ablage: Ablage,
    *,
    person: Person,
    dek: bytes,
    forderung_id: uuid.UUID,
    dokument_id: uuid.UUID,
) -> tuple[Dokument, bytes]:
    """Dokument mit entschlüsseltem Inhalt."""
    eigene_forderung(session, person, forderung_id)
    _zuordnung(session, forderung_id, dokument_id)
    return lies_dokument(
        session, ablage, haushalt_id=person.haushalt_id, dek=dek, dokument_id=dokument_id
    )


def loesche(
    session: Session,
    ablage: Ablage,
    *,
    person: Person,
    forderung_id: uuid.UUID,
    dokument_id: uuid.UUID,
) -> None:
    """Dokument endgültig löschen, mit Commit."""
    eigene_forderung(session, person, forderung_id)
    _zuordnung(session, forderung_id, dokument_id)
    loesche_dokument(session, ablage, haushalt_id=person.haushalt_id, dokument_id=dokument_id)
