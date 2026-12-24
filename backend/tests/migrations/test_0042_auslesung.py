# SPDX-License-Identifier: AGPL-3.0-or-later
"""Migration 0042: ausgelesene Schreiben (Fachkonzept 4.5, 11.1; E-67).

Geprüft werden Fremdschlüssel, Regeln, Kaskaden, die Rechte der Laufzeitrolle und der Rückweg.
Alle Daten sind erfunden; das Ergebnis ist hier nur eine Bytefolge.
"""

import uuid
from collections.abc import Iterator
from dataclasses import dataclass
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
from tests.migrations.test_0041_chat_verlauf import neue_akte


@dataclass
class Bestand:
    haushalt: uuid.UUID
    akte: uuid.UUID
    dokument: uuid.UUID
    benutzer: uuid.UUID


def neues_dokument(sitzung: Session, haushalt: uuid.UUID, akte: uuid.UUID) -> uuid.UUID:
    dokument = sitzung.execute(
        text(
            "INSERT INTO dokument (haushalt_id, art, dateiname, sha256, groesse,"
            " schluesselversion) VALUES (:h, 'pdf', 'Brief.pdf', :s, 1, 1) RETURNING id"
        ),
        {"h": haushalt, "s": bytes(32)},
    ).scalar_one()
    sitzung.execute(
        text("INSERT INTO akte_dokument (akte_id, dokument_id) VALUES (:a, :d)"),
        {"a": akte, "d": dokument},
    )
    return dokument


def neuer_bestand(sitzung: Session) -> Bestand:
    haushalt = roh_haushalt(sitzung)
    benutzer = person(sitzung, haushalt)
    akte = neue_akte(sitzung, haushalt, benutzer)
    return Bestand(haushalt, akte, neues_dokument(sitzung, haushalt, akte), benutzer)


def auslesung(sitzung: Session, bestand: Bestand, **angaben: Any) -> None:
    werte = {"ergebnis": bytes(40), "schluesselversion": 1, **vars(bestand), **angaben}
    sitzung.execute(
        text(
            "INSERT INTO auslesung (haushalt_id, akte_id, dokument_id, benutzer_id, ergebnis,"
            " schluesselversion) VALUES (:haushalt, :akte, :dokument, :benutzer, :ergebnis,"
            " :schluesselversion)"
        ),
        werte,
    )


@pytest.fixture
def sitzung(owner_engine: Engine) -> Iterator[Session]:
    with Session(owner_engine) as sitzung:
        yield sitzung
        sitzung.rollback()


@pytest.fixture
def bestand(sitzung: Session) -> Bestand:
    return neuer_bestand(sitzung)


def _anzahl(sitzung: Session) -> int:
    return sitzung.execute(text("SELECT count(*) FROM auslesung")).scalar_one()


@pytest.mark.parametrize("laenge", [29, 1_000_000])
def test_erlaubt(sitzung: Session, bestand: Bestand, laenge: int) -> None:
    auslesung(sitzung, bestand, ergebnis=bytes(laenge))


@pytest.mark.parametrize(
    ("angaben", "regel"),
    [
        ({"ergebnis": bytes(28)}, "ck_auslesung_ergebnis_laenge"),
        ({"ergebnis": bytes(1_000_001)}, "ck_auslesung_ergebnis_laenge"),
        ({"schluesselversion": 0}, "ck_auslesung_schluesselversion"),
    ],
)
def test_regeln(sitzung: Session, bestand: Bestand, angaben: dict[str, Any], regel: str) -> None:
    with pytest.raises(DBAPIError) as fehler:
        auslesung(sitzung, bestand, **angaben)
    assert constraint_name(fehler.value) == regel


@pytest.mark.parametrize(
    ("fremd", "regel"),
    [
        ("akte", "fk_auslesung_haushalt_id_akte"),
        ("dokument", "fk_auslesung_akte_id_akte_dokument"),
        ("benutzer", "fk_auslesung_benutzer_id_benutzer"),
    ],
)
def test_alles_aus_derselben_akte_und_demselben_haushalt(
    sitzung: Session, bestand: Bestand, fremd: str, regel: str
) -> None:
    anderer = neuer_bestand(sitzung)
    angaben = {fremd: getattr(anderer, fremd)}
    if fremd == "akte":
        angaben["dokument"] = anderer.dokument
    with pytest.raises(DBAPIError) as fehler:
        auslesung(sitzung, bestand, **angaben)
    assert constraint_name(fehler.value) == regel


@pytest.mark.parametrize("tabelle", ["dokument", "akte"])
def test_verschwindet_mit_dokument_und_akte(
    sitzung: Session, bestand: Bestand, tabelle: str
) -> None:
    auslesung(sitzung, bestand)
    vorher = _anzahl(sitzung)
    if tabelle == "akte":
        sitzung.execute(text("DELETE FROM akte_dokument WHERE akte_id = :a"), {"a": bestand.akte})
    sitzung.execute(
        text(f"DELETE FROM {tabelle} WHERE id = :i"),  # noqa: S608
        {"i": getattr(bestand, tabelle)},
    )
    assert _anzahl(sitzung) == vorher - 1


def test_rechte_der_laufzeitrolle(owner_engine: Engine) -> None:
    for recht in RECHTE:
        zeilen = katalog(
            owner_engine,
            "SELECT has_table_privilege(:rolle, 'public.auslesung', :recht)",
            rolle=APP_ROLE,
            recht=recht,
        )
        assert zeilen == [(recht in {"SELECT", "INSERT", "DELETE"},)], recht
    aenderbar = katalog(
        owner_engine,
        "SELECT column_name FROM information_schema.column_privileges"
        " WHERE table_name = 'auslesung' AND grantee = :rolle AND privilege_type = 'UPDATE'"
        " ORDER BY column_name",
        rolle=APP_ROLE,
    )
    assert [s for (s,) in aenderbar] == ["ergebnis", "schluesselversion"]


def _rueckweg(owner: Engine) -> None:
    with owner.begin() as verbindung:
        command.downgrade(alembic_config(verbindung), "0041")


def test_rueckweg_ohne_ergebnis(admin_url: URL) -> None:
    with neue_testdatenbank(admin_url) as datenbank:
        owner = erzeuge_engine(datenbank.owner_url)
        try:
            _rueckweg(owner)
            assert katalog(owner, "SELECT to_regclass('public.auslesung') IS NULL") == [(True,)]
            migriere(datenbank.owner_url)
            assert katalog(owner, "SELECT version_num FROM alembic_version") == [(HEAD,)]
        finally:
            owner.dispose()


def test_rueckweg_bricht_ab_statt_zu_loeschen(admin_url: URL) -> None:
    with neue_testdatenbank(admin_url) as datenbank:
        owner = erzeuge_engine(datenbank.owner_url)
        try:
            with Session(owner) as sitzung:
                auslesung(sitzung, neuer_bestand(sitzung))
                sitzung.commit()
            with pytest.raises(DBAPIError) as fehler:
                _rueckweg(owner)
            assert sqlstate(fehler.value) == "55000"
            assert katalog(owner, "SELECT version_num FROM alembic_version") == [(HEAD,)]
        finally:
            owner.dispose()
