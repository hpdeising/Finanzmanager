# SPDX-License-Identifier: AGPL-3.0-or-later
"""Dokumente einer Akte und Belege von Ereignissen (Fachkonzept 4.5, 11.1).

Entscheidung vom 08.12.2026: Ein Dokument hängt an einer Akte und kann zusätzlich Beleg eines
ihrer Ereignisse sein, auch einer Zahlung. Ablage, Verschlüsselung und Prüfung der Datei macht
der Kern (``app.kern.dokumente``); das Modul hält nur die Zuordnungen fest und an ihnen den
Stand des Schriftstücks (E-60, ``akten.schriftstuecke``).
"""

import uuid
from dataclasses import dataclass, field

from sqlalchemy import delete, func, select
from sqlalchemy.orm import Session

from app.kern.dokumente import (
    Ablage,
    Dokument,
    DokumentUnbekanntError,
    lege_dokument_an,
    lies_dokument,
    loesche_dokument,
)
from app.kern.sicherheit import Schluesselbund
from app.module.verbindlichkeiten.akten.fehler import AkteUnbekanntError, EreignisUnbekanntError
from app.module.verbindlichkeiten.akten.schriftstuecke import lies_schriftstueck
from app.module.verbindlichkeiten.db import Akte, AkteDokument, EreignisBeleg, EreignisZeile
from app.module.verbindlichkeiten.domain import Schriftstueck


@dataclass(frozen=True, slots=True)
class Aktendokument:
    """Ein Dokument der Akte mit den Ereignissen, die es belegt."""

    dokument: Dokument
    ereignisse: tuple[uuid.UUID, ...]
    entwurf: bool = False
    """Ein abgelegtes Schreiben (Kap. 9), kein hochgeladenes Dokument."""
    schriftstueck: Schriftstueck = field(default_factory=Schriftstueck)
    """Stand des Schriftstücks (E-60)."""
    bezeichnung_nicht_lesbar: bool = False
    """Die Bezeichnung lässt sich nicht öffnen (E-62); sie ist dann ``None``."""


def _pruefe_akte(session: Session, haushalt_id: uuid.UUID, akte_id: uuid.UUID) -> None:
    akte = session.get(Akte, akte_id)
    if akte is None or akte.haushalt_id != haushalt_id:
        raise AkteUnbekanntError(str(akte_id))


def _pruefe_ereignis(session: Session, akte_id: uuid.UUID, ereignis_id: uuid.UUID) -> None:
    zeile = session.get(EreignisZeile, ereignis_id)
    if zeile is None or zeile.akte_id != akte_id:
        raise EreignisUnbekanntError(str(ereignis_id))


def _pruefe_dokument(session: Session, akte_id: uuid.UUID, dokument_id: uuid.UUID) -> None:
    if session.get(AkteDokument, (akte_id, dokument_id)) is None:
        raise DokumentUnbekanntError(str(dokument_id))


def _belegte_ereignisse(session: Session, dokument_id: uuid.UUID) -> tuple[uuid.UUID, ...]:
    return tuple(
        session.scalars(
            select(EreignisBeleg.ereignis_id)
            .where(EreignisBeleg.dokument_id == dokument_id)
            .order_by(EreignisBeleg.ereignis_id)
        )
    )


def _fuege_beleg_hinzu(
    session: Session, akte_id: uuid.UUID, ereignis_id: uuid.UUID, dokument_id: uuid.UUID
) -> None:
    if session.get(EreignisBeleg, (ereignis_id, dokument_id)) is None:
        session.add(
            EreignisBeleg(ereignis_id=ereignis_id, akte_id=akte_id, dokument_id=dokument_id)
        )
        session.flush()


def dokumente_der_akte(
    session: Session, *, haushalt_id: uuid.UUID, akte_id: uuid.UUID, bund: Schluesselbund
) -> list[Aktendokument]:
    """Dokumente der Akte mit dem Stand des Schriftstücks, das zuletzt angelegte zuerst.

    Raises:
        AkteUnbekanntError: wenn die Akte nicht zum Haushalt gehört.
    """
    _pruefe_akte(session, haushalt_id, akte_id)
    zeilen = session.execute(
        select(Dokument, AkteDokument)
        .join(AkteDokument, AkteDokument.dokument_id == Dokument.id)
        .where(AkteDokument.akte_id == akte_id)
        .order_by(Dokument.angelegt_am.desc(), Dokument.id)
    ).all()
    return [
        aktendokument(dokument, zuordnung, _belegte_ereignisse(session, dokument.id), bund)
        for dokument, zuordnung in zeilen
    ]


def anzahl_dokumente(session: Session, *, akte_id: uuid.UUID) -> int:
    """Anzahl der Dokumente der Akte, für den Reiter der Aktenseite; Haushalt und Stufe
    ``lesen`` prüft der Aufrufer."""
    return (
        session.scalar(
            select(func.count()).select_from(AkteDokument).where(AkteDokument.akte_id == akte_id)
        )
        or 0
    )


def aktendokument(
    dokument: Dokument,
    zuordnung: AkteDokument,
    ereignisse: tuple[uuid.UUID, ...],
    bund: Schluesselbund,
) -> Aktendokument:
    """Dokument der Akte mit entschlüsseltem Stand des Schriftstücks (E-60)."""
    schriftstueck, nicht_lesbar = lies_schriftstueck(zuordnung, bund)
    return Aktendokument(dokument, ereignisse, zuordnung.entwurf, schriftstueck, nicht_lesbar)


def lege_aktendokument_an(
    session: Session,
    ablage: Ablage,
    *,
    haushalt_id: uuid.UUID,
    akte_id: uuid.UUID,
    dek: bytes,
    dateiname: str,
    daten: bytes,
    ereignis_id: uuid.UUID | None = None,
    entwurf: bool = False,
) -> Aktendokument:
    """Dokument ablegen, der Akte zuordnen und optional als Beleg des Ereignisses; mit Commit.

    ``entwurf`` kennzeichnet ein abgelegtes Schreiben (Kap. 9).

    Der Commit gehört hierher, weil die Datei schon vorher in der Ablage liegt: Scheitert er,
    wird die Datei wieder entfernt, damit keine Datei ohne Eintrag bleibt.

    Raises:
        AkteUnbekanntError: wenn die Akte nicht zum Haushalt gehört.
        EreignisUnbekanntError: wenn das Ereignis nicht zur Akte gehört.
        DokumentUngueltigError: bei leerer, zu großer oder nicht erlaubter Datei.
    """
    _pruefe_akte(session, haushalt_id, akte_id)
    if ereignis_id is not None:
        _pruefe_ereignis(session, akte_id, ereignis_id)
    neu = lege_dokument_an(
        session, ablage, haushalt_id=haushalt_id, dek=dek, dateiname=dateiname, daten=daten
    )
    try:
        session.add(AkteDokument(akte_id=akte_id, dokument_id=neu.id, entwurf=entwurf))
        session.flush()
        if ereignis_id is not None:
            _fuege_beleg_hinzu(session, akte_id, ereignis_id, neu.id)
        session.commit()
    except BaseException:
        session.rollback()
        ablage.loesche(neu.id)
        raise
    return Aktendokument(neu, () if ereignis_id is None else (ereignis_id,), entwurf)


def ordne_der_akte_zu(
    session: Session, *, haushalt_id: uuid.UUID, akte_id: uuid.UUID, dokument_id: uuid.UUID
) -> None:
    """Abgelegtes Dokument der Akte zuordnen, ohne Commit (Übernahme, E-63).

    Das Dokument legt vorher der Kern ab und verschlüsselt es wie beim Hochladen (E-43).

    Raises:
        AkteUnbekanntError: wenn die Akte nicht zum Haushalt gehört.
    """
    _pruefe_akte(session, haushalt_id, akte_id)
    session.add(AkteDokument(akte_id=akte_id, dokument_id=dokument_id, entwurf=False))
    session.flush()


def lies_aktendokument(
    session: Session,
    ablage: Ablage,
    *,
    haushalt_id: uuid.UUID,
    akte_id: uuid.UUID,
    dek: bytes,
    dokument_id: uuid.UUID,
) -> tuple[Dokument, bytes]:
    """Dokument der Akte mit entschlüsseltem Inhalt.

    Raises:
        AkteUnbekanntError: wenn die Akte nicht zum Haushalt gehört.
        DokumentUnbekanntError: wenn das Dokument nicht zur Akte gehört.
        DokumentBeschaedigtError: wenn die Datei fehlt oder nicht zum Dokument passt.
    """
    _pruefe_akte(session, haushalt_id, akte_id)
    _pruefe_dokument(session, akte_id, dokument_id)
    return lies_dokument(session, ablage, haushalt_id=haushalt_id, dek=dek, dokument_id=dokument_id)


def loesche_aktendokument(
    session: Session,
    ablage: Ablage,
    *,
    haushalt_id: uuid.UUID,
    akte_id: uuid.UUID,
    dokument_id: uuid.UUID,
) -> None:
    """Dokument endgültig löschen, mit seiner Zuordnung und seinen Belegen (mit Commit).

    Raises:
        AkteUnbekanntError: wenn die Akte nicht zum Haushalt gehört.
        DokumentUnbekanntError: wenn das Dokument nicht zur Akte gehört.
    """
    _pruefe_akte(session, haushalt_id, akte_id)
    _pruefe_dokument(session, akte_id, dokument_id)
    loesche_dokument(session, ablage, haushalt_id=haushalt_id, dokument_id=dokument_id)


def fuege_beleg_hinzu(
    session: Session,
    *,
    haushalt_id: uuid.UUID,
    akte_id: uuid.UUID,
    ereignis_id: uuid.UUID,
    dokument_id: uuid.UUID,
) -> None:
    """Dokument der Akte als weiteren Beleg des Ereignisses; ist es das schon, bleibt alles.

    Raises:
        AkteUnbekanntError: wenn die Akte nicht zum Haushalt gehört.
        EreignisUnbekanntError: wenn das Ereignis nicht zur Akte gehört.
        DokumentUnbekanntError: wenn das Dokument nicht zur Akte gehört.
    """
    _pruefe_akte(session, haushalt_id, akte_id)
    _pruefe_ereignis(session, akte_id, ereignis_id)
    _pruefe_dokument(session, akte_id, dokument_id)
    _fuege_beleg_hinzu(session, akte_id, ereignis_id, dokument_id)


def entferne_beleg(
    session: Session,
    *,
    haushalt_id: uuid.UUID,
    akte_id: uuid.UUID,
    ereignis_id: uuid.UUID,
    dokument_id: uuid.UUID,
) -> None:
    """Dokument als Beleg vom Ereignis lösen; es bleibt an der Akte. Ohne Beleg: nichts.

    Raises:
        AkteUnbekanntError: wenn die Akte nicht zum Haushalt gehört.
        EreignisUnbekanntError: wenn das Ereignis nicht zur Akte gehört.
        DokumentUnbekanntError: wenn das Dokument nicht zur Akte gehört.
    """
    _pruefe_akte(session, haushalt_id, akte_id)
    _pruefe_ereignis(session, akte_id, ereignis_id)
    _pruefe_dokument(session, akte_id, dokument_id)
    session.execute(
        delete(EreignisBeleg).where(
            EreignisBeleg.ereignis_id == ereignis_id, EreignisBeleg.dokument_id == dokument_id
        )
    )
    session.flush()
