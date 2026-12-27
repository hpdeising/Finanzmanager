# SPDX-License-Identifier: AGPL-3.0-or-later
"""Migrationen: Tabellen, Trigger, Rechte und Rückweg (Fachkonzept 4.4, 11.1).

Alembic vergleicht Trigger, Funktionen und Rechte nicht. Deshalb prüfen die Tests den
Katalog von PostgreSQL direkt, und zwar den Stand nach ``alembic upgrade head`` (0001 und
0002). Was nur 0002 betrifft, prüft test_0002_kontosperre.py. Tests, die migrieren oder
zurückmigrieren, bekommen eine eigene, frische Datenbank.
"""

from typing import Any

import pytest
from alembic import command
from alembic.autogenerate import compare_metadata
from alembic.config import Config
from alembic.migration import MigrationContext
from sqlalchemy import URL, Engine, text
from sqlalchemy.exc import DBAPIError
from sqlalchemy.orm import Session

from app.kern.db import Basis, erzeuge_engine
from app.kern.db.bootstrap import APP_ROLE, MIGRATION_URL_VARIABLE
from tests.datenbank import (
    BACKEND,
    HEAD,
    alembic_config,
    leere_audit_log,
    migriere,
    neue_testdatenbank,
    person,
    roh_buchung,
    roh_haushalt,
    roh_konto,
    roh_postings,
    sqlstate,
)

TABELLEN = ("haushalt", "konto", "buchung", "posting", "konto_sperre")

TRIGGER = {
    ("buchung", "buchung_pruefen"),
    ("buchung", "buchung_vor_insert"),
    ("buchung", "buchung_erfasst_von"),  # Migration 0006
    ("buchung", "buchung_unveraenderlich"),
    ("posting", "posting_pruefen"),
    ("posting", "posting_vor_insert"),
    ("posting", "posting_waehrung"),  # Migration 0056
    ("posting", "posting_unveraenderlich"),
    ("konto", "konto_vor_update"),
    ("konto_sperre", "konto_sperre_vor_insert"),
    ("konto_sperre", "konto_sperre_unveraenderlich"),
    ("haushalt", "audit_log"),  # Migration 0019
}

FUNKTIONEN = {
    "ledger_pruefe_buchung",
    "ledger_pruefe_waehrung",  # Migration 0056
    "ledger_buchung_vor_insert",
    "ledger_buchung_erfasst_von",  # Migration 0006
    "ledger_posting_vor_insert",
    "ledger_unveraenderlich",
    "ledger_konto_vor_update",
    "ledger_konto_sperrschluessel",
    "ledger_halte_konto",
    "ledger_konto_sperre_vor_insert",
    "ledger_konto_sperre_unveraenderlich",
}

CONSTRAINTS = {
    "pk_haushalt",
    "ck_haushalt_betriebsart",
    "ck_haushalt_bundesland",  # Migration 0003
    "pk_konto",
    "fk_konto_haushalt_id_haushalt",
    "ck_konto_kontoart",
    "ck_konto_rolle_format",
    "ck_konto_waehrung",
    "pk_buchung",
    "fk_buchung_haushalt_id_haushalt",
    "fk_buchung_storno_von_buchung",
    "uq_buchung_storno_von",
    "ck_buchung_art_format",
    "ck_buchung_storno_art",
    "ck_buchung_storno_nicht_selbst",
    "ck_buchung_buchungsdatum_nicht_vor_wertstellung",
    "pk_posting",
    "fk_buchung_erfasst_von_benutzer",  # Migration 0006
    "fk_posting_buchung_id_buchung",
    "fk_posting_konto_id_konto",
    "ck_posting_betrag_ungleich_null",
    "pk_konto_sperre",
    "fk_konto_sperre_konto_id_konto",
}


def katalog(engine: Engine, sql: str, **parameter: object) -> list[Any]:
    with engine.connect() as verbindung:
        return list(verbindung.execute(text(sql), parameter).all())


def test_stand_ist_head(owner_engine: Engine) -> None:
    assert katalog(owner_engine, "SELECT version_num FROM alembic_version") == [(HEAD,)]


@pytest.mark.filterwarnings("ignore:Did not recognize type 'xid8':sqlalchemy.exc.SAWarning")
def test_modelle_und_migration_stimmen_ueberein(owner_engine: Engine) -> None:
    """Spalten, Typen, Defaults, Indizes, Fremdschlüssel und Namen der CHECKs.

    SQLAlchemy kennt den Typ xid8 beim Auslesen nicht und Alembic vergleicht ihn dann nicht;
    test_erfasst_txid prüft ihn deshalb im Katalog.
    """
    with owner_engine.connect() as verbindung:
        kontext = MigrationContext.configure(
            verbindung,
            opts={
                "compare_type": True,
                "compare_server_default": True,
                "autogenerate_plugins": [
                    "alembic.autogenerate.*",
                    "alembic.autogenerate.checkconstraint_byname",
                ],
            },
        )
        unterschiede = compare_metadata(kontext, Basis.metadata)
    assert unterschiede == []


def test_erfasst_txid(owner_engine: Engine) -> None:
    """Transaktionsnummer der Buchung (Fachkonzept 4.4): xid8, Pflichtfeld, ohne Default."""
    zeilen = katalog(
        owner_engine,
        "SELECT format_type(a.atttypid, a.atttypmod), a.attnotnull, a.atthasdef"
        " FROM pg_attribute AS a"
        " WHERE a.attrelid = 'public.buchung'::regclass AND a.attname = 'erfasst_txid'",
    )
    assert zeilen == [("xid8", True, False)]


def test_trigger_sind_angelegt_und_immer_aktiv(owner_engine: Engine) -> None:
    """tgenabled = 'A': Die Trigger feuern auch bei session_replication_role = replica."""
    zeilen = katalog(
        owner_engine,
        "SELECT c.relname, t.tgname, t.tgenabled FROM pg_trigger AS t"
        " JOIN pg_class AS c ON c.oid = t.tgrelid"
        " WHERE NOT t.tgisinternal AND c.relnamespace = 'public'::regnamespace"
        " AND c.relname = ANY(:tabellen)",
        tabellen=list(TABELLEN),
    )
    assert {(tabelle, name) for tabelle, name, _ in zeilen} == TRIGGER
    assert {aktiv for _, _, aktiv in zeilen} == {"A"}


@pytest.mark.parametrize("name", ["buchung_pruefen", "posting_pruefen"])
def test_pruefungen_sind_zurueckgestellt(owner_engine: Engine, name: str) -> None:
    zeilen = katalog(
        owner_engine,
        "SELECT tgdeferrable, tginitdeferred FROM pg_trigger"
        " WHERE tgname = :name AND tgconstraint <> 0",
        name=name,
    )
    assert zeilen == [(True, True)]


def test_constraint_namen(owner_engine: Engine) -> None:
    """Benannte CHECK-, Schlüssel- und Fremdschlüssel-Constraints.

    Ab PostgreSQL 18 stehen auch NOT-NULL-Constraints in ``pg_constraint`` (``contype = 'n'``);
    sie heißen automatisch ``<tabelle>_<spalte>_not_null`` und zählen hier nicht mit.
    """
    zeilen = katalog(
        owner_engine,
        "SELECT conname FROM pg_constraint"
        " WHERE conrelid IN ('public.haushalt'::regclass, 'public.konto'::regclass,"
        " 'public.buchung'::regclass, 'public.posting'::regclass,"
        " 'public.konto_sperre'::regclass) AND contype NOT IN ('t', 'n')",
    )
    assert {name for (name,) in zeilen} == CONSTRAINTS


def test_funktionen_mit_festem_suchpfad(owner_engine: Engine) -> None:
    """Fester search_path: keine gleichnamige temporäre Tabelle schiebt sich davor."""
    zeilen = katalog(
        owner_engine,
        "SELECT proname, proconfig FROM pg_proc"
        " WHERE pronamespace = 'public'::regnamespace AND proname LIKE 'ledger\\_%'",
    )
    assert {name for name, _ in zeilen} == FUNKTIONEN
    for name, konfiguration in zeilen:
        assert konfiguration == ["search_path=pg_catalog, pg_temp"], name


@pytest.mark.parametrize("tabelle", TABELLEN)
@pytest.mark.parametrize(
    ("recht", "erwartet"),
    [
        ("SELECT", True),
        ("INSERT", True),
        ("UPDATE", False),
        ("DELETE", False),
        ("TRUNCATE", False),
        ("REFERENCES", False),
        ("TRIGGER", False),
    ],
)
def test_rechte_der_laufzeitrolle(
    owner_engine: Engine, tabelle: str, recht: str, erwartet: bool
) -> None:
    """Nur lesen und einfügen (E-19), auch nicht über PUBLIC oder einzelne Spalten.

    Ausnahmen: seit Migration 0012 ein ungebuchtes Konto löschen (E-45), seit Migration 0021
    die Betriebsart des Haushalts ändern (E-53).
    """
    sql = (
        "SELECT has_any_column_privilege(:rolle, :tabelle, :recht)"
        if recht in {"SELECT", "INSERT", "UPDATE", "REFERENCES"}
        else "SELECT has_table_privilege(:rolle, :tabelle, :recht)"
    )
    if (tabelle, recht) == ("konto", "DELETE"):
        # Seit Migration 0012 löscht sie ein Konto ohne Postings und Sperre (E-45); auf ein
        # gebuchtes verweisen Fremdschlüssel, die sie nicht abschalten kann.
        erwartet = True
    if (tabelle, recht) == ("haushalt", "UPDATE"):
        # Seit Migration 0021 ändert sie die Betriebsart, und nur sie (E-53); siehe
        # tests/migrations/test_0021_einladung.py.
        erwartet = True
    zeilen = katalog(owner_engine, sql, rolle=APP_ROLE, tabelle=f"public.{tabelle}", recht=recht)
    assert zeilen == [(erwartet,)]


def test_rueckweg_und_erneuter_aufbau(admin_url: URL) -> None:
    with neue_testdatenbank(admin_url) as datenbank:
        engine = erzeuge_engine(datenbank.owner_url)
        try:
            leere_audit_log(engine)
            with engine.begin() as verbindung:
                command.downgrade(alembic_config(verbindung), "base")
            uebrig = katalog(
                engine,
                "SELECT relname FROM pg_class WHERE relnamespace = 'public'::regnamespace"
                " AND relkind = 'r' UNION ALL SELECT proname FROM pg_proc"
                " WHERE pronamespace = 'public'::regnamespace",
            )
            assert {name for (name,) in uebrig} == {"alembic_version"}
            migriere(datenbank.owner_url)
            assert katalog(engine, "SELECT version_num FROM alembic_version") == [(HEAD,)]
        finally:
            engine.dispose()


def test_rueckweg_bricht_ab_wenn_buchungen_existieren(admin_url: URL) -> None:
    """DROP TABLE ist weder DELETE noch TRUNCATE; deshalb schützt der Rückweg selbst."""
    with neue_testdatenbank(admin_url) as datenbank:
        app = erzeuge_engine(datenbank.app_url)
        owner = erzeuge_engine(datenbank.owner_url)
        try:
            with Session(app) as sitzung:
                haushalt_id = roh_haushalt(sitzung)
                person(sitzung, haushalt_id)
                konto_a, konto_b = roh_konto(sitzung, haushalt_id), roh_konto(sitzung, haushalt_id)
                buchung_id = roh_buchung(sitzung, haushalt_id)
                roh_postings(sitzung, buchung_id, [(konto_a, "1"), (konto_b, "-1")])
                sitzung.commit()
            leere_audit_log(owner)
            with pytest.raises(DBAPIError) as fehler, owner.begin() as verbindung:
                command.downgrade(alembic_config(verbindung), "base")
            assert sqlstate(fehler.value) == "55000"
            assert katalog(owner, "SELECT count(*) FROM buchung") == [(1,)]
        finally:
            app.dispose()
            owner.dispose()


def test_uebergebene_verbindung_hat_vorrang(
    admin_url: URL, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Tests treffen nie die Datenbank aus der Umgebung."""
    monkeypatch.setenv(MIGRATION_URL_VARIABLE, "postgresql+psycopg://niemand@127.0.0.1:1/keine")
    with neue_testdatenbank(admin_url, migrieren=False) as datenbank:
        migriere(datenbank.owner_url)
        engine = erzeuge_engine(datenbank.owner_url)
        try:
            assert katalog(engine, "SELECT version_num FROM alembic_version") == [(HEAD,)]
        finally:
            engine.dispose()


def test_offline_migrationen_sind_nicht_vorgesehen() -> None:
    with pytest.raises(RuntimeError, match="Offline"):
        command.upgrade(Config(BACKEND / "alembic.ini"), "head", sql=True)
