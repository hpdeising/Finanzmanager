# SPDX-License-Identifier: AGPL-3.0-or-later
"""Migration 0017: Sperre der Anmeldung je Gerät (Fachkonzept 11.1, E-19).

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
)

RECHTE = ("SELECT", "INSERT", "UPDATE", "DELETE", "TRUNCATE", "REFERENCES", "TRIGGER")
HMAC = "0123456789abcdef" * 4


def katalog(engine: Engine, sql: str, **parameter: object) -> list[Any]:
    with engine.connect() as verbindung:
        return list(verbindung.execute(text(sql), parameter).all())


def roh_benutzer(session: Session) -> uuid.UUID:
    benutzer_id = uuid.uuid4()
    session.execute(
        text(
            "INSERT INTO benutzer (id, haushalt_id, anmeldename, passwort_hash, verwalter)"
            " VALUES (:id, :h, 'erika', '$argon2id$attrappe', true)"
        ),
        {"id": benutzer_id, "h": roh_haushalt(session)},
    )
    return benutzer_id


@pytest.mark.parametrize(
    ("tabelle", "erlaubt"),
    [
        ("geraetesperre", {"SELECT", "INSERT", "DELETE"}),
        ("fehlversuch", {"SELECT", "INSERT", "DELETE"}),
    ],
)
def test_rechte_der_laufzeitrolle(owner_engine: Engine, tabelle: str, erlaubt: set[str]) -> None:
    for recht in RECHTE:
        zeilen = katalog(
            owner_engine,
            "SELECT has_table_privilege(:rolle, CAST(:tabelle AS regclass), :recht)",
            rolle=APP_ROLE,
            tabelle=f"public.{tabelle}",
            recht=recht,
        )
        assert zeilen == [(recht in erlaubt,)], (tabelle, recht)


@pytest.mark.parametrize(
    ("tabelle", "spalten"),
    [
        ("geraetesperre", [("fehlversuche",), ("gesperrt_bis",)]),
        ("fehlversuch", []),
        # behalten_am kommt mit Migration 0024.
        (
            "benutzer",
            [
                ("behalten_am",),
                ("deaktiviert_am",),
                ("heimnetz_gesperrt_bis",),
                ("passwort_hash",),
                ("verwalter",),
            ],
        ),
    ],
)
def test_aendern_nur_einzelner_spalten(
    owner_engine: Engine, tabelle: str, spalten: list[tuple[str]]
) -> None:
    zeilen = katalog(
        owner_engine,
        "SELECT attname FROM pg_attribute WHERE attrelid = CAST(:tabelle AS regclass)"
        " AND attnum > 0 AND NOT attisdropped"
        " AND has_column_privilege(:rolle, attrelid, attnum, 'UPDATE') ORDER BY attname",
        tabelle=f"public.{tabelle}",
        rolle=APP_ROLE,
    )
    assert zeilen == spalten


def test_alte_spalten_am_benutzer_entfallen(owner_engine: Engine) -> None:
    zeilen = katalog(
        owner_engine,
        "SELECT attname FROM pg_attribute WHERE attrelid = 'public.benutzer'::regclass"
        " AND attname IN ('fehlversuche', 'gesperrt_bis') AND NOT attisdropped",
    )
    assert zeilen == []


@pytest.mark.parametrize("geraet", [HMAC, "lokal"])
def test_geraet_als_hmac_oder_lokal(session: Session, geraet: str) -> None:
    session.execute(
        text("INSERT INTO geraetesperre (benutzer_id, geraet) VALUES (:b, :g)"),
        {"b": roh_benutzer(session), "g": geraet},
    )


@pytest.mark.parametrize(
    ("geraet", "fehlversuche", "constraint"),
    [
        ("192.0.2.10", 0, "ck_geraetesperre_geraet_format"),
        (HMAC.upper(), 0, "ck_geraetesperre_geraet_format"),
        (HMAC[:-1], 0, "ck_geraetesperre_geraet_format"),
        ("LOKAL", 0, "ck_geraetesperre_geraet_format"),
        (HMAC, -1, "ck_geraetesperre_fehlversuche_nicht_negativ"),
    ],
)
def test_pruefungen(session: Session, geraet: str, fehlversuche: int, constraint: str) -> None:
    with pytest.raises(DBAPIError) as fehler:
        session.execute(
            text(
                "INSERT INTO geraetesperre (benutzer_id, geraet, fehlversuche) VALUES (:b, :g, :f)"
            ),
            {"b": roh_benutzer(session), "g": geraet, "f": fehlversuche},
        )
    assert constraint_name(fehler.value) == constraint


@pytest.fixture
def frische_datenbank(admin_url: URL) -> Iterator[Sitzungsdatenbank]:
    with neue_testdatenbank(admin_url) as datenbank:
        yield datenbank


def test_rueckweg(frische_datenbank: Sitzungsdatenbank) -> None:
    owner = erzeuge_engine(frische_datenbank.owner_url)
    try:
        leere_audit_log(owner)
        with owner.begin() as verbindung:
            command.downgrade(alembic_config(verbindung), "0016")
        assert katalog(
            owner,
            "SELECT to_regclass('public.geraetesperre') IS NULL"
            " AND to_regclass('public.fehlversuch') IS NULL",
        ) == [(True,)]
        spalten = katalog(
            owner,
            "SELECT attname FROM pg_attribute WHERE attrelid = 'public.benutzer'::regclass"
            " AND attname IN ('fehlversuche', 'gesperrt_bis', 'heimnetz_gesperrt_bis')"
            " AND NOT attisdropped ORDER BY attname",
        )
        assert spalten == [("fehlversuche",), ("gesperrt_bis",)]
        migriere(frische_datenbank.owner_url)
        assert katalog(owner, "SELECT version_num FROM alembic_version") == [(HEAD,)]
    finally:
        owner.dispose()
