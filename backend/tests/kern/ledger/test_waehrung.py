# SPDX-License-Identifier: AGPL-3.0-or-later
"""Buchungen in fremder Währung (Fachkonzept 4.1, 4.4, 5.9; E-77). Alle Daten sind erfunden."""

import uuid
from datetime import date
from decimal import Decimal

import pytest
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.kern.haushalt import lege_haushalt_an
from app.kern.ledger import (
    EXTERNE_MITTEL,
    BuchungUngueltigError,
    KontoUngueltigError,
    PostingEingabe,
    buche,
    externe_mittel,
    finde_haushaltskonto,
    haushaltskonto,
    lege_konto_an,
    saldo,
    storniere,
)
from tests.datenbank import (
    constraint_name,
    pruefe_aufgeschobene,
    roh_buchung,
    roh_haushalt,
    roh_konto,
    roh_postings,
    sqlstate,
)

TAG = date(2026, 3, 2)


def _konto(session: Session, haushalt_id: uuid.UUID, waehrung: str) -> uuid.UUID:
    return lege_konto_an(
        session,
        haushalt_id=haushalt_id,
        kontoart="aktiv",
        rolle="test.konto",
        bezeichnung="Testkonto",
        waehrung=waehrung,
    ).id


@pytest.mark.parametrize(
    ("waehrung", "betrag"),
    [("USD", "10.25"), ("GBP", "0.01"), ("JPY", "1500"), ("KWD", "1.005")],
)
def test_buchung_in_fremder_waehrung(session: Session, waehrung: str, betrag: str) -> None:
    haushalt = lege_haushalt_an(session, betriebsart="einzel")
    konto = _konto(session, haushalt.id, waehrung)
    gegen = externe_mittel(session, haushalt.id, waehrung)
    buchung = buche(
        session,
        haushalt_id=haushalt.id,
        art="test.buchung",
        wertstellung=TAG,
        postings=[
            PostingEingabe(konto, Decimal(betrag)),
            PostingEingabe(gegen.id, -Decimal(betrag)),
        ],
    )
    pruefe_aufgeschobene(session)
    assert saldo(session, konto_id=konto, stichtag=TAG) == Decimal(betrag)
    storniere(session, buchung_id=buchung.id)
    pruefe_aufgeschobene(session)
    assert saldo(session, konto_id=konto, stichtag=TAG) == 0


@pytest.mark.parametrize("waehrung", ["usd", "XXX", "ABC", ""])
def test_unbekannte_waehrung(session: Session, waehrung: str) -> None:
    haushalt = lege_haushalt_an(session, betriebsart="einzel")
    with pytest.raises(KontoUngueltigError, match="Unbekannte Währung"):
        _konto(session, haushalt.id, waehrung)


def test_haushaltskonto_je_waehrung(session: Session) -> None:
    haushalt = lege_haushalt_an(session, betriebsart="einzel")
    euro, dollar = externe_mittel(session, haushalt.id), externe_mittel(session, haushalt.id, "USD")
    assert (euro.waehrung, dollar.waehrung) == ("EUR", "USD")
    assert externe_mittel(session, haushalt.id).id == euro.id
    assert externe_mittel(session, haushalt.id, "USD").id == dollar.id
    assert finde_haushaltskonto(session, haushalt.id, EXTERNE_MITTEL) is euro
    assert finde_haushaltskonto(session, haushalt.id, EXTERNE_MITTEL, "USD") is dollar
    assert finde_haushaltskonto(session, haushalt.id, EXTERNE_MITTEL, "GBP") is None
    konto = haushaltskonto(
        session,
        haushalt_id=haushalt.id,
        rolle="test.gegen",
        kontoart="ertrag",
        bezeichnung="Gegenkonto",
        waehrung="JPY",
    )
    assert konto.waehrung == "JPY"


def test_gemischte_waehrungen_lehnt_der_kern_ab(session: Session) -> None:
    haushalt = lege_haushalt_an(session, betriebsart="einzel")
    with pytest.raises(BuchungUngueltigError, match="dieselbe Währung"):
        buche(
            session,
            haushalt_id=haushalt.id,
            art="test.buchung",
            wertstellung=TAG,
            postings=[
                PostingEingabe(_konto(session, haushalt.id, "EUR"), Decimal(10)),
                PostingEingabe(_konto(session, haushalt.id, "USD"), Decimal(-10)),
            ],
        )


def test_gemischte_waehrungen_lehnt_die_datenbank_ab(session: Session) -> None:
    haushalt_id = roh_haushalt(session)
    euro = roh_konto(session, haushalt_id)
    dollar = [roh_konto(session, haushalt_id, waehrung="USD") for _ in range(2)]
    roh_postings(
        session,
        roh_buchung(session, haushalt_id),
        [(euro, "10.00"), (dollar[0], "-4.00"), (dollar[1], "-6.00")],
    )
    with pytest.raises(IntegrityError) as fehler:
        pruefe_aufgeschobene(session)
    assert sqlstate(fehler.value) == "23514"
    assert constraint_name(fehler.value) == "buchung_eine_waehrung"


def test_gemischte_waehrungen_auch_nach_vorgezogener_pruefung(session: Session) -> None:
    """Ein späteres Postingpaar in anderer Währung fällt auf, auch wenn schon geprüft wurde."""
    haushalt_id = roh_haushalt(session)
    euro = [roh_konto(session, haushalt_id) for _ in range(2)]
    dollar = [roh_konto(session, haushalt_id, waehrung="USD") for _ in range(2)]
    buchung = roh_buchung(session, haushalt_id)
    roh_postings(session, buchung, [(euro[0], "10.00"), (euro[1], "-10.00")])
    pruefe_aufgeschobene(session)
    roh_postings(session, buchung, [(dollar[0], "3.00"), (dollar[1], "-3.00")])
    with pytest.raises(IntegrityError) as fehler:
        pruefe_aufgeschobene(session)
    assert constraint_name(fehler.value) == "buchung_eine_waehrung"
