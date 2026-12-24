# SPDX-License-Identifier: AGPL-3.0-or-later
"""Migration 0041: Verlauf des Chats und Erlaubnis an der Akte (Fachkonzept 4.5, 11.1; E-66).

Geprüft werden Fremdschlüssel, Regeln, Kaskaden, die Rechte der Laufzeitrolle und der Rückweg.
Alle Daten sind erfunden; der Inhalt ist hier nur eine Bytefolge.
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


def _id(sitzung: Session, befehl: str, **werte: Any) -> uuid.UUID:
    return sitzung.execute(text(f"{befehl} RETURNING id"), werte).scalar_one()


def neue_akte(sitzung: Session, haushalt: uuid.UUID, benutzer: uuid.UUID) -> uuid.UUID:
    glaeubiger = _id(
        sitzung,
        "INSERT INTO glaeubiger (haushalt_id, name, angelegt_von) VALUES (:h, 'Muster', :b)",
        h=haushalt,
        b=benutzer,
    )
    return _id(
        sitzung,
        "INSERT INTO akte (haushalt_id, glaeubiger_id, eigentuemer_id) VALUES (:h, :g, :b)",
        h=haushalt,
        g=glaeubiger,
        b=benutzer,
    )


def gespraech(
    sitzung: Session, haushalt: uuid.UUID, akte: uuid.UUID, benutzer: uuid.UUID
) -> uuid.UUID:
    return _id(
        sitzung,
        "INSERT INTO chat_gespraech (haushalt_id, akte_id, benutzer_id) VALUES (:h, :a, :b)",
        h=haushalt,
        a=akte,
        b=benutzer,
    )


def nachricht(sitzung: Session, gespraech_id: uuid.UUID, **angaben: Any) -> None:
    werte: dict[str, Any] = {
        "laufnummer": 1,
        "rolle": "modell",
        "inhalt": bytes(40),
        "schluesselversion": 1,
        "stand": "vollstaendig",
        "eingabe_token": None,
        "ausgabe_token": None,
        **angaben,
    }
    sitzung.execute(
        text(
            "INSERT INTO chat_nachricht (gespraech_id, laufnummer, rolle, inhalt,"
            " schluesselversion, stand, eingabe_token, ausgabe_token) VALUES (:g, :laufnummer,"
            " :rolle, :inhalt, :schluesselversion, :stand, :eingabe_token, :ausgabe_token)"
        ),
        {"g": gespraech_id, **werte},
    )


@pytest.fixture
def sitzung(owner_engine: Engine) -> Iterator[Session]:
    with Session(owner_engine) as sitzung:
        yield sitzung
        sitzung.rollback()


@pytest.fixture
def haushalt(sitzung: Session) -> uuid.UUID:
    return roh_haushalt(sitzung)


@pytest.fixture
def benutzer(sitzung: Session, haushalt: uuid.UUID) -> uuid.UUID:
    return person(sitzung, haushalt)


@pytest.fixture
def akte(sitzung: Session, haushalt: uuid.UUID, benutzer: uuid.UUID) -> uuid.UUID:
    return neue_akte(sitzung, haushalt, benutzer)


def _anzahl(sitzung: Session, tabelle: str) -> int:
    return sitzung.execute(text(f"SELECT count(*) FROM {tabelle}")).scalar_one()  # noqa: S608


def test_erlaubnis_ist_standardmaessig_aus(sitzung: Session, akte: uuid.UUID) -> None:
    wert = sitzung.execute(text("SELECT sprachmodell_andere FROM akte WHERE id = :a"), {"a": akte})
    assert wert.scalar_one() is False


@pytest.mark.parametrize(
    "angaben",
    [
        {},
        {"rolle": "person"},
        {"stand": "abgebrochen", "eingabe_token": 0, "ausgabe_token": 5_000_000_000},
        {"stand": "fehlgeschlagen", "inhalt": bytes(1_300_000)},
    ],
)
def test_erlaubt(
    sitzung: Session,
    haushalt: uuid.UUID,
    akte: uuid.UUID,
    benutzer: uuid.UUID,
    angaben: dict[str, Any],
) -> None:
    nachricht(sitzung, gespraech(sitzung, haushalt, akte, benutzer), **angaben)


@pytest.mark.parametrize(
    ("angaben", "regel"),
    [
        ({"laufnummer": 0}, "ck_chat_nachricht_laufnummer"),
        ({"rolle": "system"}, "ck_chat_nachricht_rolle"),
        ({"stand": "offen"}, "ck_chat_nachricht_stand"),
        ({"rolle": "person", "stand": "abgebrochen"}, "ck_chat_nachricht_person"),
        ({"rolle": "person", "eingabe_token": 1}, "ck_chat_nachricht_person"),
        ({"eingabe_token": -1}, "ck_chat_nachricht_token"),
        ({"ausgabe_token": -1}, "ck_chat_nachricht_token"),
        ({"inhalt": bytes(28)}, "ck_chat_nachricht_inhalt_laenge"),
        ({"inhalt": bytes(1_300_001)}, "ck_chat_nachricht_inhalt_laenge"),
        ({"schluesselversion": 0}, "ck_chat_nachricht_schluesselversion"),
    ],
)
def test_regeln(
    sitzung: Session,
    haushalt: uuid.UUID,
    akte: uuid.UUID,
    benutzer: uuid.UUID,
    angaben: dict[str, Any],
    regel: str,
) -> None:
    gespraech_id = gespraech(sitzung, haushalt, akte, benutzer)
    with pytest.raises(DBAPIError) as fehler:
        nachricht(sitzung, gespraech_id, **angaben)
    assert constraint_name(fehler.value) == regel


def test_laufnummer_je_gespraech_einmal(
    sitzung: Session, haushalt: uuid.UUID, akte: uuid.UUID, benutzer: uuid.UUID
) -> None:
    gespraech_id = gespraech(sitzung, haushalt, akte, benutzer)
    nachricht(sitzung, gespraech_id)
    with pytest.raises(DBAPIError) as fehler:
        nachricht(sitzung, gespraech_id)
    assert constraint_name(fehler.value) == "uq_chat_nachricht_gespraech_id"


@pytest.mark.parametrize(
    ("fremd", "regel"),
    [
        ("akte", "fk_chat_gespraech_haushalt_id_akte"),
        ("benutzer", "fk_chat_gespraech_benutzer_id_benutzer"),
    ],
)
def test_akte_und_benutzer_aus_demselben_haushalt(
    sitzung: Session,
    haushalt: uuid.UUID,
    akte: uuid.UUID,
    benutzer: uuid.UUID,
    fremd: str,
    regel: str,
) -> None:
    anderer = roh_haushalt(sitzung)
    andere_person = person(sitzung, anderer)
    werte = {"akte": akte, "benutzer": benutzer}
    werte[fremd] = (
        andere_person if fremd == "benutzer" else neue_akte(sitzung, anderer, andere_person)
    )
    with pytest.raises(DBAPIError) as fehler:
        gespraech(sitzung, haushalt, werte["akte"], werte["benutzer"])
    assert constraint_name(fehler.value) == regel


def test_mit_der_akte_verschwindet_der_verlauf(
    sitzung: Session, haushalt: uuid.UUID, akte: uuid.UUID, benutzer: uuid.UUID
) -> None:
    nachricht(sitzung, gespraech(sitzung, haushalt, akte, benutzer))
    vorher = (_anzahl(sitzung, "chat_gespraech"), _anzahl(sitzung, "chat_nachricht"))
    sitzung.execute(text("DELETE FROM akte WHERE id = :a"), {"a": akte})
    nachher = (_anzahl(sitzung, "chat_gespraech"), _anzahl(sitzung, "chat_nachricht"))
    assert nachher == (vorher[0] - 1, vorher[1] - 1)


@pytest.mark.parametrize(
    ("tabelle", "spalten"),
    [("chat_gespraech", []), ("chat_nachricht", ["inhalt", "schluesselversion"])],
)
def test_rechte_der_laufzeitrolle(owner_engine: Engine, tabelle: str, spalten: list[str]) -> None:
    for recht in RECHTE:
        zeilen = katalog(
            owner_engine,
            "SELECT has_table_privilege(:rolle, :tabelle, :recht)",
            rolle=APP_ROLE,
            tabelle=f"public.{tabelle}",
            recht=recht,
        )
        assert zeilen == [(recht in {"SELECT", "INSERT", "DELETE"},)], recht
    aenderbar = katalog(
        owner_engine,
        "SELECT column_name FROM information_schema.column_privileges WHERE table_name = :tabelle"
        " AND grantee = :rolle AND privilege_type = 'UPDATE' ORDER BY column_name",
        rolle=APP_ROLE,
        tabelle=tabelle,
    )
    assert [s for (s,) in aenderbar] == spalten


def _rueckweg(owner: Engine) -> None:
    with owner.begin() as verbindung:
        command.downgrade(alembic_config(verbindung), "0040")


def test_rueckweg_ohne_verlauf(admin_url: URL) -> None:
    with neue_testdatenbank(admin_url) as datenbank:
        owner = erzeuge_engine(datenbank.owner_url)
        try:
            _rueckweg(owner)
            assert katalog(
                owner,
                "SELECT to_regclass('public.chat_gespraech') IS NULL,"
                " to_regclass('public.chat_nachricht') IS NULL",
            ) == [(True, True)]
            migriere(datenbank.owner_url)
            assert katalog(owner, "SELECT version_num FROM alembic_version") == [(HEAD,)]
        finally:
            owner.dispose()


@pytest.mark.parametrize("grund", ["gespraech", "einstellung"])
def test_rueckweg_bricht_ab_statt_zu_loeschen(admin_url: URL, grund: str) -> None:
    with neue_testdatenbank(admin_url) as datenbank:
        owner = erzeuge_engine(datenbank.owner_url)
        try:
            with Session(owner) as sitzung:
                haushalt = roh_haushalt(sitzung)
                benutzer = person(sitzung, haushalt)
                akte = neue_akte(sitzung, haushalt, benutzer)
                if grund == "gespraech":
                    gespraech(sitzung, haushalt, akte, benutzer)
                else:
                    sitzung.execute(text("UPDATE akte SET sprachmodell_andere = true"))
                sitzung.commit()
            with pytest.raises(DBAPIError) as fehler:
                _rueckweg(owner)
            assert sqlstate(fehler.value) == "55000"
            assert katalog(owner, "SELECT version_num FROM alembic_version") == [(HEAD,)]
        finally:
            owner.dispose()
