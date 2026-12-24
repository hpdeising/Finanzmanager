# SPDX-License-Identifier: AGPL-3.0-or-later
"""Migration 0040: Einrichtung des Chats in der Akte (Fachkonzept 4.5, 11.1; M9d, E-66).

Geprüft werden die Regeln der Tabelle ``chat_einrichtung``, die Rechte der Laufzeitrolle, der
Trigger des Audit-Logs und der Rückweg. Alle Daten sind erfunden; der Schlüssel ist hier nur eine
Bytefolge.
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
    alembic_config,
    constraint_name,
    migriere,
    neue_testdatenbank,
    person,
    roh_haushalt,
    sqlstate,
)
from tests.migrations.test_0008_dokumente import RECHTE, katalog


def einrichtung(sitzung: Session, benutzer_id: uuid.UUID, **angaben: Any) -> None:
    werte: dict[str, Any] = {
        "anbieter": "anthropic",
        "adresse": None,
        "schluessel": bytes(40),
        "schluesselversion": 1,
        "modell": None,
        "denkaufwand": None,
        "antwort_hoechstens": None,
        **angaben,
    }
    sitzung.execute(
        text(
            "INSERT INTO chat_einrichtung (benutzer_id, anbieter, adresse, schluessel,"
            " schluesselversion, modell, denkaufwand, antwort_hoechstens)"
            " VALUES (:b, :anbieter, :adresse, :schluessel, :schluesselversion, :modell,"
            " :denkaufwand, :antwort_hoechstens)"
        ),
        {"b": benutzer_id, **werte},
    )


@pytest.fixture
def sitzung(owner_engine: Engine) -> Iterator[Session]:
    with Session(owner_engine) as sitzung:
        yield sitzung
        sitzung.rollback()


@pytest.fixture
def benutzer(sitzung: Session) -> uuid.UUID:
    return person(sitzung, roh_haushalt(sitzung))


@pytest.mark.parametrize(
    "angaben",
    [
        {},
        {"modell": "modell-x", "denkaufwand": "high", "antwort_hoechstens": 1000},
        {"anbieter": "anderer", "adresse": "http://ki.example/v1", "schluessel": None},
        {"anbieter": "anderer", "adresse": "https://ki.example/v1"},
    ],
)
def test_erlaubt(sitzung: Session, benutzer: uuid.UUID, angaben: dict[str, Any]) -> None:
    einrichtung(sitzung, benutzer, **angaben)


@pytest.mark.parametrize(
    ("angaben", "regel"),
    [
        ({"anbieter": "sonstwer"}, "ck_chat_einrichtung_anbieter"),
        ({"adresse": "https://ki.example"}, "ck_chat_einrichtung_adresse"),
        ({"anbieter": "anderer"}, "ck_chat_einrichtung_adresse"),
        (
            {"anbieter": "anderer", "adresse": "h" * 501},
            "ck_chat_einrichtung_adresse_laenge",
        ),
        ({"schluessel": None}, "ck_chat_einrichtung_schluessel"),
        ({"schluessel": bytes(28)}, "ck_chat_einrichtung_schluessel_laenge"),
        ({"schluessel": bytes(4029)}, "ck_chat_einrichtung_schluessel_laenge"),
        ({"schluesselversion": 0}, "ck_chat_einrichtung_schluesselversion"),
        ({"modell": ""}, "ck_chat_einrichtung_modell_laenge"),
        ({"modell": "m", "denkaufwand": "h" * 51}, "ck_chat_einrichtung_denkaufwand_laenge"),
        ({"denkaufwand": "high"}, "ck_chat_einrichtung_nur_mit_modell"),
        ({"modell": "m", "antwort_hoechstens": 0}, "ck_chat_einrichtung_antwort_hoechstens"),
    ],
)
def test_regeln(sitzung: Session, benutzer: uuid.UUID, angaben: dict[str, Any], regel: str) -> None:
    with pytest.raises(DBAPIError) as fehler:
        einrichtung(sitzung, benutzer, **angaben)
    assert constraint_name(fehler.value) == regel


def test_hoechstens_eine_je_benutzer(sitzung: Session, benutzer: uuid.UUID) -> None:
    einrichtung(sitzung, benutzer)
    with pytest.raises(DBAPIError) as fehler:
        einrichtung(sitzung, benutzer)
    assert constraint_name(fehler.value) == "pk_chat_einrichtung"


def test_rechte_der_laufzeitrolle(owner_engine: Engine) -> None:
    for recht in RECHTE:
        zeilen = katalog(
            owner_engine,
            "SELECT has_table_privilege(:rolle, 'public.chat_einrichtung', :recht)",
            rolle=APP_ROLE,
            recht=recht,
        )
        assert zeilen == [(recht in {"SELECT", "INSERT", "DELETE"},)], recht
    spalten = katalog(
        owner_engine,
        "SELECT column_name FROM information_schema.column_privileges"
        " WHERE table_name = 'chat_einrichtung' AND grantee = :rolle"
        " AND privilege_type = 'UPDATE' ORDER BY column_name",
        rolle=APP_ROLE,
    )
    assert [s for (s,) in spalten] == [
        "adresse",
        "anbieter",
        "antwort_hoechstens",
        "denkaufwand",
        "geaendert_am",
        "modell",
        "schluessel",
        "schluesselversion",
    ]


def test_trigger(owner_engine: Engine) -> None:
    """Anlegen, ändern und löschen; der Trigger feuert immer."""
    assert katalog(
        owner_engine,
        "SELECT tgname, tgenabled, tgtype & 28 FROM pg_trigger"
        " WHERE tgrelid = CAST('public.chat_einrichtung' AS regclass) AND NOT tgisinternal",
    ) == [("audit_log", "A", 28)]


def _rueckweg(owner: Engine) -> None:
    with owner.begin() as verbindung:
        command.downgrade(alembic_config(verbindung), "0039")


def test_rueckweg_ohne_einrichtung(admin_url: URL) -> None:
    with neue_testdatenbank(admin_url) as datenbank:
        owner = erzeuge_engine(datenbank.owner_url)
        try:
            _rueckweg(owner)
            assert katalog(owner, "SELECT to_regclass('public.chat_einrichtung') IS NULL") == [
                (True,)
            ]
            migriere(datenbank.owner_url)
            assert katalog(owner, "SELECT version_num FROM alembic_version") == [(HEAD,)]
        finally:
            owner.dispose()


def test_rueckweg_bricht_ab_solange_eine_einrichtung_besteht(admin_url: URL) -> None:
    with neue_testdatenbank(admin_url) as datenbank:
        owner = erzeuge_engine(datenbank.owner_url)
        try:
            with Session(owner) as sitzung:
                einrichtung(sitzung, person(sitzung, roh_haushalt(sitzung)))
                sitzung.commit()
            with pytest.raises(DBAPIError) as fehler:
                _rueckweg(owner)
            assert sqlstate(fehler.value) == "55000"
            assert katalog(owner, "SELECT version_num FROM alembic_version") == [(HEAD,)]
        finally:
            owner.dispose()
