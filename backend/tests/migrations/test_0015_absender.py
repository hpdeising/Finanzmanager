# SPDX-License-Identifier: AGPL-3.0-or-later
"""Migration 0015: Absender der Schreiben am Benutzer (Fachkonzept Kap. 9, E-47).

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

HASH = "$argon2id$v=19$m=8,t=1,p=1$c2FsdHNhbHQ$aGFzaGhhc2hoYXNo"
RECHTE = ("SELECT", "INSERT", "UPDATE", "DELETE", "TRUNCATE", "REFERENCES", "TRIGGER")
SPALTEN = ("benutzer_id", "inhalt", "schluesselversion", "geaendert_am")


def katalog(engine: Engine, sql: str, **parameter: object) -> list[Any]:
    with engine.connect() as verbindung:
        return list(verbindung.execute(text(sql), parameter).all())


def roh_benutzer(sitzung: Session, anmeldename: str = "erika") -> uuid.UUID:
    return sitzung.execute(
        text(
            "INSERT INTO benutzer (haushalt_id, anmeldename, passwort_hash, verwalter)"
            " VALUES (:h, :n, :p, true) RETURNING id"
        ),
        {"h": roh_haushalt(sitzung), "n": anmeldename, "p": HASH},
    ).scalar_one()


def roh_absender(sitzung: Session, benutzer_id: uuid.UUID, inhalt: bytes = bytes(40)) -> None:
    sitzung.execute(
        text("INSERT INTO absender (benutzer_id, inhalt, schluesselversion) VALUES (:b, :i, 1)"),
        {"b": benutzer_id, "i": inhalt},
    )


def test_rechte_der_laufzeitrolle(owner_engine: Engine) -> None:
    """Lesen, anlegen, löschen; ändern nur Inhalt, Schlüsselversion und Zeitpunkt."""
    for recht in RECHTE:
        zeilen = katalog(
            owner_engine,
            "SELECT has_table_privilege(:rolle, 'public.absender', :recht)",
            rolle=APP_ROLE,
            recht=recht,
        )
        assert zeilen == [(recht in {"SELECT", "INSERT", "DELETE"},)], recht
    for spalte in SPALTEN:
        zeilen = katalog(
            owner_engine,
            "SELECT has_column_privilege(:rolle, 'public.absender', :spalte, 'UPDATE')",
            rolle=APP_ROLE,
            spalte=spalte,
        )
        assert zeilen == [(spalte != "benutzer_id",)], spalte


def test_laufzeitrolle_merkt_aendert_und_loescht(session: Session) -> None:
    benutzer_id = roh_benutzer(session)
    roh_absender(session, benutzer_id)
    session.execute(
        text("UPDATE absender SET inhalt = :i, geaendert_am = now() WHERE benutzer_id = :b"),
        {"i": bytes(50), "b": benutzer_id},
    )
    assert (
        session.execute(
            text("SELECT octet_length(inhalt) FROM absender WHERE benutzer_id = :b"),
            {"b": benutzer_id},
        ).scalar_one()
        == 50
    )
    session.execute(text("DELETE FROM absender WHERE benutzer_id = :b"), {"b": benutzer_id})
    assert session.execute(text("SELECT count(*) FROM absender")).scalar_one() == 0


def test_benutzer_bleibt(session: Session) -> None:
    benutzer_id = roh_benutzer(session)
    anderer = roh_benutzer(session, "max")
    roh_absender(session, benutzer_id)
    with pytest.raises(DBAPIError) as fehler:
        session.execute(
            text("UPDATE absender SET benutzer_id = :a WHERE benutzer_id = :b"),
            {"a": anderer, "b": benutzer_id},
        )
    assert sqlstate(fehler.value) == "42501"  # insufficient_privilege


def test_ein_absender_je_benutzer(session: Session) -> None:
    benutzer_id = roh_benutzer(session)
    roh_absender(session, benutzer_id)
    with pytest.raises(DBAPIError) as fehler:
        roh_absender(session, benutzer_id)
    assert constraint_name(fehler.value) == "pk_absender"


def test_unbekannter_benutzer(session: Session) -> None:
    with pytest.raises(DBAPIError) as fehler:
        roh_absender(session, uuid.uuid4())
    assert constraint_name(fehler.value) == "fk_absender_benutzer_id_benutzer"


@pytest.mark.parametrize("laenge", [0, 28, 16385])
def test_laenge_des_inhalts(session: Session, laenge: int) -> None:
    """Mindestens Nonce, Tag und ein Byte; höchstens 16 KiB."""
    with pytest.raises(DBAPIError) as fehler:
        roh_absender(session, roh_benutzer(session), bytes(laenge))
    assert constraint_name(fehler.value) == "ck_absender_inhalt_laenge"


def test_schluesselversion(session: Session) -> None:
    with pytest.raises(DBAPIError) as fehler:
        session.execute(
            text(
                "INSERT INTO absender (benutzer_id, inhalt, schluesselversion) VALUES (:b, :i, 0)"
            ),
            {"b": roh_benutzer(session), "i": bytes(40)},
        )
    assert constraint_name(fehler.value) == "ck_absender_schluesselversion"


@pytest.fixture
def frische_datenbank(admin_url: URL) -> Iterator[Sitzungsdatenbank]:
    with neue_testdatenbank(admin_url) as datenbank:
        yield datenbank


def test_rueckweg(frische_datenbank: Sitzungsdatenbank) -> None:
    owner = erzeuge_engine(frische_datenbank.owner_url)
    try:
        leere_audit_log(owner)
        with owner.begin() as verbindung:
            command.downgrade(alembic_config(verbindung), "0014")
        assert katalog(owner, "SELECT to_regclass('public.absender') IS NULL") == [(True,)]
        migriere(frische_datenbank.owner_url)
        assert katalog(owner, "SELECT version_num FROM alembic_version") == [(HEAD,)]
    finally:
        owner.dispose()
