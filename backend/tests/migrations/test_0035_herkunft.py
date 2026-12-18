# SPDX-License-Identifier: AGPL-3.0-or-later
"""Migration 0035: Herkunftsschlüssel der Übernahme (Fachkonzept Kap. 4.5, 8; E-63).

Geprüft werden die Regeln der Tabelle ``herkunft``, ein Schlüssel je Haushalt und Art, die
Rechte der Laufzeitrolle (nur anhängend) und der Rückweg; das Audit-Log prüft
``test_0019_audit_log``. Alle Daten sind erfunden.
"""

import uuid
from collections.abc import Iterator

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
    migriere,
    neue_testdatenbank,
    roh_haushalt,
    sqlstate,
)
from tests.migrations.test_0008_dokumente import RECHTE, katalog


def herkunft(
    sitzung: Session, haushalt: uuid.UUID, *, art: str = "akte", schluessel: str = "A-001"
) -> uuid.UUID:
    """Herkunftsschlüssel roh einfügen."""
    return sitzung.execute(
        text(
            "INSERT INTO herkunft (haushalt_id, art, schluessel, ziel)"
            " VALUES (:h, :art, :schluessel, :ziel) RETURNING id"
        ),
        {"h": haushalt, "art": art, "schluessel": schluessel, "ziel": uuid.uuid4()},
    ).scalar_one()


@pytest.fixture
def sitzung(owner_engine: Engine) -> Iterator[Session]:
    with Session(owner_engine) as sitzung:
        yield sitzung
        sitzung.rollback()


@pytest.fixture
def haushalt(sitzung: Session) -> uuid.UUID:
    return roh_haushalt(sitzung)


def test_ein_schluessel_je_haushalt_und_art(sitzung: Session, haushalt: uuid.UUID) -> None:
    herkunft(sitzung, haushalt, art="glaeubiger", schluessel="X_1")
    herkunft(sitzung, haushalt, art="vertreter", schluessel="X_1")
    herkunft(sitzung, haushalt, art="akte", schluessel="X_1")
    herkunft(sitzung, roh_haushalt(sitzung), art="akte", schluessel="X_1")
    with pytest.raises(DBAPIError) as fehler:
        herkunft(sitzung, haushalt, art="akte", schluessel="X_1")
    assert sqlstate(fehler.value) == "23505"
    assert constraint_name(fehler.value) == "uq_herkunft_haushalt_id"


@pytest.mark.parametrize(
    ("art", "schluessel", "regel"),
    [
        ("liquiditaet", "A-001", "ck_herkunft_art"),
        ("akte", "", "ck_herkunft_schluessel"),
        ("akte", "A 001", "ck_herkunft_schluessel"),
        ("akte", "A" * 65, "ck_herkunft_schluessel"),
        ("akte", "Ä-001", "ck_herkunft_schluessel"),
        ("akte", "A-001\n", "ck_herkunft_schluessel"),
    ],
    ids=["art", "leer", "leerzeichen", "zu-lang", "umlaut", "zeilenende"],
)
def test_regeln(
    sitzung: Session, haushalt: uuid.UUID, art: str, schluessel: str, regel: str
) -> None:
    with pytest.raises(DBAPIError) as fehler:
        herkunft(sitzung, haushalt, art=art, schluessel=schluessel)
    assert sqlstate(fehler.value) == "23514"
    assert constraint_name(fehler.value) == regel


def test_laengster_schluessel(sitzung: Session, haushalt: uuid.UUID) -> None:
    herkunft(sitzung, haushalt, schluessel="a" * 64)


def test_nur_anhaengend(owner_engine: Engine) -> None:
    """Die Laufzeitrolle liest und legt an; ändern und löschen kann sie nichts (Kap. 4.5)."""
    erlaubt = {"SELECT", "INSERT"}
    for recht in RECHTE:
        zeilen = katalog(
            owner_engine,
            "SELECT has_table_privilege(:rolle, 'public.herkunft', :recht)",
            rolle=APP_ROLE,
            recht=recht,
        )
        assert zeilen == [(recht in erlaubt,)], recht
    spalten = katalog(
        owner_engine,
        "SELECT attname FROM pg_attribute WHERE attrelid = 'public.herkunft'::regclass"
        " AND attnum > 0 AND NOT attisdropped"
        " AND has_column_privilege(:rolle, attrelid, attnum, 'UPDATE')",
        rolle=APP_ROLE,
    )
    assert spalten == []


def _rueckweg(owner: Engine) -> None:
    with owner.begin() as verbindung:
        command.downgrade(alembic_config(verbindung), "0034")


def test_rueckweg_ohne_schluessel(admin_url: URL) -> None:
    with neue_testdatenbank(admin_url) as datenbank:
        owner = erzeuge_engine(datenbank.owner_url)
        try:
            _rueckweg(owner)
            assert katalog(
                owner,
                "SELECT count(*) FROM information_schema.tables WHERE table_name = 'herkunft'",
            ) == [(0,)]
            migriere(datenbank.owner_url)
            assert katalog(owner, "SELECT version_num FROM alembic_version") == [(HEAD,)]
        finally:
            owner.dispose()


def test_rueckweg_bricht_ab_solange_ein_schluessel_besteht(admin_url: URL) -> None:
    with neue_testdatenbank(admin_url) as datenbank:
        owner = erzeuge_engine(datenbank.owner_url)
        try:
            with Session(owner) as sitzung:
                herkunft(sitzung, roh_haushalt(sitzung))
                sitzung.commit()
            with pytest.raises(DBAPIError) as fehler:
                _rueckweg(owner)
            assert sqlstate(fehler.value) == "55000"
            assert katalog(owner, "SELECT version_num FROM alembic_version") == [(HEAD,)]
        finally:
            owner.dispose()
