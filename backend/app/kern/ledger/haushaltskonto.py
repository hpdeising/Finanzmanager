# SPDX-License-Identifier: AGPL-3.0-or-later
"""Konten, die es je Haushalt und Währung einmal gibt (Fachkonzept 4.2, E-77).

Mehrere Module brauchen dasselbe Konto, etwa „Externe Mittel“. Damit gleichzeitige erste
Einträge es nicht doppelt anlegen, entsteht es immer hier, unter einer Sperre je Haushalt.
"""

import uuid
from typing import Final

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.kern.geld import EURO
from app.kern.ledger.buchen import lege_konto_an
from app.kern.ledger.modelle import EXTERNE_MITTEL, Konto, Kontoart

# Namensraum der Advisory-Sperre: 0x56424B4F.
_NAMENSRAUM: Final = 1447185231


def finde_haushaltskonto(
    session: Session, haushalt_id: uuid.UUID, rolle: str, waehrung: str = EURO
) -> Konto | None:
    """Konto des Haushalts mit dieser Rolle und Währung; ``None``, wenn es fehlt."""
    return session.scalars(
        select(Konto)
        .where(Konto.haushalt_id == haushalt_id, Konto.rolle == rolle, Konto.waehrung == waehrung)
        .order_by(Konto.id)
    ).first()


def haushaltskonto(
    session: Session,
    *,
    haushalt_id: uuid.UUID,
    rolle: str,
    kontoart: Kontoart,
    bezeichnung: str,
    waehrung: str = EURO,
) -> Konto:
    """Konto des Haushalts mit dieser Rolle und Währung; legt es an, wenn es fehlt (ohne Commit).

    Die Sperre gilt bis zum Ende der Transaktion.

    Raises:
        HaushaltUnbekanntError: wenn es den Haushalt nicht gibt.
    """
    session.execute(
        select(func.pg_advisory_xact_lock(_NAMENSRAUM, func.hashtext(str(haushalt_id))))
    )
    konto = finde_haushaltskonto(session, haushalt_id, rolle, waehrung)
    if konto is not None:
        return konto
    return lege_konto_an(
        session,
        haushalt_id=haushalt_id,
        kontoart=kontoart,
        rolle=rolle,
        bezeichnung=bezeichnung,
        waehrung=waehrung,
    )


def externe_mittel(session: Session, haushalt_id: uuid.UUID, waehrung: str = EURO) -> Konto:
    """„Externe Mittel“ in dieser Währung, das Gegenkonto für Geld außerhalb eines Moduls."""
    return haushaltskonto(
        session,
        haushalt_id=haushalt_id,
        rolle=EXTERNE_MITTEL,
        kontoart="eigenkapital",
        bezeichnung="Externe Mittel",
        waehrung=waehrung,
    )
