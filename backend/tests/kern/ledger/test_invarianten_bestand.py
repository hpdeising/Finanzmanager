# SPDX-License-Identifier: AGPL-3.0-or-later
"""Prüfung der Invarianten über den ganzen Bestand (Fachkonzept 4.4, E-44).

Verstöße lassen sich nur am Trigger vorbei anlegen: als Superuser mit abgeschalteten
Triggern, in einer Transaktion, die immer zurückgerollt wird. Alle Daten sind erfunden.
"""

import uuid
from collections.abc import Callable, Iterator
from datetime import date
from decimal import Decimal

import pytest
from sqlalchemy import Connection, Engine, text
from sqlalchemy.orm import Session

from app.kern.haushalt import lege_haushalt_an
from app.kern.ledger import PostingEingabe, buche, lege_konto_an, storniere
from app.kern.ledger.invarianten import Verstoss, pruefe_invarianten

TAG = date(2026, 3, 2)


@pytest.fixture
def roh(superuser_engine: Engine) -> Iterator[Connection]:
    with superuser_engine.connect() as verbindung:
        transaktion = verbindung.begin()
        try:
            for tabelle in ("buchung", "posting", "konto_sperre"):
                verbindung.execute(text(f"ALTER TABLE public.{tabelle} DISABLE TRIGGER USER"))
            yield verbindung
        finally:
            transaktion.rollback()


def haushalt(v: Connection) -> uuid.UUID:
    return v.execute(
        text("INSERT INTO haushalt (betriebsart) VALUES ('einzel') RETURNING id")
    ).scalar_one()


def konto(v: Connection, haushalt_id: uuid.UUID, waehrung: str = "EUR") -> uuid.UUID:
    return v.execute(
        text(
            "INSERT INTO konto (haushalt_id, kontoart, rolle, waehrung, bezeichnung)"
            " VALUES (:h, 'passiv', 'test.konto', :w, 'Testkonto') RETURNING id"
        ),
        {"h": haushalt_id, "w": waehrung},
    ).scalar_one()


def buchung(
    v: Connection,
    haushalt_id: uuid.UUID,
    postings: list[tuple[uuid.UUID, str]],
    *,
    storno_von: uuid.UUID | None = None,
    wertstellung: date = TAG,
    erfasst_am: str = "2026-03-02 12:00+00",
) -> uuid.UUID:
    buchung_id = v.execute(
        text(
            "INSERT INTO buchung (haushalt_id, art, wertstellung, buchungsdatum, storno_von,"
            " erfasst_am, erfasst_txid) VALUES (:h, :art, :w, :w, :s, :e, pg_current_xact_id())"
            " RETURNING id"
        ),
        {
            "h": haushalt_id,
            "art": "kern.storno" if storno_von else "test.buchung",
            "w": wertstellung,
            "s": storno_von,
            "e": erfasst_am,
        },
    ).scalar_one()
    for konto_id, betrag in postings:
        v.execute(
            text("INSERT INTO posting (buchung_id, konto_id, betrag) VALUES (:b, :k, :betrag)"),
            {"b": buchung_id, "k": konto_id, "betrag": Decimal(betrag)},
        )
    return buchung_id


def summe_nicht_null(v: Connection) -> uuid.UUID:
    h = haushalt(v)
    return buchung(v, h, [(konto(v, h), "10.00"), (konto(v, h), "-5.00")])


def ein_posting(v: Connection) -> uuid.UUID:
    h = haushalt(v)
    return buchung(v, h, [(konto(v, h), "10.00")])


def ein_konto(v: Connection) -> uuid.UUID:
    h = haushalt(v)
    k = konto(v, h)
    return buchung(v, h, [(k, "10.00"), (k, "-10.00")])


def fremder_haushalt(v: Connection) -> uuid.UUID:
    h, anderer = haushalt(v), haushalt(v)
    return buchung(v, h, [(konto(v, h), "10.00"), (konto(v, anderer), "-10.00")])


def zwei_waehrungen(v: Connection) -> uuid.UUID:
    h = haushalt(v)
    return buchung(v, h, [(konto(v, h), "10.00"), (konto(v, h, "USD"), "-10.00")])


def storno_nicht_spiegelbildlich(v: Connection) -> uuid.UUID:
    h = haushalt(v)
    a, b = konto(v, h), konto(v, h)
    original = buchung(v, h, [(a, "10.00"), (b, "-10.00")])
    return buchung(v, h, [(a, "-9.00"), (b, "9.00")], storno_von=original)


def storno_andere_wertstellung(v: Connection) -> uuid.UUID:
    h = haushalt(v)
    a, b = konto(v, h), konto(v, h)
    original = buchung(v, h, [(a, "10.00"), (b, "-10.00")])
    return buchung(
        v, h, [(a, "-10.00"), (b, "10.00")], storno_von=original, wertstellung=date(2026, 3, 3)
    )


def in_gesperrtem_zeitraum(v: Connection) -> uuid.UUID:
    h = haushalt(v)
    a, b = konto(v, h), konto(v, h)
    v.execute(
        text(
            "INSERT INTO konto_sperre (konto_id, gesperrt_bis, erfasst_am)"
            " VALUES (:k, :bis, '2026-03-01 12:00+00')"
        ),
        {"k": a, "bis": TAG},
    )
    return buchung(v, h, [(a, "10.00"), (b, "-10.00")], erfasst_am="2026-03-05 12:00+00")


@pytest.mark.parametrize(
    ("anlegen", "regel"),
    [
        (summe_nicht_null, "buchung_postings_konten_summe"),
        (ein_posting, "buchung_postings_konten_summe"),
        (ein_konto, "buchung_postings_konten_summe"),
        (fremder_haushalt, "buchung_ein_haushalt"),
        (zwei_waehrungen, "buchung_eine_waehrung"),
        (storno_nicht_spiegelbildlich, "storno_spiegelbildlich"),
        (storno_andere_wertstellung, "storno_original"),
        (in_gesperrtem_zeitraum, "posting_konto_gesperrt"),
    ],
)
def test_findet_verstoss(
    roh: Connection, anlegen: Callable[[Connection], uuid.UUID], regel: str
) -> None:
    buchung_id = anlegen(roh)
    assert Verstoss(regel=regel, buchung_id=buchung_id) in pruefe_invarianten(roh)


def test_sperre_derselben_transaktion_ist_kein_verstoss(roh: Connection) -> None:
    h = haushalt(roh)
    a, b = konto(roh, h), konto(roh, h)
    roh.execute(
        text(
            "INSERT INTO konto_sperre (konto_id, gesperrt_bis, erfasst_am)"
            " VALUES (:k, :bis, '2026-03-05 12:00+00')"
        ),
        {"k": a, "bis": TAG},
    )
    buchung(roh, h, [(a, "10.00"), (b, "-10.00")], erfasst_am="2026-03-05 12:00+00")
    assert pruefe_invarianten(roh) == []


def test_gueltiger_bestand_ohne_befund(session: Session) -> None:
    h = lege_haushalt_an(session, betriebsart="einzel", bundesland="SH").id
    a = lege_konto_an(session, haushalt_id=h, kontoart="passiv", rolle="test.a", bezeichnung="A")
    b = lege_konto_an(session, haushalt_id=h, kontoart="aktiv", rolle="test.b", bezeichnung="B")
    original = buche(
        session,
        haushalt_id=h,
        art="test.buchung",
        wertstellung=TAG,
        postings=[
            PostingEingabe(konto_id=a.id, betrag=Decimal("12.34")),
            PostingEingabe(konto_id=b.id, betrag=Decimal("-12.34")),
        ],
    )
    storniere(session, buchung_id=original.id)
    session.flush()
    assert pruefe_invarianten(session.connection()) == []
