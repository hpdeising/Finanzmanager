# SPDX-License-Identifier: AGPL-3.0-or-later
"""Saldo zum Stichtag (Fachkonzept 4.1).

Kein Saldo wird als Wahrheit gespeichert. Der Saldo ist die Summe der Postings eines Kontos
mit Buchungsdatum bis einschließlich Stichtag, exakt und ungerundet. Das Buchungsdatum
ordnet eine Buchung einem Zeitraum zu (E-26); so bleiben die Salden eines gesperrten
Zeitraums unverändert (E-27). Im offenen Zeitraum ist das Buchungsdatum die Wertstellung,
ein Storno übernimmt das der Ursprungsbuchung und wirkt auf denselben Stichtag zurück
(E-18). Zinsen und Anrechnung rechnen nach der Wertstellung; das ist Sache der Module.
"""

import uuid
from collections.abc import Collection
from datetime import date
from decimal import Decimal

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.kern.ledger.fehler import KontoUnbekanntError
from app.kern.ledger.modelle import Buchung, Konto, Posting


def saldo(session: Session, *, konto_id: uuid.UUID, stichtag: date) -> Decimal:
    """Summe der Postings von ``konto_id`` mit Buchungsdatum bis einschließlich ``stichtag``.

    Soll positiv, Haben negativ; ohne Postings ``Decimal(0)``.
    """
    if type(stichtag) is not date:
        msg = "Stichtag muss ein datetime.date sein."
        raise TypeError(msg)
    if session.get(Konto, konto_id) is None:
        raise KontoUnbekanntError(str(konto_id))
    summe = session.scalar(
        select(func.sum(Posting.betrag))
        .join(Buchung, Posting.buchung_id == Buchung.id)
        .where(Posting.konto_id == konto_id, Buchung.buchungsdatum <= stichtag)
    )
    return summe if summe is not None else Decimal(0)


def salden(
    session: Session, *, konto_ids: Collection[uuid.UUID], stichtag: date
) -> dict[uuid.UUID, Decimal]:
    """Wie ``saldo`` für mehrere Konten mit einer Abfrage; ohne Postings ``Decimal(0)``."""
    summen = session.execute(
        select(Posting.konto_id, func.sum(Posting.betrag))
        .join(Buchung, Posting.buchung_id == Buchung.id)
        .where(Posting.konto_id.in_(konto_ids), Buchung.buchungsdatum <= stichtag)
        .group_by(Posting.konto_id)
    )
    ergebnis = dict.fromkeys(konto_ids, Decimal(0))
    for konto_id, summe in summen:
        ergebnis[konto_id] = summe
    return ergebnis
