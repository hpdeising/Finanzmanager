# SPDX-License-Identifier: AGPL-3.0-or-later
"""Migration 0016: Stand der Sicherung je Haushalt (Fachkonzept 11.1, E-19).

Geprüft werden Rechte der Laufzeitrolle, Prüfungen der Spalten und der Rückweg. Alle Daten
sind erfunden.
"""

import uuid
from collections.abc import Iterator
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
    Sitzungsdatenbank,
    alembic_config,
    constraint_name,
    leere_audit_log,
    migriere,
    neue_testdatenbank,
    roh_haushalt,
    sqlstate,
)

RECHTE = ("SELECT", "INSERT", "UPDATE", "DELETE", "TRUNCATE", "REFERENCES", "TRIGGER")
SPALTEN = ("haushalt_id", "versuch_am", "ergebnis", "erfolg_am")


def katalog(engine: Engine, sql: str, **parameter: object) -> list[Any]:
    with engine.connect() as verbindung:
        return list(verbindung.execute(text(sql), parameter).all())


def vermerke(session: Session, haushalt_id: uuid.UUID, werte: str) -> None:
    sql = "INSERT INTO sicherungsstand (haushalt_id, versuch_am, ergebnis, erfolg_am) VALUES"
    session.execute(text(f"{sql} (:h, {werte})"), {"h": haushalt_id})


def test_rechte_der_laufzeitrolle(owner_engine: Engine) -> None:
    """Nur lesen (E-19): Schreiben darf allein die Eigentümerrolle."""
    for recht in RECHTE:
        zeilen = katalog(
            owner_engine,
            "SELECT has_table_privilege(:rolle, 'public.sicherungsstand', :recht)",
            rolle=APP_ROLE,
            recht=recht,
        )
        assert zeilen == [(recht == "SELECT",)], recht
    for spalte in SPALTEN:
        for recht in ("INSERT", "UPDATE", "REFERENCES"):
            zeilen = katalog(
                owner_engine,
                "SELECT has_column_privilege(:rolle, 'public.sicherungsstand', :spalte, :recht)",
                rolle=APP_ROLE,
                spalte=spalte,
                recht=recht,
            )
            assert zeilen == [(False,)], (spalte, recht)


@pytest.mark.parametrize(
    "sql",
    [
        "INSERT INTO sicherungsstand (haushalt_id, versuch_am, ergebnis, erfolg_am)"
        " VALUES (:h, now(), 'erfolg', now())",
        "UPDATE sicherungsstand SET ergebnis = 'erfolg' WHERE haushalt_id = :h",
        "DELETE FROM sicherungsstand WHERE haushalt_id = :h",
    ],
)
def test_laufzeitrolle_schreibt_nicht(session: Session, sql: str) -> None:
    with pytest.raises(DBAPIError) as fehler:
        session.execute(text(sql), {"h": roh_haushalt(session)})
    assert sqlstate(fehler.value) == "42501"  # insufficient_privilege


@pytest.mark.parametrize(
    "werte",
    [
        "now(), 'erfolg', now()",
        "now(), 'fehlgeschlagen', NULL",
        "now(), 'ziel_ohne_markierung', now() - interval '2 days'",
        "now(), 'fehlgeschlagen', now()",
    ],
)
def test_eigentuemer_vermerkt(owner_session: Session, werte: str) -> None:
    haushalt_id = roh_haushalt(owner_session)
    vermerke(owner_session, haushalt_id, werte)
    zeilen = owner_session.execute(
        text("SELECT ergebnis FROM sicherungsstand WHERE haushalt_id = :h"), {"h": haushalt_id}
    ).all()
    assert len(zeilen) == 1


@pytest.mark.parametrize(
    ("werte", "constraint"),
    [
        ("now(), 'vielleicht', NULL", "ck_sicherungsstand_ergebnis"),
        ("now(), 'erfolg', NULL", "ck_sicherungsstand_erfolg"),
        ("now(), 'erfolg', now() - interval '1 hour'", "ck_sicherungsstand_erfolg"),
        ("now(), 'fehlgeschlagen', now() + interval '1 hour'", "ck_sicherungsstand_erfolg"),
    ],
)
def test_pruefungen(owner_session: Session, werte: str, constraint: str) -> None:
    with pytest.raises(DBAPIError) as fehler:
        vermerke(owner_session, roh_haushalt(owner_session), werte)
    assert constraint_name(fehler.value) == constraint


def test_eine_zeile_je_haushalt(owner_session: Session) -> None:
    haushalt_id = roh_haushalt(owner_session)
    vermerke(owner_session, haushalt_id, "now(), 'erfolg', now()")
    with pytest.raises(DBAPIError) as fehler:
        vermerke(owner_session, haushalt_id, "now(), 'erfolg', now()")
    assert sqlstate(fehler.value) == "23505"  # unique_violation


@pytest.fixture
def frische_datenbank(admin_url: URL) -> Iterator[Sitzungsdatenbank]:
    with neue_testdatenbank(admin_url) as datenbank:
        yield datenbank


def test_rueckweg(frische_datenbank: Sitzungsdatenbank) -> None:
    owner = erzeuge_engine(frische_datenbank.owner_url)
    try:
        leere_audit_log(owner)
        with owner.begin() as verbindung:
            command.downgrade(alembic_config(verbindung), "0015")
        assert katalog(owner, "SELECT to_regclass('public.sicherungsstand') IS NULL") == [(True,)]
        migriere(frische_datenbank.owner_url)
        assert katalog(owner, "SELECT version_num FROM alembic_version") == [(HEAD,)]
    finally:
        owner.dispose()
