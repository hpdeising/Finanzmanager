# SPDX-License-Identifier: AGPL-3.0-or-later
"""Migration 0038: Zugang eines Sprachmodells (Fachkonzept 4.5, 11.1; M9c, E-64).

Geprüft werden der Umschlag der Art ``sprachmodell`` (ohne Parameter von Argon2id, nur mit dem
privaten Schlüssel), die Tabelle ``sprachmodell_zugang`` (Hash statt Token, je Benutzer einer,
verschwindet mit dem Umschlag), die neue Regel im Audit-Log, die Rechte der Laufzeitrolle und
der Rückweg. Alle Daten sind erfunden.
"""

import hashlib
import uuid
from collections.abc import Callable, Iterator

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

HASH = hashlib.sha256(b"erfunden").hexdigest()


def umschlag(
    sitzung: Session,
    benutzer_id: uuid.UUID,
    *,
    art: str = "sprachmodell",
    inhalt: str = "privat",
    kdf: tuple[int | None, int | None, int | None] = (None, None, None),
) -> None:
    sitzung.execute(
        text(
            "INSERT INTO schluessel_umschlag (benutzer_id, art, inhalt, salz, kdf_speicher,"
            " kdf_durchlaeufe, kdf_parallel, umschlag, umschlossen_am)"
            " VALUES (:b, :art, :inhalt, :salz, :m, :t, :p, :u, now())"
        ),
        {
            "b": benutzer_id,
            "art": art,
            "inhalt": inhalt,
            "salz": bytes(16),
            "m": kdf[0],
            "t": kdf[1],
            "p": kdf[2],
            "u": bytes(60),
        },
    )


def zugang(sitzung: Session, benutzer_id: uuid.UUID, token_hash: str = HASH) -> None:
    sitzung.execute(
        text("INSERT INTO sprachmodell_zugang (benutzer_id, token_hash) VALUES (:b, :h)"),
        {"b": benutzer_id, "h": token_hash},
    )


@pytest.fixture
def sitzung(owner_engine: Engine) -> Iterator[Session]:
    with Session(owner_engine) as sitzung:
        yield sitzung
        sitzung.rollback()


@pytest.fixture
def benutzer(sitzung: Session) -> uuid.UUID:
    return person(sitzung, roh_haushalt(sitzung))


def _abgelehnt(sitzung: Session, ausfuehren: Callable[[], None], regel: str) -> None:
    sitzung.execute(text("SAVEPOINT vorher"))
    with pytest.raises(DBAPIError) as fehler:
        ausfuehren()
    assert constraint_name(fehler.value) == regel
    sitzung.execute(text("ROLLBACK TO SAVEPOINT vorher"))


# --- Umschlag ------------------------------------------------------------------------------------


def test_umschlag_ohne_argon2(sitzung: Session, benutzer: uuid.UUID) -> None:
    umschlag(sitzung, benutzer)
    assert sitzung.execute(
        text(
            "SELECT inhalt, kdf_speicher FROM schluessel_umschlag"
            " WHERE benutzer_id = :b AND art = 'sprachmodell'"
        ),
        {"b": benutzer},
    ).one() == ("privat", None)


@pytest.mark.parametrize(
    ("art", "inhalt", "kdf", "regel"),
    [
        # Das Token ist zufällig; Argon2id bräuchte es nicht und hätte keine Parameter.
        ("sprachmodell", "privat", (8, 1, 1), "ck_schluessel_umschlag_kdf_nur_mit_argon2"),
        # Passwort und Wiederherstellung brauchen ihre Parameter weiter.
        ("passwort", "privat", (None, None, None), "ck_schluessel_umschlag_kdf_nur_mit_argon2"),
        (
            "wiederherstellung",
            "privat",
            (8, None, 1),
            "ck_schluessel_umschlag_kdf_nur_mit_argon2",
        ),
        # Der Zugang umschließt nie den DEK selbst, nur den privaten Schlüssel (E-51).
        ("sprachmodell", "dek", (None, None, None), "ck_schluessel_umschlag_sprachmodell_privat"),
        ("ki", "privat", (None, None, None), "ck_schluessel_umschlag_art"),
    ],
)
def test_pruefungen_am_umschlag(
    sitzung: Session,
    benutzer: uuid.UUID,
    art: str,
    inhalt: str,
    kdf: tuple[int | None, int | None, int | None],
    regel: str,
) -> None:
    with pytest.raises(DBAPIError) as fehler:
        umschlag(sitzung, benutzer, art=art, inhalt=inhalt, kdf=kdf)
    assert constraint_name(fehler.value) == regel


# --- Zugang --------------------------------------------------------------------------------------


def test_zugang_braucht_seinen_umschlag(sitzung: Session, benutzer: uuid.UUID) -> None:
    umschlag(sitzung, benutzer, art="passwort", kdf=(8, 1, 1))
    with pytest.raises(DBAPIError) as fehler:
        zugang(sitzung, benutzer)
    assert constraint_name(fehler.value) == "fk_sprachmodell_zugang_benutzer_id_schluessel_umschlag"


@pytest.mark.parametrize(
    "token_hash",
    [
        HASH.upper(),
        HASH[:63],
        HASH + "0",
        "",
        # Das Token selbst passt nicht ins Format; gespeichert wird nur sein Hash.
        "ABCD-EFGH-IJKL-MNOP-QRST-UVWX-YZ23-4567-ABCD-EFGH-IJKL-MNOP-QRST",
    ],
)
def test_nur_der_hash(sitzung: Session, benutzer: uuid.UUID, token_hash: str) -> None:
    umschlag(sitzung, benutzer)
    with pytest.raises(DBAPIError) as fehler:
        zugang(sitzung, benutzer, token_hash)
    assert constraint_name(fehler.value) == "ck_sprachmodell_zugang_token_hash"


def test_ein_zugang_je_benutzer_und_hash(sitzung: Session, benutzer: uuid.UUID) -> None:
    umschlag(sitzung, benutzer)
    zugang(sitzung, benutzer)
    _abgelehnt(
        sitzung,
        lambda: zugang(sitzung, benutzer, hashlib.sha256(b"anderes").hexdigest()),
        "pk_sprachmodell_zugang",
    )
    zweiter = sitzung.execute(
        text(
            "INSERT INTO benutzer (haushalt_id, anmeldename, passwort_hash)"
            " SELECT haushalt_id, 'max', passwort_hash FROM benutzer WHERE id = :b RETURNING id"
        ),
        {"b": benutzer},
    ).scalar_one()
    umschlag(sitzung, zweiter)
    _abgelehnt(sitzung, lambda: zugang(sitzung, zweiter), "uq_sprachmodell_zugang_token_hash")


def test_nur_die_art_sprachmodell(sitzung: Session, benutzer: uuid.UUID) -> None:
    umschlag(sitzung, benutzer, art="passwort", kdf=(8, 1, 1))
    with pytest.raises(DBAPIError) as fehler:
        sitzung.execute(
            text(
                "INSERT INTO sprachmodell_zugang (benutzer_id, art, token_hash)"
                " VALUES (:b, 'passwort', :h)"
            ),
            {"b": benutzer, "h": HASH},
        )
    assert constraint_name(fehler.value) == "ck_sprachmodell_zugang_art"


def test_zugang_verschwindet_mit_dem_umschlag(sitzung: Session, benutzer: uuid.UUID) -> None:
    """Widerruf, „Passwort vergessen“ und Entfernen (E-52) löschen den Umschlag; der Zugang
    samt Hash geht mit."""
    umschlag(sitzung, benutzer)
    zugang(sitzung, benutzer)
    sitzung.execute(
        text("DELETE FROM schluessel_umschlag WHERE benutzer_id = :b AND art = 'sprachmodell'"),
        {"b": benutzer},
    )
    assert sitzung.execute(text("SELECT count(*) FROM sprachmodell_zugang")).scalar_one() == 0


# --- Audit-Log -----------------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("zugang_", "aktion", "erlaubt"),
    [
        ("sprachmodell", "lesen", True),
        ("sprachmodell", "anlegen", True),  # Vorschläge
        ("sprachmodell", "aendern", False),
        ("sprachmodell", "loeschen", False),
        ("sprachmodell", "wiederherstellen", False),
        ("anmeldung", "lesen", False),  # lesende Zugriffe von Personen nicht (P-24)
        ("wiederherstellung", "lesen", False),
        ("anmeldung", "anlegen", True),
    ],
)
def test_audit_log_lesen_nur_mit_dem_zugang_eines_sprachmodells(
    sitzung: Session, benutzer: uuid.UUID, zugang_: str, aktion: str, erlaubt: bool
) -> None:
    def eintragen() -> None:
        sitzung.execute(
            text(
                "INSERT INTO audit_log"
                " (haushalt_id, benutzer_id, zugang, entitaet_typ, entitaet_id, aktion, felder)"
                " SELECT haushalt_id, id, :z, 'akte', gen_random_uuid(), :a, CAST(:f AS text[])"
                " FROM benutzer WHERE id = :b"
            ),
            {
                "b": benutzer,
                "z": zugang_,
                "a": aktion,
                "f": "{name}" if aktion == "aendern" else None,
            },
        )

    if erlaubt:
        eintragen()
    else:
        _abgelehnt(sitzung, eintragen, "ck_audit_log_sprachmodell")


# --- Rechte und Rückweg --------------------------------------------------------------------------


def test_rechte_der_laufzeitrolle(owner_engine: Engine) -> None:
    """Freischalten legt an, Widerrufen löscht; geändert wird ein Zugang nie."""
    for recht in RECHTE:
        zeilen = katalog(
            owner_engine,
            "SELECT has_table_privilege(:rolle, 'public.sprachmodell_zugang', :recht)",
            rolle=APP_ROLE,
            recht=recht,
        )
        assert zeilen == [(recht in {"SELECT", "INSERT", "DELETE"},)], recht


def test_trigger_des_audit_logs(owner_engine: Engine) -> None:
    assert katalog(
        owner_engine,
        "SELECT tgenabled FROM pg_trigger"
        " WHERE tgrelid = CAST('public.sprachmodell_zugang' AS regclass)"
        " AND tgname = 'audit_log'",
    ) == [("A",)]


def _rueckweg(owner: Engine) -> None:
    with owner.begin() as verbindung:
        command.downgrade(alembic_config(verbindung), "0037")


def test_rueckweg_ohne_zugang(admin_url: URL) -> None:
    with neue_testdatenbank(admin_url) as datenbank:
        owner = erzeuge_engine(datenbank.owner_url)
        try:
            _rueckweg(owner)
            assert katalog(
                owner,
                "SELECT count(*) FROM information_schema.tables"
                " WHERE table_name = 'sprachmodell_zugang'",
            ) == [(0,)]
            migriere(datenbank.owner_url)
            assert katalog(owner, "SELECT version_num FROM alembic_version") == [(HEAD,)]
        finally:
            owner.dispose()


def test_rueckweg_bricht_ab_solange_ein_zugang_besteht(admin_url: URL) -> None:
    with neue_testdatenbank(admin_url) as datenbank:
        owner = erzeuge_engine(datenbank.owner_url)
        try:
            with Session(owner) as sitzung:
                benutzer = person(sitzung, roh_haushalt(sitzung))
                umschlag(sitzung, benutzer)
                zugang(sitzung, benutzer)
                sitzung.commit()
            with pytest.raises(DBAPIError) as fehler:
                _rueckweg(owner)
            assert sqlstate(fehler.value) == "55000"
            assert katalog(owner, "SELECT version_num FROM alembic_version") == [(HEAD,)]
        finally:
            owner.dispose()
