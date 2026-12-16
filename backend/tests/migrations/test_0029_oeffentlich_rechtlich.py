# SPDX-License-Identifier: AGPL-3.0-or-later
"""Migration 0029: Kennzeichen öffentlich-rechtlich an der Akte (Fachkonzept Kap. 4.5; E-59).

Geprüft werden die Vorgabe für bestehende und neue Akten und der Rückweg. Alle Daten sind
erfunden.
"""

import pytest
from alembic import command
from sqlalchemy import URL, Engine, text
from sqlalchemy.exc import DBAPIError
from sqlalchemy.orm import Session

from app.kern.db import erzeuge_engine
from tests.datenbank import (
    HEAD,
    alembic_config,
    migriere,
    neue_testdatenbank,
    roh_haushalt,
    sqlstate,
)
from tests.migrations.test_0008_dokumente import katalog, roh_akte


def test_bestehende_akten_sind_nicht_oeffentlich_rechtlich(admin_url: URL) -> None:
    with neue_testdatenbank(admin_url, migrieren=False) as datenbank:
        migriere(datenbank.owner_url, "0028")
        owner = erzeuge_engine(datenbank.owner_url)
        try:
            with Session(owner) as sitzung:
                roh_akte(sitzung, roh_haushalt(sitzung))
                sitzung.commit()
            migriere(datenbank.owner_url)
            assert katalog(owner, "SELECT oeffentlich_rechtlich FROM akte") == [(False,)]
        finally:
            owner.dispose()


def test_neue_akte_ist_ohne_angabe_nicht_oeffentlich_rechtlich(owner_engine: Engine) -> None:
    with Session(owner_engine) as sitzung:
        akte_id = roh_akte(sitzung, roh_haushalt(sitzung))
        wert = sitzung.execute(
            text("SELECT oeffentlich_rechtlich FROM akte WHERE id = :a"), {"a": akte_id}
        ).scalar_one()
        sitzung.rollback()
    assert wert is False


def test_rueckweg_ohne_kennzeichen(admin_url: URL) -> None:
    with neue_testdatenbank(admin_url) as datenbank:
        owner = erzeuge_engine(datenbank.owner_url)
        try:
            with Session(owner) as sitzung:
                roh_akte(sitzung, roh_haushalt(sitzung))
                sitzung.commit()
            with owner.begin() as verbindung:
                command.downgrade(alembic_config(verbindung), "0028")
            assert katalog(
                owner,
                "SELECT count(*) FROM information_schema.columns"
                " WHERE table_name = 'akte' AND column_name = 'oeffentlich_rechtlich'",
            ) == [(0,)]
            assert katalog(owner, "SELECT count(*) FROM akte") == [(1,)]
            migriere(datenbank.owner_url)
            assert katalog(owner, "SELECT version_num FROM alembic_version") == [(HEAD,)]
        finally:
            owner.dispose()


def test_rueckweg_bricht_ab_wenn_eine_akte_das_kennzeichen_traegt(admin_url: URL) -> None:
    with neue_testdatenbank(admin_url) as datenbank:
        owner = erzeuge_engine(datenbank.owner_url)
        try:
            with Session(owner) as sitzung:
                akte_id = roh_akte(sitzung, roh_haushalt(sitzung))
                sitzung.execute(
                    text("UPDATE akte SET oeffentlich_rechtlich = true WHERE id = :a"),
                    {"a": akte_id},
                )
                sitzung.commit()
            with pytest.raises(DBAPIError) as fehler, owner.begin() as verbindung:
                command.downgrade(alembic_config(verbindung), "0028")
            assert sqlstate(fehler.value) == "55000"
            assert katalog(owner, "SELECT version_num FROM alembic_version") == [(HEAD,)]
            assert katalog(owner, "SELECT oeffentlich_rechtlich FROM akte") == [(True,)]
        finally:
            owner.dispose()
