# SPDX-License-Identifier: AGPL-3.0-or-later
"""Ungebuchte Konten löschen (Fachkonzept 4.4, E-45).

Ein Konto, auf das kein Posting und keine Sperre verweist, lässt sich endgültig löschen; so
verschwinden die Konten einer Akte, die ohne Buchungen gelöscht wird. Ein gebuchtes Konto
bleibt, und mit ihm jede Buchung.
"""

import uuid
from datetime import date
from decimal import Decimal

import pytest
from sqlalchemy.orm import Session

from app.kern.ledger import (
    Konto,
    KontoGebuchtError,
    PostingEingabe,
    buche,
    hat_postings,
    loesche_konten,
    sperre_konten,
)
from tests.kern.ledger.conftest import Konten

TAG = date(2026, 1, 15)


def buche_hauptforderung(session: Session, konten: Konten) -> None:
    buche(
        session,
        haushalt_id=konten.haushalt_id,
        art="test.entstehung",
        wertstellung=TAG,
        postings=[
            PostingEingabe(konten.hauptforderung, Decimal("-10.00")),
            PostingEingabe(konten.eroeffnung, Decimal("10.00")),
        ],
    )
    session.flush()


def vorhanden(session: Session, *konto_ids: uuid.UUID) -> list[bool]:
    session.expire_all()
    return [session.get(Konto, konto_id) is not None for konto_id in konto_ids]


def test_ungebuchte_konten_verschwinden(session: Session, konten: Konten) -> None:
    assert not hat_postings(session, [konten.hauptforderung, konten.zinsaufwand])
    loesche_konten(session, [konten.hauptforderung, konten.zinsaufwand])
    assert vorhanden(session, konten.hauptforderung, konten.zinsaufwand, konten.eroeffnung) == [
        False,
        False,
        True,
    ]


def test_gebuchtes_konto_bleibt(session: Session, konten: Konten) -> None:
    buche_hauptforderung(session, konten)
    assert hat_postings(session, [konten.zinsaufwand, konten.hauptforderung])
    with pytest.raises(KontoGebuchtError):
        loesche_konten(session, [konten.zinsaufwand, konten.hauptforderung])
    # Alles oder nichts: auch das ungebuchte Konto bleibt.
    assert vorhanden(session, konten.zinsaufwand, konten.hauptforderung) == [True, True]


def test_gesperrtes_konto_bleibt(session: Session, konten: Konten) -> None:
    sperre_konten(session, konto_ids=[konten.zinsaufwand], bis=TAG)
    session.flush()
    with pytest.raises(KontoGebuchtError):
        loesche_konten(session, [konten.zinsaufwand])
    assert vorhanden(session, konten.zinsaufwand) == [True]


def test_ohne_konten_nichts_zu_tun(session: Session) -> None:
    assert not hat_postings(session, [])
    loesche_konten(session, [])
