# SPDX-License-Identifier: AGPL-3.0-or-later
"""Offener und festgeschriebener Zeitraum einer Akte (Fachkonzept Kap. 4.1, 4.5, E-26, E-27).

Der offene Zeitraum einer Akte beginnt am Tag nach dem Stichtag ihrer letzten Festschreibung;
ohne Festschreibung ist alles offen. Danach richten sich das Buchungsdatum nachträglicher
Buchungen und die Sperre später angelegter Konten der Akte (Kap. 5.2 Schritt 7).
"""

import uuid
from datetime import date

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.kern.ledger import sperre_konten
from app.kern.zeit import heute
from app.module.verbindlichkeiten.db import Festschreibung


def letzter_stichtag(session: Session, akte_id: uuid.UUID) -> date | None:
    """Stichtag der letzten Festschreibung der Akte; ``None`` ohne Festschreibung."""
    return session.scalar(
        select(func.max(Festschreibung.stichtag)).where(Festschreibung.akte_id == akte_id)
    )


def buchungsdatum(session: Session, akte_id: uuid.UUID, wertstellung: date) -> date | None:
    """Buchungsdatum einer neuen Buchung oder eines Stornos der Akte (E-26).

    Liegt die Wertstellung im festgeschriebenen Zeitraum, ist es der Tag der Erfassung in der
    Zeitzone der Installation; sonst ``None``, dann gilt die Wertstellung. Nicht für die
    Buchungen einer Festschreibung selbst (Kap. 5.2 Schritt 7).
    """
    letzter = letzter_stichtag(session, akte_id)
    if letzter is None or wertstellung > letzter:
        return None
    return heute()


def sperre_neues_konto(session: Session, akte_id: uuid.UUID, konto_id: uuid.UUID) -> None:
    """Später angelegtes Konto der Akte bis zu ihrem letzten Stichtag sperren (Kap. 5.2
    Schritt 7, E-27); ohne Festschreibung geschieht nichts."""
    letzter = letzter_stichtag(session, akte_id)
    if letzter is not None:
        sperre_konten(session, konto_ids=[konto_id], bis=letzter)
