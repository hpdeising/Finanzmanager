# SPDX-License-Identifier: AGPL-3.0-or-later
"""Akte endgültig löschen (Fachkonzept 4.5, E-45; P-10, Entscheidung vom 08.12.2026).

Eine Akte ohne Buchungen ist endgültig löschbar. Mit ihr verschwinden ihre Ereignisse, ihre
Aktenzeichen, ihre Wiedervorlagen, ihre Dokumente samt Dateien in der Ablage, ihre Konten und
ihr Gläubiger, wenn keine andere Akte ihn nutzt und keine Einträge, Dokumente oder
Wiedervorlagen an ihm stehen (E-57). Vertreter
bleiben; sie gehören zum Haushalt, nicht zur Akte. In älteren Sicherungen bleibt alles bis zu
deren Ablauf (E-44).

Eine Akte mit Buchungen ist nicht löschbar, nur schließbar (Ereignis ``akte_geschlossen``,
Kap. 6). Auch eine stornierte Zahlung ist eine Buchung: Ursprung und Storno bleiben im Ledger
(Kap. 4.1). Die Datenbank erzwingt das selbst (Migration 0012); einen Weg am Trigger vorbei
gibt es nicht.
"""

import uuid
from dataclasses import dataclass

from sqlalchemy import delete, exists, func, select
from sqlalchemy.exc import DBAPIError
from sqlalchemy.orm import Session

from app.kern.dokumente import Ablage, Dokument
from app.kern.ledger import hat_postings, loesche_konten
from app.module.verbindlichkeiten.akten.fehler import (
    AblageFehltError,
    AkteHatBuchungenError,
    AkteUnbekanntError,
)
from app.module.verbindlichkeiten.db import (
    Akte,
    AkteAktenzeichen,
    AkteDokument,
    AkteKonto,
    AkteTeilungstag,
    BestandteilZeile,
    EreignisZeile,
    Glaeubiger,
    GlaeubigerDokument,
    TitelZeile,
    WiedervorlageZeile,
)

NUR_SCHLIESSEN = "Die Akte hat Buchungen. Sie lässt sich nicht löschen, nur schließen."


@dataclass(frozen=True, slots=True)
class Loeschung:
    """Ob die Akte löschbar ist und was mit ihr verschwände."""

    moeglich: bool
    ereignisse: int
    dokumente: int
    wiedervorlagen: int
    glaeubiger: bool
    """Der Gläubiger verschwindet mit, weil keine andere Akte ihn nutzt."""


def _akte(session: Session, haushalt_id: uuid.UUID, akte_id: uuid.UUID, *, sperren: bool) -> Akte:
    abfrage = select(Akte).where(Akte.id == akte_id, Akte.haushalt_id == haushalt_id)
    akte = session.scalar(abfrage.with_for_update() if sperren else abfrage)
    if akte is None:
        raise AkteUnbekanntError(str(akte_id))
    return akte


def _konten(session: Session, akte_id: uuid.UUID) -> list[uuid.UUID]:
    return list(session.scalars(select(AkteKonto.konto_id).where(AkteKonto.akte_id == akte_id)))


def _gebucht(session: Session, akte_id: uuid.UUID, konten: list[uuid.UUID]) -> bool:
    """Postings oder Sperre auf einem Konto der Akte; ein Bestandteil bucht stets (Kap. 5.1)."""
    bestandteil = session.scalar(select(exists().where(BestandteilZeile.akte_id == akte_id)))
    return bool(bestandteil) or hat_postings(session, konten)


def _dokumente(session: Session, akte_id: uuid.UUID) -> list[uuid.UUID]:
    return list(
        session.scalars(select(AkteDokument.dokument_id).where(AkteDokument.akte_id == akte_id))
    )


def _glaeubiger_allein(session: Session, akte: Akte) -> bool:
    """Keine andere Akte nutzt den Gläubiger, und an ihm stehen keine Einträge, Dokumente oder
    Wiedervorlagen (E-57), auch keine, die die löschende Person nicht sieht."""
    g = akte.glaeubiger_id
    return not session.scalar(
        select(
            exists().where(Akte.glaeubiger_id == g, Akte.id != akte.id)
            | exists().where(EreignisZeile.glaeubiger_id == g)
            | exists().where(GlaeubigerDokument.glaeubiger_id == g)
            | exists().where(WiedervorlageZeile.glaeubiger_id == g)
        )
    )


def loeschung(session: Session, *, haushalt_id: uuid.UUID, akte_id: uuid.UUID) -> Loeschung:
    """Was das Löschen der Akte bedeutete; die Oberfläche nennt es vor der Rückfrage.

    Raises:
        AkteUnbekanntError: wenn die Akte nicht zum Haushalt gehört.
    """
    akte = _akte(session, haushalt_id, akte_id, sperren=False)
    ereignisse = session.scalar(
        select(func.count()).select_from(EreignisZeile).where(EreignisZeile.akte_id == akte_id)
    )
    wiedervorlagen = session.scalar(
        select(func.count())
        .select_from(WiedervorlageZeile)
        .where(WiedervorlageZeile.akte_id == akte_id)
    )
    return Loeschung(
        moeglich=not _gebucht(session, akte_id, _konten(session, akte_id)),
        ereignisse=ereignisse or 0,
        dokumente=len(_dokumente(session, akte_id)),
        wiedervorlagen=wiedervorlagen or 0,
        glaeubiger=_glaeubiger_allein(session, akte),
    )


def loesche_akte(
    session: Session, ablage: Ablage | None, *, haushalt_id: uuid.UUID, akte_id: uuid.UUID
) -> None:
    """Akte ohne Buchungen endgültig löschen: erst die Einträge (mit Commit), dann die Dateien.

    Wie beim einzelnen Dokument (Kap. 11.1) bleibt bei einem Fehler danach höchstens eine Datei
    ohne Eintrag, nie ein Eintrag ohne Datei.

    Raises:
        AkteUnbekanntError: wenn die Akte nicht zum Haushalt gehört.
        AkteHatBuchungenError: wenn auf ein Konto der Akte gebucht ist, auch gleichzeitig.
        AblageFehltError: wenn die Akte Dokumente hat, aber keine Ablage eingerichtet ist.
    """
    akte = _akte(session, haushalt_id, akte_id, sperren=True)
    konten = _konten(session, akte_id)
    if _gebucht(session, akte_id, konten):
        raise AkteHatBuchungenError(NUR_SCHLIESSEN)
    dokumente = _dokumente(session, akte_id)
    if dokumente and ablage is None:
        msg = "Für Dokumente ist kein Speicherort eingerichtet."
        raise AblageFehltError(msg)
    glaeubiger_id = akte.glaeubiger_id if _glaeubiger_allein(session, akte) else None
    try:
        # Belege und Zuordnungen der Dokumente entfernt die Datenbank mit (ON DELETE CASCADE).
        session.execute(delete(EreignisZeile).where(EreignisZeile.akte_id == akte_id))
        session.execute(delete(TitelZeile).where(TitelZeile.akte_id == akte_id))
        session.execute(
            delete(Dokument).where(Dokument.id.in_(dokumente), Dokument.haushalt_id == haushalt_id)
        )
        session.execute(delete(AkteTeilungstag).where(AkteTeilungstag.akte_id == akte_id))
        session.execute(delete(AkteAktenzeichen).where(AkteAktenzeichen.akte_id == akte_id))
        session.execute(delete(WiedervorlageZeile).where(WiedervorlageZeile.akte_id == akte_id))
        session.execute(delete(AkteKonto).where(AkteKonto.akte_id == akte_id))
        loesche_konten(session, konten)
        session.execute(delete(Akte).where(Akte.id == akte_id))
        if glaeubiger_id is not None:
            session.execute(delete(Glaeubiger).where(Glaeubiger.id == glaeubiger_id))
        session.commit()
    except DBAPIError as fehler:
        # Eine gleichzeitige Buchung: Trigger oder Fremdschlüssel lehnen ab (Migration 0012).
        session.rollback()
        raise AkteHatBuchungenError(NUR_SCHLIESSEN) from fehler
    if ablage is not None:
        for dokument_id in dokumente:
            ablage.loesche(dokument_id)
