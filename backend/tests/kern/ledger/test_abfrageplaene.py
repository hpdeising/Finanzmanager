# SPDX-License-Identifier: AGPL-3.0-or-later
"""Viele Buchungen über eine Verbindung, die schon bei kleinen Tabellen gebucht hat (Kap. 4.4).

PostgreSQL merkt sich je Verbindung die Pläne der Abfragen in Triggern und Fremdschlüsselprüfungen.
Bei wenigen Zeilen liest ein solcher Plan die ganze Tabelle. Bliebe er für einen großen Import
gültig, läse jede neue Zeile alle anderen. Gemessen werden gelesene Zeilen, nicht Sekunden.
"""

import uuid
from collections.abc import Callable, Iterator
from datetime import date
from decimal import Decimal

import pytest
from sqlalchemy import URL, create_engine, text
from sqlalchemy.orm import Session

from app.kern.db import erzeuge_engine
from app.kern.ledger import Buchungsentwurf, PostingEingabe, buche_alle, storniere_alle
from tests.datenbank import neue_testdatenbank, pruefe_aufgeschobene
from tests.kern.ledger.conftest import Konten, lege_konten_an

VIELE = 2000
JE_BUCHUNG_HOECHSTENS = 10
"""Ganz gelesene Zeilen je neuer Buchung. Mit dem veralteten Plan sind es Tausende."""


def _buche(session: Session, konten: Konten, anzahl: int) -> list[uuid.UUID]:
    postings = (
        PostingEingabe(konten.zinsaufwand, Decimal(5)),
        PostingEingabe(konten.hauptforderung, Decimal(-5)),
    )
    entwurf = Buchungsentwurf("test.zinsen", date(2026, 1, 2), postings)
    buchungen = buche_alle(session, haushalt_id=konten.haushalt_id, entwuerfe=[entwurf] * anzahl)
    return [b.id for b in buchungen]


def _stand(session: Session) -> int:
    return session.execute(
        text(
            "SELECT sum(seq_tup_read)::bigint FROM pg_stat_xact_user_tables"
            " WHERE relid IN ('public.buchung'::regclass, 'public.posting'::regclass)"
        )
    ).scalar_one()


def _ganz_gelesen(session: Session, schreibe: Callable[[], object]) -> int:
    """Zeilen, die ``schreibe`` samt allen Prüfungen beim Lesen ganzer Tabellen anfasst.

    Als Differenz in einer Transaktion: PostgreSQL meldet seine Zähler nur etwa jede Sekunde ab,
    bis dahin stehen auch die der vorigen Transaktion darin.
    """
    vorher = _stand(session)
    schreibe()
    pruefe_aufgeschobene(session)
    return _stand(session) - vorher


@pytest.fixture
def lage(admin_url: URL) -> Iterator[tuple[Session, Konten, list[uuid.UUID]]]:
    """Laufzeitrolle an einer Verbindung, deren Pläne aus der Zeit kleiner Tabellen stammen.

    Eigene Datenbank, weil die Statistik der gemeinsamen von den anderen Tests abhängt.
    """
    with neue_testdatenbank(admin_url) as datenbank:
        engine = erzeuge_engine(datenbank.app_url)
        admin = create_engine(datenbank.admin_url, hide_parameters=True)
        try:
            with engine.connect() as verbindung:
                session = Session(verbindung, expire_on_commit=False)
                konten = lege_konten_an(session)
                _buche(session, konten, 50)
                session.commit()
                # Das erledigt im Betrieb der Autovacuum kurz nach dem ersten kleinen Import.
                with admin.begin() as als_admin:
                    als_admin.execute(text("ANALYZE public.buchung, public.posting"))
                kleine: list[uuid.UUID] = []
                gelesen = _ganz_gelesen(session, lambda: kleine.extend(_buche(session, konten, 20)))
                assert gelesen > 20 * 50, "Die gemerkten Pläne lesen nicht die ganze Tabelle."
                session.commit()
                yield session, konten, kleine
                session.close()
        finally:
            admin.dispose()
            engine.dispose()


def test_viele_buchungen_lesen_nicht_jedes_mal_alle(
    lage: tuple[Session, Konten, list[uuid.UUID]],
) -> None:
    """Ein Import und sein Storno in zwei Transaktionen derselben Verbindung."""
    session, konten, _ = lage
    ids: list[uuid.UUID] = []
    gelesen = _ganz_gelesen(session, lambda: ids.extend(_buche(session, konten, VIELE)))
    assert gelesen <= JE_BUCHUNG_HOECHSTENS * VIELE
    session.commit()
    gelesen = _ganz_gelesen(session, lambda: storniere_alle(session, buchung_ids=ids))
    assert gelesen <= JE_BUCHUNG_HOECHSTENS * VIELE


def test_stornos_nach_einem_import_ueber_eine_andere_verbindung(
    lage: tuple[Session, Konten, list[uuid.UUID]],
) -> None:
    """Die Tabelle ist gewachsen, ohne dass diese Verbindung dabei neue Pläne bekam."""
    session, konten, kleine = lage
    storniere_alle(session, buchung_ids=kleine)
    session.commit()
    with session.connection().engine.connect() as andere, Session(andere) as fremd:
        ids = _buche(fremd, konten, VIELE)
        fremd.commit()
    gelesen = _ganz_gelesen(session, lambda: storniere_alle(session, buchung_ids=ids))
    assert gelesen <= JE_BUCHUNG_HOECHSTENS * VIELE
