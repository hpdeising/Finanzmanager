# SPDX-License-Identifier: AGPL-3.0-or-later
"""Migration 0024: Behalten nach einer Wiederherstellung (Fachkonzept 4.5, 11.1, E-56;
Entscheidung vom 15.12.2026).

Geprüft werden die neue Spalte, dass die Laufzeitrolle an ``benutzer`` nur sie zusätzlich ändern
darf, dass der Trigger des Audit-Logs ihre Änderung ohne Wert festhält, und der Rückweg. Alle
Daten sind erfunden.
"""

import pytest
from alembic import command
from sqlalchemy import URL, Engine, text
from sqlalchemy.exc import DBAPIError
from sqlalchemy.orm import Session

from app.kern.db import erzeuge_engine
from tests.datenbank import HEAD, alembic_config, migriere, neue_testdatenbank, sqlstate
from tests.migrations.test_0021_einladung import katalog, roh_benutzer
from tests.migrations.test_0022_schluesselwechsel import update_spalten

UPDATE_VOR_0024 = ["deaktiviert_am", "heimnetz_gesperrt_bis", "passwort_hash", "verwalter"]


def test_laufzeitrolle_aendert_zusaetzlich_nur_behalten_am(owner_engine: Engine) -> None:
    assert update_spalten(owner_engine, "benutzer") == sorted([*UPDATE_VOR_0024, "behalten_am"])


def test_audit_log_nennt_das_feld_ohne_wert(admin_url: URL) -> None:
    with neue_testdatenbank(admin_url) as datenbank:
        app = erzeuge_engine(datenbank.app_url)
        try:
            with Session(app) as sitzung:
                benutzer_id = roh_benutzer(sitzung)
                sitzung.commit()
            with Session(app) as sitzung:
                roh_benutzer(sitzung)  # setzt den Handelnden für den Trigger
                sitzung.execute(
                    text("UPDATE benutzer SET behalten_am = now() WHERE id = :b"),
                    {"b": benutzer_id},
                )
                sitzung.commit()
            assert katalog(
                app,
                "SELECT aktion, felder FROM audit_log WHERE entitaet_typ = 'benutzer'"
                " AND entitaet_id = :b AND aktion = 'aendern'",
                b=benutzer_id,
            ) == [("aendern", ["behalten_am"])]
        finally:
            app.dispose()


def test_rueckweg_ohne_behalten(admin_url: URL) -> None:
    with neue_testdatenbank(admin_url) as datenbank:
        owner = erzeuge_engine(datenbank.owner_url)
        try:
            with owner.begin() as verbindung:
                command.downgrade(alembic_config(verbindung), "0023")
            assert update_spalten(owner, "benutzer") == UPDATE_VOR_0024
            assert katalog(
                owner,
                "SELECT count(*) FROM information_schema.columns"
                " WHERE table_name = 'benutzer' AND column_name = 'behalten_am'",
            ) == [(0,)]
            migriere(datenbank.owner_url)
            assert katalog(owner, "SELECT version_num FROM alembic_version") == [(HEAD,)]
        finally:
            owner.dispose()


def test_rueckweg_bricht_ab(admin_url: URL) -> None:
    """Die ältere Fassung würde die behaltene Person wieder als zurückgekehrt melden."""
    with neue_testdatenbank(admin_url) as datenbank:
        owner = erzeuge_engine(datenbank.owner_url)
        try:
            with Session(owner) as sitzung:
                benutzer_id = roh_benutzer(sitzung)
                sitzung.execute(
                    text("UPDATE benutzer SET behalten_am = now() WHERE id = :b"),
                    {"b": benutzer_id},
                )
                sitzung.commit()
            with pytest.raises(DBAPIError) as fehler, owner.begin() as verbindung:
                command.downgrade(alembic_config(verbindung), "0023")
            assert sqlstate(fehler.value) == "55000"
            assert katalog(owner, "SELECT version_num FROM alembic_version") == [(HEAD,)]
        finally:
            owner.dispose()
