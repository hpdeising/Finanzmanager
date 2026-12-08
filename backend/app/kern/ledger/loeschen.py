# SPDX-License-Identifier: AGPL-3.0-or-later
"""Ungebuchte Konten löschen (Fachkonzept 4.4, E-45).

Ein Modul löscht etwa eine Akte ohne Buchungen und mit ihr deren Konten. Ein Konto, auf das
ein Posting oder eine Sperre verweist, wird nie gelöscht: Diese Funktion prüft es vorab, und
die Fremdschlüssel von ``posting`` und ``konto_sperre`` lehnen es auch am Programm vorbei ab.
Buchungen und Postings bleiben so in jedem Fall unverändert (Kap. 4.1).
"""

import uuid
from collections.abc import Collection

from sqlalchemy import delete, exists, or_, select
from sqlalchemy.orm import Session

from app.kern.ledger.fehler import KontoGebuchtError
from app.kern.ledger.modelle import Konto, KontoSperre, Posting


def hat_postings(session: Session, konto_ids: Collection[uuid.UUID]) -> bool:
    """Ob auf eines der Konten ein Posting oder eine Sperre verweist."""
    if not konto_ids:
        return False
    ids = list(konto_ids)
    return bool(
        session.scalar(
            select(
                or_(
                    exists().where(Posting.konto_id.in_(ids)),
                    exists().where(KontoSperre.konto_id.in_(ids)),
                )
            )
        )
    )


def loesche_konten(session: Session, konto_ids: Collection[uuid.UUID]) -> None:
    """Ungebuchte Konten endgültig löschen (ohne Commit); alle oder keines.

    Verweise der Module auf die Konten entfernt der Aufrufer vorher.

    Raises:
        KontoGebuchtError: wenn auf eines der Konten ein Posting oder eine Sperre verweist.
    """
    if not konto_ids:
        return
    if hat_postings(session, konto_ids):
        msg = "Ein Konto mit Buchungen wird nie gelöscht."
        raise KontoGebuchtError(msg)
    session.execute(delete(Konto).where(Konto.id.in_(list(konto_ids))))
