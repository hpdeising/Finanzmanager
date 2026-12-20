# SPDX-License-Identifier: AGPL-3.0-or-later
"""Migration 0039: Vorschläge eines Sprachmodells (Fachkonzept 4.5, 11.1; M9c, E-64).

Geprüft werden die Regeln der Tabelle ``vorschlag``, dass ein entschiedener Vorschlag
entschieden bleibt, die Rechte der Laufzeitrolle, der Trigger des Audit-Logs (nur Änderungen)
und der Rückweg. Alle Daten sind erfunden; der Inhalt ist hier nur eine Bytefolge.
"""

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
from tests.migrations.test_0008_dokumente import RECHTE, katalog, roh_akte


def vorschlag(
    sitzung: Session,
    haushalt_id: uuid.UUID,
    akte_id: uuid.UUID | None,
    *,
    art: str = "zahlung",
    inhalt: bytes = bytes(40),
    status: str = "offen",
    entschieden: bool = False,
) -> uuid.UUID:
    return sitzung.execute(
        text(
            "INSERT INTO vorschlag (haushalt_id, benutzer_id, akte_id, art, inhalt,"
            " schluesselversion, status, entschieden_am)"
            " VALUES (:h, :b, :a, :art, :inhalt, 1, :status,"
            " CASE WHEN :entschieden THEN now() END) RETURNING id"
        ),
        {
            "h": haushalt_id,
            "b": person(sitzung, haushalt_id),
            "a": akte_id,
            "art": art,
            "inhalt": inhalt,
            "status": status,
            "entschieden": entschieden,
        },
    ).scalar_one()


@pytest.fixture
def sitzung(owner_engine: Engine) -> Iterator[Session]:
    with Session(owner_engine) as sitzung:
        yield sitzung
        sitzung.rollback()


@pytest.fixture
def haushalt(sitzung: Session) -> uuid.UUID:
    return roh_haushalt(sitzung)


def _abgelehnt(sitzung: Session, ausfuehren: Callable[[], object], regel: str) -> None:
    sitzung.execute(text("SAVEPOINT vorher"))
    with pytest.raises(DBAPIError) as fehler:
        ausfuehren()
    assert constraint_name(fehler.value) == regel
    sitzung.execute(text("ROLLBACK TO SAVEPOINT vorher"))


def test_vorschlag_an_akte_und_ohne_akte(sitzung: Session, haushalt: uuid.UUID) -> None:
    akte = roh_akte(sitzung, haushalt)
    vorschlag(sitzung, haushalt, akte)
    vorschlag(sitzung, haushalt, None, art="wiedervorlage")
    vorschlag(sitzung, haushalt, None, art="schriftverkehr")
    assert sitzung.execute(
        text("SELECT DISTINCT status FROM vorschlag WHERE entschieden_am IS NULL")
    ).all() == [("offen",)]


@pytest.mark.parametrize(
    ("werte", "regel"),
    [
        ({"art": "storno"}, "ck_vorschlag_art"),
        ({"art": "zahlung", "ohne_akte": True}, "ck_vorschlag_akte_pflicht"),
        ({"art": "ereignis", "ohne_akte": True}, "ck_vorschlag_akte_pflicht"),
        ({"art": "bestandteil", "ohne_akte": True}, "ck_vorschlag_akte_pflicht"),
        ({"status": "erledigt", "entschieden": True}, "ck_vorschlag_status"),
        ({"status": "uebernommen"}, "ck_vorschlag_entschieden"),
        ({"entschieden": True}, "ck_vorschlag_entschieden"),
        ({"inhalt": bytes(28)}, "ck_vorschlag_inhalt_laenge"),
        ({"inhalt": bytes(262_145)}, "ck_vorschlag_inhalt_laenge"),
    ],
)
def test_regeln(
    sitzung: Session, haushalt: uuid.UUID, werte: dict[str, object], regel: str
) -> None:
    akte = None if werte.pop("ohne_akte", False) else roh_akte(sitzung, haushalt)
    with pytest.raises(DBAPIError) as fehler:
        vorschlag(sitzung, haushalt, akte, **werte)  # pyright: ignore[reportArgumentType]
    assert constraint_name(fehler.value) == regel


def test_akte_aus_demselben_haushalt(sitzung: Session, haushalt: uuid.UUID) -> None:
    fremde_akte = roh_akte(sitzung, roh_haushalt(sitzung))
    _abgelehnt(
        sitzung, lambda: vorschlag(sitzung, haushalt, fremde_akte), "fk_vorschlag_haushalt_id_akte"
    )


def test_entschieden_bleibt_entschieden(sitzung: Session, haushalt: uuid.UUID) -> None:
    akte = roh_akte(sitzung, haushalt)
    offen = vorschlag(sitzung, haushalt, akte)
    sitzung.execute(
        text("UPDATE vorschlag SET status = 'verworfen', entschieden_am = now() WHERE id = :v"),
        {"v": offen},
    )
    for status in ("offen", "uebernommen"):
        _abgelehnt(
            sitzung,
            lambda status=status: sitzung.execute(
                text(
                    "UPDATE vorschlag SET status = :s,"
                    " entschieden_am = CASE WHEN :s = 'offen' THEN NULL ELSE now() END"
                    " WHERE id = :v"
                ),
                {"s": status, "v": offen},
            ),
            "vorschlag_entschieden",
        )
    # Der Schlüsselwechsel darf den Inhalt eines entschiedenen Vorschlags neu verschlüsseln.
    sitzung.execute(
        text("UPDATE vorschlag SET inhalt = :i, schluesselversion = 2 WHERE id = :v"),
        {"i": bytes(41), "v": offen},
    )


def test_verschwindet_mit_der_akte(sitzung: Session, haushalt: uuid.UUID) -> None:
    akte = roh_akte(sitzung, haushalt)
    vorschlag(sitzung, haushalt, akte)
    sitzung.execute(text("DELETE FROM akte WHERE id = :a"), {"a": akte})
    assert sitzung.execute(text("SELECT count(*) FROM vorschlag")).scalar_one() == 0


def test_rechte_der_laufzeitrolle(owner_engine: Engine) -> None:
    """Lesen und anlegen; ändern nur Inhalt, Version, Status und „entschieden am“; nie löschen."""
    for recht in RECHTE:
        zeilen = katalog(
            owner_engine,
            "SELECT has_table_privilege(:rolle, 'public.vorschlag', :recht)",
            rolle=APP_ROLE,
            recht=recht,
        )
        assert zeilen == [(recht in {"SELECT", "INSERT"},)], recht
    spalten = katalog(
        owner_engine,
        "SELECT column_name FROM information_schema.column_privileges"
        " WHERE table_name = 'vorschlag' AND grantee = :rolle AND privilege_type = 'UPDATE'"
        " ORDER BY column_name",
        rolle=APP_ROLE,
    )
    assert [s for (s,) in spalten] == ["entschieden_am", "inhalt", "schluesselversion", "status"]


def test_trigger(owner_engine: Engine) -> None:
    """Das Audit-Log protokolliert nur Änderungen; beide Trigger feuern immer."""
    assert katalog(
        owner_engine,
        "SELECT tgname, tgenabled, tgtype & 28 FROM pg_trigger"
        " WHERE tgrelid = CAST('public.vorschlag' AS regclass) AND NOT tgisinternal"
        " ORDER BY tgname",
    ) == [("audit_log", "A", 16), ("vorschlag_entschieden", "A", 16)]


def _rueckweg(owner: Engine) -> None:
    with owner.begin() as verbindung:
        command.downgrade(alembic_config(verbindung), "0038")


def test_rueckweg_ohne_vorschlag(admin_url: URL) -> None:
    with neue_testdatenbank(admin_url) as datenbank:
        owner = erzeuge_engine(datenbank.owner_url)
        try:
            _rueckweg(owner)
            assert katalog(owner, "SELECT to_regclass('public.vorschlag') IS NULL") == [(True,)]
            assert katalog(
                owner,
                "SELECT count(*) FROM pg_proc"
                " WHERE proname = 'verbindlichkeiten_vorschlag_entschieden'",
            ) == [(0,)]
            migriere(datenbank.owner_url)
            assert katalog(owner, "SELECT version_num FROM alembic_version") == [(HEAD,)]
        finally:
            owner.dispose()


def test_rueckweg_bricht_ab_solange_ein_vorschlag_besteht(admin_url: URL) -> None:
    with neue_testdatenbank(admin_url) as datenbank:
        owner = erzeuge_engine(datenbank.owner_url)
        try:
            with Session(owner) as sitzung:
                haushalt = roh_haushalt(sitzung)
                vorschlag(sitzung, haushalt, roh_akte(sitzung, haushalt))
                sitzung.commit()
            with pytest.raises(DBAPIError) as fehler:
                _rueckweg(owner)
            assert sqlstate(fehler.value) == "55000"
            assert katalog(owner, "SELECT version_num FROM alembic_version") == [(HEAD,)]
        finally:
            owner.dispose()
