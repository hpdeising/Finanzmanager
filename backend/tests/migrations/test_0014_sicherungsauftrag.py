# SPDX-License-Identifier: AGPL-3.0-or-later
"""Migration 0014: Aufträge an den Sicherungsdienst (Fachkonzept 11.1, E-44).

Geprüft werden Rechte der Laufzeitrolle, Prüfungen der Spalten, die Meldung per NOTIFY und der
Rückweg. Alle Daten sind erfunden.
"""

import uuid
from collections.abc import Iterator
from typing import Any

import pytest
from alembic import command
from sqlalchemy import URL, Connection, Engine, text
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
SPALTEN = (
    "id",
    "haushalt_id",
    "anlass",
    "status",
    "angelegt_am",
    "begonnen_am",
    "beendet_am",
    "datei",
    "fehler",
)
KANAL = "sicherungsauftrag"


def katalog(engine: Engine, sql: str, **parameter: object) -> list[Any]:
    with engine.connect() as verbindung:
        return list(verbindung.execute(text(sql), parameter).all())


def lege_an(session: Session, haushalt_id: uuid.UUID, anlass: str = "passwort_geaendert") -> Any:
    return session.execute(
        text(
            "INSERT INTO sicherungsauftrag (haushalt_id, anlass) VALUES (:h, :a)"
            " RETURNING id, status, angelegt_am, begonnen_am, beendet_am, datei, fehler"
        ),
        {"h": haushalt_id, "a": anlass},
    ).one()


def test_rechte_der_laufzeitrolle(owner_engine: Engine) -> None:
    """Lesen und anlegen; beim Anlegen nur Haushalt und Anlass. Nie ändern oder löschen."""
    for recht in RECHTE:
        zeilen = katalog(
            owner_engine,
            "SELECT has_table_privilege(:rolle, 'public.sicherungsauftrag', :recht)",
            rolle=APP_ROLE,
            recht=recht,
        )
        assert zeilen == [(recht == "SELECT",)], recht
    for spalte in SPALTEN:
        for recht in ("INSERT", "UPDATE", "REFERENCES"):
            zeilen = katalog(
                owner_engine,
                "SELECT has_column_privilege(:rolle, 'public.sicherungsauftrag', :spalte, :recht)",
                rolle=APP_ROLE,
                spalte=spalte,
                recht=recht,
            )
            erwartet = recht == "INSERT" and spalte in {"haushalt_id", "anlass"}
            assert zeilen == [(erwartet,)], (spalte, recht)


def test_laufzeitrolle_legt_offenen_auftrag_an(session: Session) -> None:
    auftrag = lege_an(session, roh_haushalt(session))
    assert isinstance(auftrag.id, uuid.UUID)
    assert auftrag.status == "offen"
    assert auftrag.angelegt_am is not None
    assert (auftrag.begonnen_am, auftrag.beendet_am, auftrag.datei, auftrag.fehler) == (
        None,
        None,
        None,
        None,
    )


@pytest.mark.parametrize(
    "sql",
    [
        "INSERT INTO sicherungsauftrag (haushalt_id, anlass, status)"
        " VALUES (:h, 'passwort_geaendert', 'fertig')",
        "INSERT INTO sicherungsauftrag (id, haushalt_id, anlass)"
        " VALUES (gen_random_uuid(), :h, 'passwort_geaendert')",
        "UPDATE sicherungsauftrag SET status = 'fehlgeschlagen' WHERE haushalt_id = :h",
        "DELETE FROM sicherungsauftrag WHERE haushalt_id = :h",
    ],
)
def test_laufzeitrolle_setzt_keinen_status(session: Session, sql: str) -> None:
    haushalt_id = roh_haushalt(session)
    lege_an(session, haushalt_id)
    with pytest.raises(DBAPIError) as fehler:
        session.execute(text(sql), {"h": haushalt_id})
    assert sqlstate(fehler.value) == "42501"  # insufficient_privilege


def test_unbekannter_anlass(session: Session) -> None:
    with pytest.raises(DBAPIError) as fehler:
        lege_an(session, roh_haushalt(session), anlass="einfach_so")
    assert constraint_name(fehler.value) == "ck_sicherungsauftrag_anlass"


@pytest.mark.parametrize(
    ("setzen", "constraint"),
    [
        ("status = 'unterwegs'", "ck_sicherungsauftrag_ergebnis"),
        ("status = 'laeuft'", "ck_sicherungsauftrag_ergebnis"),
        (
            "status = 'fertig', begonnen_am = now(), beendet_am = now()",
            "ck_sicherungsauftrag_ergebnis",
        ),
        (
            "status = 'fehlgeschlagen', begonnen_am = now(), beendet_am = now()",
            "ck_sicherungsauftrag_ergebnis",
        ),
        (
            "status = 'fertig', begonnen_am = now(), beendet_am = now(), datei = 'x', fehler = 'y'",
            "ck_sicherungsauftrag_ergebnis",
        ),
        ("datei = 'x'", "ck_sicherungsauftrag_ergebnis"),
    ],
)
def test_pruefungen_des_ergebnisses(owner_session: Session, setzen: str, constraint: str) -> None:
    haushalt_id = roh_haushalt(owner_session)
    auftrag = lege_an(owner_session, haushalt_id)
    with pytest.raises(DBAPIError) as fehler:
        owner_session.execute(
            text(f"UPDATE sicherungsauftrag SET {setzen} WHERE id = :id"),  # noqa: S608
            {"id": auftrag.id},
        )
    assert constraint_name(fehler.value) == constraint


@pytest.mark.parametrize(
    "setzen",
    [
        "status = 'laeuft', begonnen_am = now()",
        "status = 'fertig', begonnen_am = now(), beendet_am = now(),"
        " datei = 'finanzmanager-20261208T210000Z.sicherung'",
        "status = 'fehlgeschlagen', begonnen_am = now(), beendet_am = now(), fehler = 'kaputt'",
    ],
)
def test_eigentuemer_setzt_den_status(owner_session: Session, setzen: str) -> None:
    auftrag = lege_an(owner_session, roh_haushalt(owner_session))
    owner_session.execute(
        text(f"UPDATE sicherungsauftrag SET {setzen} WHERE id = :id"),  # noqa: S608
        {"id": auftrag.id},
    )


@pytest.fixture
def frische_datenbank(admin_url: URL) -> Iterator[Sitzungsdatenbank]:
    with neue_testdatenbank(admin_url) as datenbank:
        yield datenbank


def _lausche(verbindung: Connection) -> None:
    verbindung.exec_driver_sql(f"LISTEN {KANAL}")


def _meldungen(verbindung: Connection, sekunden: float) -> list[tuple[str, str]]:
    roh = verbindung.connection.driver_connection
    assert roh is not None
    return [(n.channel, n.payload) for n in roh.notifies(timeout=sekunden, stop_after=1)]


def test_neuer_auftrag_meldet_sich_erst_mit_dem_commit(
    frische_datenbank: Sitzungsdatenbank,
) -> None:
    app = erzeuge_engine(frische_datenbank.app_url)
    owner = erzeuge_engine(frische_datenbank.owner_url)
    try:
        with owner.connect().execution_options(isolation_level="AUTOCOMMIT") as lauscher:
            _lausche(lauscher)
            with Session(app) as session:
                haushalt_id = roh_haushalt(session)
                session.commit()
                lege_an(session, haushalt_id)
                session.rollback()
            assert _meldungen(lauscher, 0.5) == []
            with Session(app) as session:
                auftrag = lege_an(session, haushalt_id)
                session.commit()
            assert _meldungen(lauscher, 5) == [(KANAL, str(auftrag.id))]
    finally:
        app.dispose()
        owner.dispose()


def test_rueckweg(frische_datenbank: Sitzungsdatenbank) -> None:
    owner = erzeuge_engine(frische_datenbank.owner_url)
    try:
        leere_audit_log(owner)
        with owner.begin() as verbindung:
            command.downgrade(alembic_config(verbindung), "0013")
        assert katalog(
            owner,
            "SELECT to_regclass('public.sicherungsauftrag') IS NULL,"
            " to_regprocedure('public.sicherung_auftrag_melden()') IS NULL",
        ) == [(True, True)]
        migriere(frische_datenbank.owner_url)
        assert katalog(owner, "SELECT version_num FROM alembic_version") == [(HEAD,)]
    finally:
        owner.dispose()
