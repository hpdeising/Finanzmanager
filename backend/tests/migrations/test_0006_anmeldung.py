# SPDX-License-Identifier: AGPL-3.0-or-later
"""Migration 0006: Benutzer, Sitzungen, ``buchung.erfasst_von`` (Fachkonzept 11.1, 4.4).

Geprüft werden die Regeln, die nur die Datenbank durchsetzt: Rechte der Laufzeitrolle,
eindeutiger Anmeldename, Prüfungen der Spalten, der Trigger für ``erfasst_von`` und der
Rückweg. Alle Daten sind erfunden.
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
    roh_buchung,
    roh_haushalt,
    sqlstate,
)

HASH = "$argon2id$v=19$m=8,t=1,p=1$c2FsdHNhbHQ$aGFzaGhhc2hoYXNo"
TOKEN = "a" * 64


def katalog(engine: Engine, sql: str, **parameter: object) -> list[Any]:
    with engine.connect() as verbindung:
        return list(verbindung.execute(text(sql), parameter).all())


def roh_benutzer(
    sitzung: Session, haushalt_id: uuid.UUID, anmeldename: str = "erika", passwort_hash: str = HASH
) -> uuid.UUID:
    return sitzung.execute(
        text(
            "INSERT INTO benutzer (haushalt_id, anmeldename, passwort_hash, verwalter)"
            " VALUES (:h, :n, :p, true) RETURNING id"
        ),
        {"h": haushalt_id, "n": anmeldename, "p": passwort_hash},
    ).scalar_one()


def setze_benutzer(sitzung: Session, wert: str) -> None:
    sitzung.execute(text("SELECT set_config('finanzmanager.benutzer', :w, true)"), {"w": wert})


def erfasst_von(sitzung: Session, buchung_id: uuid.UUID) -> uuid.UUID | None:
    return sitzung.execute(
        text("SELECT erfasst_von FROM buchung WHERE id = :id"), {"id": buchung_id}
    ).scalar_one()


@pytest.mark.parametrize(
    ("tabelle", "rechte"),
    [("benutzer", {"SELECT", "INSERT"}), ("sitzung", {"SELECT", "INSERT", "DELETE"})],
)
def test_rechte_der_laufzeitrolle(owner_engine: Engine, tabelle: str, rechte: set[str]) -> None:
    """Tabellenrechte (E-19); Benutzer werden nie gelöscht. Spaltenrechte prüft der nächste Test."""
    for recht in ("SELECT", "INSERT", "UPDATE", "DELETE", "TRUNCATE", "REFERENCES", "TRIGGER"):
        zeilen = katalog(
            owner_engine,
            "SELECT has_table_privilege(:rolle, :tabelle, :recht)",
            rolle=APP_ROLE,
            tabelle=f"public.{tabelle}",
            recht=recht,
        )
        assert zeilen == [(recht in rechte,)], recht


@pytest.mark.parametrize(
    ("tabelle", "spalten"),
    [
        # Fehlversuche und Sperre liegen seit Migration 0017 je Gerät in geraetesperre;
        # Verwalter und Deaktivierung kommen mit Migration 0018, behalten_am mit 0024.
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
        # Den DEK der Sitzung ersetzt seit Migration 0022 der Schlüsselwechsel (E-52).
        ("sitzung", [("dek",), ("schluesselversion",), ("zuletzt_aktiv",)]),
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


def test_anmeldename_je_haushalt_ohne_unterschied_der_schreibweise(session: Session) -> None:
    haushalt_id = roh_haushalt(session)
    roh_benutzer(session, haushalt_id)
    roh_benutzer(session, roh_haushalt(session))  # anderer Haushalt: erlaubt
    with pytest.raises(DBAPIError) as fehler:
        roh_benutzer(session, haushalt_id, "Erika")
    assert constraint_name(fehler.value) == "uq_benutzer_anmeldename"


@pytest.mark.parametrize(
    ("anmeldename", "passwort_hash", "constraint"),
    [
        ("", HASH, "ck_benutzer_anmeldename_format"),
        (" erika", HASH, "ck_benutzer_anmeldename_format"),
        ("x" * 101, HASH, "ck_benutzer_anmeldename_format"),
        ("eri\tka", HASH, "ck_benutzer_anmeldename_format"),
        ("erika", "Kartoffelsalat-42", "ck_benutzer_passwort_argon2id"),
        ("erika", "$argon2i$v=19$m=8,t=1,p=1$c2FsdA$aGFzaA", "ck_benutzer_passwort_argon2id"),
    ],
)
def test_pruefungen_benutzer(
    session: Session, anmeldename: str, passwort_hash: str, constraint: str
) -> None:
    with pytest.raises(DBAPIError) as fehler:
        roh_benutzer(session, roh_haushalt(session), anmeldename, passwort_hash)
    assert constraint_name(fehler.value) == constraint


@pytest.mark.parametrize(
    ("token_hash", "csrf_token", "vorher", "constraint"),
    [
        ("A" * 64, TOKEN, 0, "ck_sitzung_token_hash_format"),
        ("a" * 63, TOKEN, 0, "ck_sitzung_token_hash_format"),
        (TOKEN, "z" * 64, 0, "ck_sitzung_csrf_token_format"),
        (TOKEN, TOKEN, 1, "ck_sitzung_aktiv_nach_beginn"),
    ],
)
def test_pruefungen_sitzung(
    session: Session, token_hash: str, csrf_token: str, vorher: int, constraint: str
) -> None:
    benutzer_id = roh_benutzer(session, roh_haushalt(session))
    with pytest.raises(DBAPIError) as fehler:
        session.execute(
            text(
                "INSERT INTO sitzung"
                " (token_hash, benutzer_id, csrf_token, zuletzt_aktiv, dek, schluesselversion)"
                " VALUES (:t, :b, :c, now() - make_interval(secs => :vorher), :d, 1)"
            ),
            {
                "t": token_hash,
                "b": benutzer_id,
                "c": csrf_token,
                "vorher": vorher,
                "d": bytes(60),
            },
        )
    assert constraint_name(fehler.value) == constraint


def test_erfasst_von_aus_der_einstellung(session: Session) -> None:
    haushalt_id = roh_haushalt(session)
    benutzer_id = roh_benutzer(session, haushalt_id)
    setze_benutzer(session, str(benutzer_id))
    assert erfasst_von(session, roh_buchung(session, haushalt_id)) == benutzer_id


def test_erfasst_von_ohne_einstellung_leer(session: Session) -> None:
    haushalt_id = roh_haushalt(session)
    roh_benutzer(session, haushalt_id)
    assert erfasst_von(session, roh_buchung(session, haushalt_id)) is None
    setze_benutzer(session, "")
    assert erfasst_von(session, roh_buchung(session, haushalt_id)) is None


def test_wert_vom_client_wird_ersetzt(session: Session) -> None:
    haushalt_id = roh_haushalt(session)
    benutzer_id = roh_benutzer(session, haushalt_id)
    anderer = roh_benutzer(session, haushalt_id, "max")
    setze_benutzer(session, str(benutzer_id))
    buchung_id = session.execute(
        text(
            "INSERT INTO buchung (haushalt_id, art, wertstellung, buchungsdatum, erfasst_von)"
            " VALUES (:h, 'test.buchung', DATE '2024-01-15', DATE '2024-01-15', :v) RETURNING id"
        ),
        {"h": haushalt_id, "v": anderer},
    ).scalar_one()
    assert erfasst_von(session, buchung_id) == benutzer_id


def test_erfasst_von_nur_aus_dem_haushalt_der_buchung(session: Session) -> None:
    fremder = roh_benutzer(session, roh_haushalt(session))
    setze_benutzer(session, str(fremder))
    with pytest.raises(DBAPIError) as fehler:
        roh_buchung(session, roh_haushalt(session))
    assert constraint_name(fehler.value) == "fk_buchung_erfasst_von_benutzer"


def test_erfasst_von_bleibt_unveraenderlich(session: Session) -> None:
    """Wie jede Spalte einer Buchung (Kap. 4.4); die Laufzeitrolle darf Buchungen nicht ändern."""
    haushalt_id = roh_haushalt(session)
    benutzer_id = roh_benutzer(session, haushalt_id)
    buchung_id = roh_buchung(session, haushalt_id)
    with pytest.raises(DBAPIError) as fehler:
        session.execute(
            text("UPDATE buchung SET erfasst_von = :b WHERE id = :id"),
            {"b": benutzer_id, "id": buchung_id},
        )
    assert sqlstate(fehler.value) == "42501"


def test_trigger_feuert_immer(owner_engine: Engine) -> None:
    """ENABLE ALWAYS: auch bei ``session_replication_role = replica``."""
    assert katalog(
        owner_engine,
        "SELECT tgenabled FROM pg_trigger WHERE tgname = 'buchung_erfasst_von'",
    ) == [("A",)]


def test_rueckweg_ohne_daten(admin_url: URL) -> None:
    with neue_testdatenbank(admin_url) as datenbank:
        owner = erzeuge_engine(datenbank.owner_url)
        try:
            leere_audit_log(owner)
            with owner.begin() as verbindung:
                command.downgrade(alembic_config(verbindung), "0005")
            assert (
                katalog(
                    owner,
                    "SELECT relname FROM pg_class WHERE relnamespace = 'public'::regnamespace"
                    " AND relname IN ('benutzer', 'sitzung')",
                )
                == []
            )
            assert (
                katalog(
                    owner,
                    "SELECT attname FROM pg_attribute WHERE attrelid = 'public.buchung'::regclass"
                    " AND attname = 'erfasst_von'",
                )
                == []
            )
            assert (
                katalog(
                    owner,
                    "SELECT proname FROM pg_proc WHERE proname = 'ledger_buchung_erfasst_von'",
                )
                == []
            )
            migriere(datenbank.owner_url)
            assert katalog(owner, "SELECT version_num FROM alembic_version") == [(HEAD,)]
        finally:
            owner.dispose()


def test_rueckweg_bricht_ab_wenn_benutzer_existieren(admin_url: URL) -> None:
    with neue_testdatenbank(admin_url) as datenbank:
        app = erzeuge_engine(datenbank.app_url)
        owner = erzeuge_engine(datenbank.owner_url)
        try:
            with Session(app) as sitzung:
                handle_als(sitzung, roh_benutzer(sitzung, roh_haushalt(sitzung)))
                sitzung.commit()
            leere_audit_log(owner)
            with pytest.raises(DBAPIError) as fehler, owner.begin() as verbindung:
                command.downgrade(alembic_config(verbindung), "0005")
            assert sqlstate(fehler.value) == "55000"
            assert katalog(owner, "SELECT version_num FROM alembic_version") == [(HEAD,)]
        finally:
            app.dispose()
            owner.dispose()
