# SPDX-License-Identifier: AGPL-3.0-or-later
"""Migration 0023: Wiederherstellung im Audit-Log (Fachkonzept 4.5, 11.1, E-55, E-56).

Geprüft werden die neue Aktion ``wiederherstellen`` mit dem Zugang ``wiederherstellung``, dass
beide nur zusammen vorkommen, und der Rückweg. Alle Daten sind erfunden.
"""

import uuid

import pytest
from alembic import command
from sqlalchemy import URL, text
from sqlalchemy.exc import DBAPIError
from sqlalchemy.orm import Session

from app.kern.db import erzeuge_engine
from tests.datenbank import (
    HEAD,
    alembic_config,
    constraint_name,
    migriere,
    neue_testdatenbank,
    sqlstate,
)
from tests.migrations.test_0021_einladung import haushalt_von, katalog, roh_benutzer


def roh_eintrag(sitzung: Session, benutzer_id: uuid.UUID, *, aktion: str, zugang: str) -> None:
    sitzung.execute(
        text(
            "INSERT INTO audit_log (haushalt_id, benutzer_id, zugang, entitaet_typ,"
            " entitaet_id, aktion) VALUES (:h, :b, :z, 'haushalt', :h, :a)"
        ),
        {"h": haushalt_von(sitzung, benutzer_id), "b": benutzer_id, "z": zugang, "a": aktion},
    )


def test_wiederherstellung_mit_ihrem_zugang(owner_session: Session) -> None:
    benutzer_id = roh_benutzer(owner_session)
    roh_eintrag(owner_session, benutzer_id, aktion="wiederherstellen", zugang="wiederherstellung")


@pytest.mark.parametrize(
    ("aktion", "zugang", "regel"),
    [
        ("wiederherstellen", "anmeldung", "ck_audit_log_wiederherstellung"),
        ("anlegen", "wiederherstellung", "ck_audit_log_wiederherstellung"),
        ("umbenennen", "anmeldung", "ck_audit_log_aktion"),
        ("anlegen", "ki", "ck_audit_log_zugang"),
    ],
)
def test_nur_zusammen(owner_session: Session, aktion: str, zugang: str, regel: str) -> None:
    benutzer_id = roh_benutzer(owner_session)
    with pytest.raises(DBAPIError) as fehler:
        roh_eintrag(owner_session, benutzer_id, aktion=aktion, zugang=zugang)
    assert sqlstate(fehler.value) == "23514"
    assert constraint_name(fehler.value) == regel


def test_rueckweg_ohne_wiederherstellung(admin_url: URL) -> None:
    with neue_testdatenbank(admin_url) as datenbank:
        owner = erzeuge_engine(datenbank.owner_url)
        try:
            with owner.begin() as verbindung:
                command.downgrade(alembic_config(verbindung), "0022")
            assert katalog(
                owner,
                "SELECT count(*) FROM pg_constraint"
                " WHERE conname = 'ck_audit_log_wiederherstellung'",
            ) == [(0,)]
            with Session(owner) as sitzung:
                benutzer_id = roh_benutzer(sitzung)
                with pytest.raises(DBAPIError) as fehler:
                    roh_eintrag(
                        sitzung, benutzer_id, aktion="wiederherstellen", zugang="wiederherstellung"
                    )
                assert constraint_name(fehler.value) == "ck_audit_log_aktion"
            migriere(datenbank.owner_url)
            assert katalog(owner, "SELECT version_num FROM alembic_version") == [(HEAD,)]
        finally:
            owner.dispose()


def test_rueckweg_bricht_ab(admin_url: URL) -> None:
    """Die alte Fassung kennt die Aktion nicht; der Rückweg ändert nichts."""
    with neue_testdatenbank(admin_url) as datenbank:
        owner = erzeuge_engine(datenbank.owner_url)
        try:
            with Session(owner) as sitzung:
                benutzer_id = roh_benutzer(sitzung)
                roh_eintrag(
                    sitzung, benutzer_id, aktion="wiederherstellen", zugang="wiederherstellung"
                )
                sitzung.commit()
            with pytest.raises(DBAPIError) as fehler, owner.begin() as verbindung:
                command.downgrade(alembic_config(verbindung), "0022")
            assert sqlstate(fehler.value) == "55000"
            assert katalog(owner, "SELECT version_num FROM alembic_version") == [(HEAD,)]
        finally:
            owner.dispose()
