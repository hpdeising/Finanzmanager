# SPDX-License-Identifier: AGPL-3.0-or-later
"""Migration 0047: Umsatz, dem eine Dublette gleicht (Fachkonzept Kap. 4.5, 8).

Der Rückweg entfernt nur den Verweis; Umsätze und ihr Stand bleiben. Alle Daten sind erfunden.
"""

import pytest
from alembic import command
from sqlalchemy import URL, text
from sqlalchemy.exc import DBAPIError
from sqlalchemy.orm import Session

from app.kern.db import erzeuge_engine
from app.kern.db.bootstrap import APP_ROLE
from tests.datenbank import (
    HEAD,
    alembic_config,
    constraint_name,
    neue_testdatenbank,
    roh_haushalt,
)
from tests.datenbank import person as roh_person
from tests.migrations.test_0008_dokumente import katalog


def roh_umsaetze(sitzung: Session) -> None:
    """Zwei Umsätze eines Kontos ohne Buchung: ein stornierter und eine Dublette."""
    haushalt_id = roh_haushalt(sitzung)
    sitzung.execute(
        text(
            "WITH k AS (INSERT INTO konto (haushalt_id, kontoart, rolle, bezeichnung)"
            " VALUES (:h, 'aktiv', 'konten.bankkonto', 'Konto') RETURNING id),"
            " b AS (INSERT INTO bankkonto (haushalt_id, eigentuemer_id, konto_id, art, name,"
            " schluesselversion, anfangsbestand, anfang_am)"
            " SELECT :h, :p, k.id, 'giro', :c, 1, 0, DATE '2026-01-01' FROM k RETURNING id)"
            " INSERT INTO umsatz (haushalt_id, bankkonto_id, buchungstag, betrag, herkunft, stand)"
            " SELECT :h, b.id, DATE '2026-02-01', -10, 'hand', s FROM b,"
            " unnest(ARRAY['storniert', 'dublette']) s"
        ),
        {"h": haushalt_id, "p": roh_person(sitzung, haushalt_id), "c": bytes(29)},
    )


VERWEIS = (
    "UPDATE umsatz SET gleicht_id = (SELECT id FROM umsatz WHERE stand = 'storniert')"
    " WHERE stand = 'dublette'"
)


def test_verweis_nur_auf_einen_anderen(owner_session: Session) -> None:
    roh_umsaetze(owner_session)
    owner_session.execute(text(VERWEIS))
    with pytest.raises(DBAPIError) as fehler:
        owner_session.execute(text("UPDATE umsatz SET gleicht_id = id WHERE stand = 'dublette'"))
    assert constraint_name(fehler.value) == "ck_umsatz_gleicht_anderem"


def test_recht_und_rueckweg(admin_url: URL) -> None:
    with neue_testdatenbank(admin_url) as datenbank:
        owner = erzeuge_engine(datenbank.owner_url)
        try:
            assert katalog(
                owner,
                "SELECT has_column_privilege(:rolle, 'public.umsatz', 'gleicht_id', 'UPDATE')",
                rolle=APP_ROLE,
            ) == [(True,)]
            with Session(owner) as sitzung:
                roh_umsaetze(sitzung)
                sitzung.execute(text(VERWEIS))
                sitzung.commit()
            with owner.begin() as verbindung:
                command.downgrade(alembic_config(verbindung), "0046")
            staende = "SELECT stand FROM umsatz ORDER BY stand"
            assert katalog(owner, staende) == [("dublette",), ("storniert",)]
            with owner.begin() as verbindung:
                command.upgrade(alembic_config(verbindung), HEAD)
            assert katalog(owner, "SELECT count(*), count(gleicht_id) FROM umsatz") == [(2, 0)]
        finally:
            owner.dispose()
