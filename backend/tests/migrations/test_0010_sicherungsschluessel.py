# SPDX-License-Identifier: AGPL-3.0-or-later
"""Migration 0010: Sicherungsschlüssel des Haushalts (Fachkonzept 11.1, E-44).

Geprüft werden Rechte der Laufzeitrolle, Prüfungen der Spalten und der Rückweg. Alle Daten
sind erfunden.
"""

from typing import Any

import pytest
from alembic import command
from sqlalchemy import URL, Engine, text
from sqlalchemy.exc import DBAPIError
from sqlalchemy.orm import Session

from app.kern.db import erzeuge_engine
from app.kern.db.bootstrap import APP_ROLE
from tests.datenbank import (
    HEAD,
    alembic_config,
    constraint_name,
    leere_audit_log,
    migriere,
    neue_testdatenbank,
    roh_haushalt,
)

RECHTE = ("SELECT", "INSERT", "UPDATE", "DELETE", "TRUNCATE", "REFERENCES", "TRIGGER")


def katalog(engine: Engine, sql: str, **parameter: object) -> list[Any]:
    with engine.connect() as verbindung:
        return list(verbindung.execute(text(sql), parameter).all())


def test_rechte_der_laufzeitrolle(owner_engine: Engine) -> None:
    """Ein Sicherungsschlüssel wird angelegt, gelesen und seit Migration 0022 beim
    Schlüsselwechsel ersetzt (E-52), nie gelöscht."""
    for recht in RECHTE:
        zeilen = katalog(
            owner_engine,
            "SELECT has_table_privilege(:rolle, 'public.sicherungsschluessel', :recht)",
            rolle=APP_ROLE,
            recht=recht,
        )
        assert zeilen == [(recht in {"SELECT", "INSERT"},)], recht
    assert katalog(
        owner_engine,
        "SELECT attname FROM pg_attribute"
        " WHERE attrelid = CAST('public.sicherungsschluessel' AS regclass)"
        " AND attnum > 0 AND NOT attisdropped"
        " AND has_column_privilege(:rolle, attrelid, attnum, 'UPDATE') ORDER BY attname",
        rolle=APP_ROLE,
    ) == [("angelegt_am",), ("oeffentlich",), ("privat",)]


@pytest.mark.parametrize(
    ("oeffentlich", "privat", "constraint"),
    [
        (bytes(31), bytes(60), "ck_sicherungsschluessel_oeffentlich_laenge"),
        (bytes(32), bytes(59), "ck_sicherungsschluessel_privat_laenge"),
    ],
)
def test_pruefungen(session: Session, oeffentlich: bytes, privat: bytes, constraint: str) -> None:
    with pytest.raises(DBAPIError) as fehler:
        session.execute(
            text(
                "INSERT INTO sicherungsschluessel (haushalt_id, oeffentlich, privat)"
                " VALUES (:h, :o, :p)"
            ),
            {"h": roh_haushalt(session), "o": oeffentlich, "p": privat},
        )
    assert constraint_name(fehler.value) == constraint


def test_ein_schluessel_je_haushalt(session: Session) -> None:
    haushalt_id = roh_haushalt(session)
    sql = text(
        "INSERT INTO sicherungsschluessel (haushalt_id, oeffentlich, privat) VALUES (:h, :o, :p)"
    )
    session.execute(sql, {"h": haushalt_id, "o": bytes(32), "p": bytes(60)})
    with pytest.raises(DBAPIError) as fehler:
        session.execute(sql, {"h": haushalt_id, "o": bytes(32), "p": bytes(60)})
    assert constraint_name(fehler.value) == "pk_sicherungsschluessel"


def test_rueckweg(admin_url: URL) -> None:
    with neue_testdatenbank(admin_url) as datenbank:
        owner = erzeuge_engine(datenbank.owner_url)
        try:
            leere_audit_log(owner)
            with owner.begin() as verbindung:
                command.downgrade(alembic_config(verbindung), "0009")
            assert katalog(owner, "SELECT to_regclass('public.sicherungsschluessel') IS NULL") == [
                (True,)
            ]
            migriere(datenbank.owner_url)
            assert katalog(owner, "SELECT version_num FROM alembic_version") == [(HEAD,)]
        finally:
            owner.dispose()
