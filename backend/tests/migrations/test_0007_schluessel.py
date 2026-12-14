# SPDX-License-Identifier: AGPL-3.0-or-later
"""Migration 0007: Schlüsselumschläge und DEK der Sitzung (Fachkonzept 11.1).

Geprüft werden die Regeln, die nur die Datenbank durchsetzt: Rechte der Laufzeitrolle,
Prüfungen der Spalten, das Ende bestehender Sitzungen und der Rückweg. Alle Daten sind
erfunden.
"""

import uuid
from typing import Any

import pytest
from alembic import command
from sqlalchemy import URL, Engine, text
from sqlalchemy.exc import DBAPIError
from sqlalchemy.orm import Session

from app.kern.audit import handle_als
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
    sqlstate,
)

HASH = "$argon2id$v=19$m=8,t=1,p=1$c2FsdHNhbHQ$aGFzaGhhc2hoYXNo"


def katalog(engine: Engine, sql: str, **parameter: object) -> list[Any]:
    with engine.connect() as verbindung:
        return list(verbindung.execute(text(sql), parameter).all())


def roh_benutzer(sitzung: Session, *, vor_0018: bool = False) -> uuid.UUID:
    """Benutzer am API vorbei; ab Migration 0018 als Verwalter, sonst scheitert der Commit."""
    spalten = "" if vor_0018 else ", verwalter"
    werte = "" if vor_0018 else ", true"
    return sitzung.execute(
        text(
            f"INSERT INTO benutzer (haushalt_id, anmeldename, passwort_hash{spalten})"  # noqa: S608
            f" VALUES (:h, 'erika', :p{werte}) RETURNING id"
        ),
        {"h": roh_haushalt(sitzung), "p": HASH},
    ).scalar_one()


def roh_umschlag(sitzung: Session, benutzer_id: uuid.UUID, **werte: object) -> None:
    zeile: dict[str, object] = {
        "art": "passwort",
        "salz": bytes(16),
        "m": 8,
        "t": 1,
        "p": 1,
        "u": bytes(60),
        "b": None,
    }
    zeile.update(werte)
    sitzung.execute(
        text(
            "INSERT INTO schluessel_umschlag (benutzer_id, art, inhalt, salz, kdf_speicher,"
            " kdf_durchlaeufe, kdf_parallel, umschlag, umschlossen_am, bestaetigt_am)"
            " VALUES (:id, :art, 'dek', :salz, :m, :t, :p, :u, now(), :b)"
        ),
        {"id": benutzer_id, **zeile},
    )


def test_rechte_der_laufzeitrolle(owner_engine: Engine) -> None:
    """Umschläge werden nur beim Entfernen eines Benutzers gelöscht (E-19, E-52; DELETE seit
    Migration 0022); Spaltenrechte prüft der nächste Test."""
    for recht in ("SELECT", "INSERT", "UPDATE", "DELETE", "TRUNCATE", "REFERENCES", "TRIGGER"):
        zeilen = katalog(
            owner_engine,
            "SELECT has_table_privilege(:rolle, 'public.schluessel_umschlag', :recht)",
            rolle=APP_ROLE,
            recht=recht,
        )
        assert zeilen == [(recht in {"SELECT", "INSERT", "DELETE"},)], recht


@pytest.mark.parametrize(
    ("tabelle", "spalten"),
    [
        (
            "schluessel_umschlag",
            [
                ("bestaetigt_am",),
                ("inhalt",),  # Migration 0020
                ("kdf_durchlaeufe",),
                ("kdf_parallel",),
                ("kdf_speicher",),
                ("salz",),
                ("umschlag",),
                ("umschlossen_am",),
            ],
        ),
        ("sitzung", [("dek",), ("schluesselversion",), ("zuletzt_aktiv",)]),
    ],
)
def test_aendern_nur_einzelner_spalten(
    owner_engine: Engine, tabelle: str, spalten: list[tuple[str]]
) -> None:
    """Benutzer und Art eines Umschlags bleiben unverändert; den DEK einer Sitzung ersetzt seit
    Migration 0022 nur der Schlüsselwechsel (E-52)."""
    zeilen = katalog(
        owner_engine,
        "SELECT attname FROM pg_attribute WHERE attrelid = CAST(:tabelle AS regclass)"
        " AND attnum > 0 AND NOT attisdropped"
        " AND has_column_privilege(:rolle, attrelid, attnum, 'UPDATE') ORDER BY attname",
        tabelle=f"public.{tabelle}",
        rolle=APP_ROLE,
    )
    assert zeilen == spalten


@pytest.mark.parametrize(
    ("werte", "constraint"),
    [
        ({"art": "pin"}, "ck_schluessel_umschlag_art"),
        ({"salz": bytes(15)}, "ck_schluessel_umschlag_salz_laenge"),
        ({"u": bytes(59)}, "ck_schluessel_umschlag_umschlag_laenge"),
        ({"m": 7}, "ck_schluessel_umschlag_kdf_parameter"),
        ({"m": 16, "p": 4}, "ck_schluessel_umschlag_kdf_parameter"),
        ({"t": 0}, "ck_schluessel_umschlag_kdf_parameter"),
        ({"b": "2026-12-08T12:00:00Z"}, "ck_schluessel_umschlag_bestaetigt_nur_wiederherstellung"),
    ],
)
def test_pruefungen(session: Session, werte: dict[str, object], constraint: str) -> None:
    benutzer_id = roh_benutzer(session)
    with pytest.raises(DBAPIError) as fehler:
        roh_umschlag(session, benutzer_id, **werte)
    assert constraint_name(fehler.value) == constraint


def test_je_benutzer_und_art_ein_umschlag(session: Session) -> None:
    benutzer_id = roh_benutzer(session)
    roh_umschlag(session, benutzer_id)
    roh_umschlag(session, benutzer_id, art="wiederherstellung", b="2026-12-08T12:00:00Z")
    with pytest.raises(DBAPIError) as fehler:
        roh_umschlag(session, benutzer_id)
    assert constraint_name(fehler.value) == "pk_schluessel_umschlag"


def test_sitzung_braucht_ihren_dek(session: Session) -> None:
    benutzer_id = roh_benutzer(session)
    with pytest.raises(DBAPIError) as fehler:
        session.execute(
            text(
                "INSERT INTO sitzung (token_hash, benutzer_id, csrf_token, dek, schluesselversion)"
                " VALUES (:t, :b, :t, :d, 1)"
            ),
            {"t": "a" * 64, "b": benutzer_id, "d": bytes(59)},
        )
    assert constraint_name(fehler.value) == "ck_sitzung_dek_laenge"


def test_bestehende_sitzungen_enden(admin_url: URL) -> None:
    """Sitzungen aus 0006 haben keinen DEK; nach 0007 meldet sich jeder neu an."""
    with neue_testdatenbank(admin_url, migrieren=False) as datenbank:
        migriere(datenbank.owner_url, "0006")
        app = erzeuge_engine(datenbank.app_url)
        owner = erzeuge_engine(datenbank.owner_url)
        try:
            with Session(app) as sitzung:
                benutzer_id = roh_benutzer(sitzung, vor_0018=True)
                sitzung.execute(
                    text(
                        "INSERT INTO sitzung (token_hash, benutzer_id, csrf_token)"
                        " VALUES (:t, :b, :t)"
                    ),
                    {"t": "a" * 64, "b": benutzer_id},
                )
                sitzung.commit()
            migriere(datenbank.owner_url)
            assert katalog(owner, "SELECT count(*) FROM sitzung") == [(0,)]
            assert katalog(owner, "SELECT count(*) FROM benutzer") == [(1,)]
        finally:
            app.dispose()
            owner.dispose()


def test_rueckweg_ohne_umschlaege(admin_url: URL) -> None:
    with neue_testdatenbank(admin_url) as datenbank:
        owner = erzeuge_engine(datenbank.owner_url)
        try:
            leere_audit_log(owner)
            with owner.begin() as verbindung:
                command.downgrade(alembic_config(verbindung), "0006")
            assert (
                katalog(
                    owner,
                    "SELECT relname FROM pg_class WHERE relnamespace = 'public'::regnamespace"
                    " AND relname = 'schluessel_umschlag'",
                )
                == []
            )
            assert (
                katalog(
                    owner,
                    "SELECT attname FROM pg_attribute WHERE attrelid = 'public.sitzung'::regclass"
                    " AND attname = 'dek'",
                )
                == []
            )
            migriere(datenbank.owner_url)
            assert katalog(owner, "SELECT version_num FROM alembic_version") == [(HEAD,)]
        finally:
            owner.dispose()


def test_rueckweg_bricht_ab_wenn_umschlaege_existieren(admin_url: URL) -> None:
    with neue_testdatenbank(admin_url) as datenbank:
        app = erzeuge_engine(datenbank.app_url)
        owner = erzeuge_engine(datenbank.owner_url)
        try:
            with Session(app) as sitzung:
                benutzer_id = roh_benutzer(sitzung)
                handle_als(sitzung, benutzer_id)
                roh_umschlag(sitzung, benutzer_id)
                sitzung.commit()
            leere_audit_log(owner)
            with pytest.raises(DBAPIError) as fehler, owner.begin() as verbindung:
                command.downgrade(alembic_config(verbindung), "0006")
            assert sqlstate(fehler.value) == "55000"
            assert katalog(owner, "SELECT version_num FROM alembic_version") == [(HEAD,)]
        finally:
            app.dispose()
            owner.dispose()
