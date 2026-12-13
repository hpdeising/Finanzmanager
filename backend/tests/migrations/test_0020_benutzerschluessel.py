# SPDX-License-Identifier: AGPL-3.0-or-later
"""Migration 0020: Schlüsselpaar je Benutzer und Umschlag des DEK (Fachkonzept 4.5, E-51, E-56).

Geprüft werden die Rechte der Laufzeitrolle, die Prüfungen, die Einträge im Audit-Log, der
Inhalt bestehender Umschläge nach dem Update und der Rückweg. Alle Daten sind erfunden.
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
    migriere,
    neue_testdatenbank,
    pruefe_aufgeschobene,
    roh_haushalt,
    sqlstate,
)

RECHTE = ("SELECT", "INSERT", "UPDATE", "DELETE", "TRUNCATE", "REFERENCES", "TRIGGER")
HASH = "$argon2id$v=19$m=8,t=1,p=1$c2FsdHNhbHQ$aGFzaGhhc2hoYXNo"


def katalog(engine: Engine, sql: str, **parameter: object) -> list[Any]:
    with engine.connect() as verbindung:
        return list(verbindung.execute(text(sql), parameter).all())


def roh_benutzer(sitzung: Session) -> uuid.UUID:
    benutzer_id = sitzung.execute(
        text(
            "INSERT INTO benutzer (haushalt_id, anmeldename, passwort_hash, verwalter)"
            " VALUES (:h, 'erika', :p, true) RETURNING id"
        ),
        {"h": roh_haushalt(sitzung), "p": HASH},
    ).scalar_one()
    handle_als(sitzung, benutzer_id)
    return benutzer_id


def roh_schluessel(
    sitzung: Session, benutzer_id: uuid.UUID, oeffentlich: bytes = bytes(32)
) -> None:
    sitzung.execute(
        text("INSERT INTO benutzerschluessel (benutzer_id, oeffentlich) VALUES (:b, :o)"),
        {"b": benutzer_id, "o": oeffentlich},
    )


def roh_dek_umschlag(
    sitzung: Session, benutzer_id: uuid.UUID, version: int = 1, umschlag: bytes = bytes(80)
) -> None:
    sitzung.execute(
        text(
            "INSERT INTO dek_umschlag (benutzer_id, schluesselversion, umschlag)"
            " VALUES (:b, :v, :u)"
        ),
        {"b": benutzer_id, "v": version, "u": umschlag},
    )


def roh_umschlag(sitzung: Session, benutzer_id: uuid.UUID, inhalt: str | None) -> None:
    """Passwort-Umschlag; ohne ``inhalt`` wie vor Migration 0020."""
    spalte, wert = ("", "") if inhalt is None else (", inhalt", ", :inhalt")
    sitzung.execute(
        text(
            "INSERT INTO schluessel_umschlag (benutzer_id, art, salz, kdf_speicher,"  # noqa: S608
            f" kdf_durchlaeufe, kdf_parallel, umschlag, umschlossen_am{spalte})"
            f" VALUES (:b, 'passwort', :s, 8, 1, 1, :u, now(){wert})"
        ),
        {"b": benutzer_id, "s": bytes(16), "u": bytes(60), "inhalt": inhalt},
    )


# --- Rechte --------------------------------------------------------------------------------------


@pytest.mark.parametrize("tabelle", ["benutzerschluessel", "dek_umschlag"])
def test_rechte_der_laufzeitrolle(owner_engine: Engine, tabelle: str) -> None:
    """Lesen, anlegen, löschen (Entfernen, Schlüsselwechsel), nie ändern (E-19, E-52)."""
    rechte = {
        recht
        for recht in RECHTE
        if katalog(
            owner_engine,
            "SELECT has_table_privilege(:rolle, :tabelle, :recht)",
            rolle=APP_ROLE,
            tabelle=f"public.{tabelle}",
            recht=recht,
        )[0][0]
    }
    assert rechte == {"SELECT", "INSERT", "DELETE"}
    spalten = katalog(
        owner_engine,
        "SELECT attname FROM pg_attribute WHERE attrelid = CAST(:t AS regclass)"
        " AND attnum > 0 AND NOT attisdropped"
        " AND has_column_privilege(:rolle, attrelid, attnum, 'UPDATE')",
        t=f"public.{tabelle}",
        rolle=APP_ROLE,
    )
    assert spalten == []


def test_inhalt_des_umschlags_aenderbar(owner_engine: Engine) -> None:
    assert katalog(
        owner_engine,
        "SELECT has_column_privilege(:rolle, 'public.schluessel_umschlag', 'inhalt', 'UPDATE')",
        rolle=APP_ROLE,
    ) == [(True,)]


def test_laufzeitrolle_aendert_den_schluessel_nicht(session: Session) -> None:
    benutzer_id = roh_benutzer(session)
    roh_schluessel(session, benutzer_id)
    with pytest.raises(DBAPIError) as fehler:
        session.execute(text("UPDATE benutzerschluessel SET oeffentlich = :o"), {"o": bytes(32)})
    assert sqlstate(fehler.value) == "42501"


# --- Prüfungen -----------------------------------------------------------------------------------


@pytest.mark.parametrize("laenge", [0, 31, 33, 65])
def test_oeffentlicher_schluessel_hat_32_byte(session: Session, laenge: int) -> None:
    benutzer_id = roh_benutzer(session)
    with pytest.raises(DBAPIError) as fehler:
        roh_schluessel(session, benutzer_id, bytes(laenge))
    assert constraint_name(fehler.value) == "ck_benutzerschluessel_oeffentlich_laenge"


@pytest.mark.parametrize(
    ("version", "laenge", "constraint"),
    [
        (0, 80, "ck_dek_umschlag_schluesselversion_positiv"),
        (-1, 80, "ck_dek_umschlag_schluesselversion_positiv"),
        (1, 60, "ck_dek_umschlag_umschlag_laenge"),
        (1, 81, "ck_dek_umschlag_umschlag_laenge"),
    ],
)
def test_pruefungen_des_dek_umschlags(
    session: Session, version: int, laenge: int, constraint: str
) -> None:
    benutzer_id = roh_benutzer(session)
    roh_schluessel(session, benutzer_id)
    with pytest.raises(DBAPIError) as fehler:
        roh_dek_umschlag(session, benutzer_id, version, bytes(laenge))
    assert constraint_name(fehler.value) == constraint


def test_dek_umschlag_braucht_ein_schluesselpaar(session: Session) -> None:
    benutzer_id = roh_benutzer(session)
    with pytest.raises(DBAPIError) as fehler:
        roh_dek_umschlag(session, benutzer_id)
    assert constraint_name(fehler.value) == "fk_dek_umschlag_benutzer_id_benutzerschluessel"


def test_ein_umschlag_je_benutzer_und_version(session: Session) -> None:
    benutzer_id = roh_benutzer(session)
    roh_schluessel(session, benutzer_id)
    roh_dek_umschlag(session, benutzer_id, 1)
    roh_dek_umschlag(session, benutzer_id, 2)
    with pytest.raises(DBAPIError) as fehler:
        roh_dek_umschlag(session, benutzer_id, 2)
    assert constraint_name(fehler.value) == "pk_dek_umschlag"


def test_ein_schluesselpaar_je_benutzer(session: Session) -> None:
    benutzer_id = roh_benutzer(session)
    roh_schluessel(session, benutzer_id)
    with pytest.raises(DBAPIError) as fehler:
        roh_schluessel(session, benutzer_id)
    assert constraint_name(fehler.value) == "pk_benutzerschluessel"


@pytest.mark.parametrize("inhalt", ["", "DEK", "oeffentlich"])
def test_inhalt_des_umschlags_ist_bekannt(session: Session, inhalt: str) -> None:
    benutzer_id = roh_benutzer(session)
    with pytest.raises(DBAPIError) as fehler:
        roh_umschlag(session, benutzer_id, inhalt)
    assert constraint_name(fehler.value) == "ck_schluessel_umschlag_inhalt"


def test_neuer_umschlag_nennt_seinen_inhalt(session: Session) -> None:
    """Nach der Migration gibt es keine Voreinstellung mehr; ``dek`` gilt nur für den Bestand."""
    benutzer_id = roh_benutzer(session)
    with pytest.raises(DBAPIError) as fehler:
        roh_umschlag(session, benutzer_id, None)
    assert sqlstate(fehler.value) == "23502"


# --- Audit-Log -----------------------------------------------------------------------------------


def test_audit_log_nennt_den_benutzer(session: Session) -> None:
    benutzer_id = roh_benutzer(session)
    roh_schluessel(session, benutzer_id)
    roh_dek_umschlag(session, benutzer_id)
    session.execute(text("DELETE FROM dek_umschlag WHERE benutzer_id = :b"), {"b": benutzer_id})
    pruefe_aufgeschobene(session)
    zeilen = session.execute(
        text(
            "SELECT entitaet_typ, entitaet_id, aktion, felder FROM audit_log"
            " WHERE entitaet_typ IN ('benutzerschluessel', 'dek_umschlag') ORDER BY id"
        )
    ).all()
    assert [tuple(z) for z in zeilen] == [
        ("benutzerschluessel", benutzer_id, "anlegen", None),
        ("dek_umschlag", benutzer_id, "anlegen", None),
        ("dek_umschlag", benutzer_id, "loeschen", None),
    ]


def test_trigger_feuern_immer_und_zurueckgestellt(owner_engine: Engine) -> None:
    zeilen = katalog(
        owner_engine,
        "SELECT c.relname, t.tgenabled, t.tgdeferrable, t.tginitdeferred"
        " FROM pg_trigger AS t JOIN pg_class AS c ON c.oid = t.tgrelid"
        " WHERE t.tgname = 'audit_log' AND c.relname IN ('benutzerschluessel', 'dek_umschlag')"
        " ORDER BY c.relname",
    )
    assert [tuple(z) for z in zeilen] == [
        ("benutzerschluessel", "A", True, True),
        ("dek_umschlag", "A", True, True),
    ]


# --- Bestand und Rückweg -------------------------------------------------------------------------


def test_bestehende_umschlaege_umschliessen_den_dek(admin_url: URL) -> None:
    """Die Migration kennt kein Passwort; umgestellt wird bei der ersten Anmeldung (E-56)."""
    with neue_testdatenbank(admin_url, migrieren=False) as datenbank:
        migriere(datenbank.owner_url, "0019")
        app = erzeuge_engine(datenbank.app_url)
        owner = erzeuge_engine(datenbank.owner_url)
        try:
            with Session(app) as sitzung:
                benutzer_id = roh_benutzer(sitzung)
                roh_umschlag(sitzung, benutzer_id, None)
                sitzung.commit()
            migriere(datenbank.owner_url)
            assert katalog(owner, "SELECT inhalt FROM schluessel_umschlag") == [("dek",)]
            assert katalog(
                owner,
                "SELECT column_default FROM information_schema.columns"
                " WHERE table_name = 'schluessel_umschlag' AND column_name = 'inhalt'",
            ) == [(None,)]
            assert katalog(owner, "SELECT count(*) FROM benutzerschluessel") == [(0,)]
        finally:
            app.dispose()
            owner.dispose()


def test_rueckweg_ohne_schluesselpaare(admin_url: URL) -> None:
    with neue_testdatenbank(admin_url) as datenbank:
        app = erzeuge_engine(datenbank.app_url)
        owner = erzeuge_engine(datenbank.owner_url)
        try:
            with Session(app) as sitzung:
                roh_umschlag(sitzung, roh_benutzer(sitzung), "dek")
                sitzung.commit()
            with owner.begin() as verbindung:
                command.downgrade(alembic_config(verbindung), "0019")
            assert katalog(
                owner,
                "SELECT to_regclass('public.benutzerschluessel') IS NULL,"
                " to_regclass('public.dek_umschlag') IS NULL",
            ) == [(True, True)]
            assert (
                katalog(
                    owner,
                    "SELECT attname FROM pg_attribute"
                    " WHERE attrelid = 'public.schluessel_umschlag'::regclass"
                    " AND attname = 'inhalt' AND NOT attisdropped",
                )
                == []
            )
            migriere(datenbank.owner_url)
            assert katalog(owner, "SELECT version_num FROM alembic_version") == [(HEAD,)]
            assert katalog(owner, "SELECT inhalt FROM schluessel_umschlag") == [("dek",)]
        finally:
            app.dispose()
            owner.dispose()


@pytest.mark.parametrize("mit_schluesselpaar", [True, False])
def test_rueckweg_bricht_ab_wenn_benutzer_schluessel_haben(
    admin_url: URL, *, mit_schluesselpaar: bool
) -> None:
    """Die alte Fassung könnte den DEK nicht mehr öffnen; der Rückweg ändert dann nichts."""
    with neue_testdatenbank(admin_url) as datenbank:
        app = erzeuge_engine(datenbank.app_url)
        owner = erzeuge_engine(datenbank.owner_url)
        try:
            with Session(app) as sitzung:
                benutzer_id = roh_benutzer(sitzung)
                if mit_schluesselpaar:
                    roh_schluessel(sitzung, benutzer_id)
                else:
                    roh_umschlag(sitzung, benutzer_id, "privat")
                sitzung.commit()
            with pytest.raises(DBAPIError) as fehler, owner.begin() as verbindung:
                command.downgrade(alembic_config(verbindung), "0019")
            assert sqlstate(fehler.value) == "55000"
            assert katalog(owner, "SELECT version_num FROM alembic_version") == [(HEAD,)]
        finally:
            app.dispose()
            owner.dispose()
