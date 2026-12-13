# SPDX-License-Identifier: AGPL-3.0-or-later
"""Migration 0009: mehrere Belege je Ereignis (E-43, Entscheidung vom 08.12.2026).

Mehrseitige Briefe kommen als mehrere Fotos; deshalb darf ein Ereignis mehrere Belege haben.
Dasselbe Dokument belegt dasselbe Ereignis höchstens einmal. Alle Daten sind erfunden.
"""

import pytest
from alembic import command
from sqlalchemy import URL
from sqlalchemy.exc import DBAPIError
from sqlalchemy.orm import Session

from app.kern.db import erzeuge_engine
from tests.datenbank import (
    HEAD,
    alembic_config,
    constraint_name,
    leere_audit_log,
    migriere,
    neue_testdatenbank,
    roh_haushalt,
    sqlstate,
)
from tests.migrations.test_0008_dokumente import (
    anzahl,
    belegen,
    katalog,
    roh_akte,
    roh_dokument,
    roh_ereignis,
    zuordnen,
)


def test_mehrere_belege_je_ereignis(session: Session) -> None:
    haushalt_id = roh_haushalt(session)
    akte = roh_akte(session, haushalt_id)
    ereignis_id = roh_ereignis(session, akte)
    seite_1, seite_2 = roh_dokument(session, haushalt_id), roh_dokument(session, haushalt_id)
    zuordnen(session, akte, seite_1)
    zuordnen(session, akte, seite_2)
    belegen(session, akte, ereignis_id, seite_1)
    belegen(session, akte, ereignis_id, seite_2)
    assert anzahl(session, "ereignis_beleg") == 2


def test_dokument_belegt_ereignis_nur_einmal(session: Session) -> None:
    haushalt_id = roh_haushalt(session)
    akte = roh_akte(session, haushalt_id)
    ereignis_id = roh_ereignis(session, akte)
    dokument_id = roh_dokument(session, haushalt_id)
    zuordnen(session, akte, dokument_id)
    belegen(session, akte, ereignis_id, dokument_id)
    with pytest.raises(DBAPIError) as fehler:
        belegen(session, akte, ereignis_id, dokument_id)
    assert constraint_name(fehler.value) == "pk_ereignis_beleg"


def test_ein_dokument_belegt_mehrere_ereignisse(session: Session) -> None:
    haushalt_id = roh_haushalt(session)
    akte = roh_akte(session, haushalt_id)
    dokument_id = roh_dokument(session, haushalt_id)
    zuordnen(session, akte, dokument_id)
    belegen(session, akte, roh_ereignis(session, akte), dokument_id)
    belegen(session, akte, roh_ereignis(session, akte), dokument_id)
    assert anzahl(session, "ereignis_beleg") == 2


def test_rueckweg_mit_hoechstens_einem_beleg_je_ereignis(admin_url: URL) -> None:
    with neue_testdatenbank(admin_url) as datenbank:
        app = erzeuge_engine(datenbank.app_url)
        owner = erzeuge_engine(datenbank.owner_url)
        try:
            with Session(app) as sitzung:
                haushalt_id = roh_haushalt(sitzung)
                akte = roh_akte(sitzung, haushalt_id)
                dokument_id = roh_dokument(sitzung, haushalt_id)
                zuordnen(sitzung, akte, dokument_id)
                belegen(sitzung, akte, roh_ereignis(sitzung, akte), dokument_id)
                belegen(sitzung, akte, roh_ereignis(sitzung, akte), dokument_id)
                sitzung.commit()
            leere_audit_log(owner)
            with owner.begin() as verbindung:
                command.downgrade(alembic_config(verbindung), "0008")
            spalten = katalog(
                owner,
                "SELECT a.attname FROM pg_constraint c JOIN pg_attribute a"
                " ON a.attrelid = c.conrelid AND a.attnum = ANY (c.conkey)"
                " WHERE c.conname = 'pk_ereignis_beleg'",
            )
            assert spalten == [("ereignis_id",)]
            migriere(datenbank.owner_url)
            assert katalog(owner, "SELECT version_num FROM alembic_version") == [(HEAD,)]
            assert katalog(owner, "SELECT count(*) FROM ereignis_beleg") == [(2,)]
        finally:
            app.dispose()
            owner.dispose()


def test_rueckweg_bricht_ab_bei_mehreren_belegen_je_ereignis(admin_url: URL) -> None:
    """Der Rückweg verwirft keinen Beleg stillschweigend."""
    with neue_testdatenbank(admin_url) as datenbank:
        app = erzeuge_engine(datenbank.app_url)
        owner = erzeuge_engine(datenbank.owner_url)
        try:
            with Session(app) as sitzung:
                haushalt_id = roh_haushalt(sitzung)
                akte = roh_akte(sitzung, haushalt_id)
                ereignis_id = roh_ereignis(sitzung, akte)
                for _ in range(2):
                    dokument_id = roh_dokument(sitzung, haushalt_id)
                    zuordnen(sitzung, akte, dokument_id)
                    belegen(sitzung, akte, ereignis_id, dokument_id)
                sitzung.commit()
            leere_audit_log(owner)
            with pytest.raises(DBAPIError) as fehler, owner.begin() as verbindung:
                command.downgrade(alembic_config(verbindung), "0008")
            assert sqlstate(fehler.value) == "55000"
            assert katalog(owner, "SELECT version_num FROM alembic_version") == [(HEAD,)]
        finally:
            app.dispose()
            owner.dispose()
