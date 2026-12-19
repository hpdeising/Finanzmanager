# SPDX-License-Identifier: AGPL-3.0-or-later
"""Migration 0036: Festschreibung (Fachkonzept Kap. 4.5, 5.2 Schritt 7; E-25, E-28).

Geprüft werden die Regeln der Tabellen ``festschreibung`` und ``festschreibung_buchung``:
streng steigende Stichtage je Akte, nur nicht stornierbare Buchungen am Stichtag, Korrekturen
nur für eine frühere Festschreibung derselben Akte, keine Änderung, kein Löschen. Dazu die
Rechte der Laufzeitrolle (nur anhängend) und der Rückweg; das Audit-Log prüft
``test_0019_audit_log``. Alle Daten sind erfunden.
"""

import uuid
from collections.abc import Iterator
from datetime import date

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
    roh_buchung,
    roh_haushalt,
    roh_konto,
    roh_postings,
    sqlstate,
)
from tests.migrations.test_0008_dokumente import RECHTE, katalog, roh_akte

MAERZ = date(2024, 3, 31)
JUNI = date(2024, 6, 30)


def festschreibung(sitzung: Session, akte: uuid.UUID, stichtag: date) -> uuid.UUID:
    return sitzung.execute(
        text("INSERT INTO festschreibung (akte_id, stichtag) VALUES (:a, :s) RETURNING id"),
        {"a": akte, "s": stichtag},
    ).scalar_one()


def verknuepfe(
    sitzung: Session,
    festschreibung_id: uuid.UUID,
    buchung_id: uuid.UUID,
    korrigiert: uuid.UUID | None = None,
) -> None:
    sitzung.execute(
        text(
            "INSERT INTO festschreibung_buchung (festschreibung_id, buchung_id, korrigiert)"
            " VALUES (:f, :b, :k)"
        ),
        {"f": festschreibung_id, "b": buchung_id, "k": korrigiert},
    )


def buchung(
    sitzung: Session,
    haushalt: uuid.UUID,
    stichtag: date,
    *,
    buchungsdatum: date | None = None,
    stornierbar: bool = False,
) -> uuid.UUID:
    return roh_buchung(
        sitzung,
        haushalt,
        art="verbindlichkeiten.zinslauf",
        wertstellung=stichtag,
        buchungsdatum=buchungsdatum,
        stornierbar=stornierbar,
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
def akte(sitzung: Session, haushalt: uuid.UUID) -> uuid.UUID:
    return roh_akte(sitzung, haushalt)


def _abgelehnt(fehler: pytest.ExceptionInfo[DBAPIError], zustand: str, regel: str) -> None:
    assert sqlstate(fehler.value) == zustand
    assert constraint_name(fehler.value) == regel


def test_stichtage_steigen_je_akte(sitzung: Session, haushalt: uuid.UUID, akte: uuid.UUID) -> None:
    festschreibung(sitzung, akte, MAERZ)
    festschreibung(sitzung, roh_akte(sitzung, haushalt), MAERZ)
    festschreibung(sitzung, akte, JUNI)
    for stichtag in (JUNI, MAERZ, date(2024, 5, 31)):
        sitzung.execute(text("SAVEPOINT vorher"))
        with pytest.raises(DBAPIError) as fehler:
            festschreibung(sitzung, akte, stichtag)
        _abgelehnt(fehler, "23514", "festschreibung_stichtag_steigt")
        sitzung.execute(text("ROLLBACK TO SAVEPOINT vorher"))


def test_buchung_am_stichtag_nicht_stornierbar(
    sitzung: Session, haushalt: uuid.UUID, akte: uuid.UUID
) -> None:
    fest = festschreibung(sitzung, akte, MAERZ)
    verknuepfe(sitzung, fest, buchung(sitzung, haushalt, MAERZ))


@pytest.mark.parametrize(
    "angaben",
    [
        {"stornierbar": True},
        {"buchungsdatum": date(2024, 4, 2)},
    ],
    ids=["stornierbar", "buchungsdatum"],
)
def test_andere_buchung_abgelehnt(
    sitzung: Session, haushalt: uuid.UUID, akte: uuid.UUID, angaben: dict[str, object]
) -> None:
    fest = festschreibung(sitzung, akte, MAERZ)
    fremd = buchung(sitzung, haushalt, MAERZ, **angaben)  # pyright: ignore[reportArgumentType]
    with pytest.raises(DBAPIError) as fehler:
        verknuepfe(sitzung, fest, fremd)
    _abgelehnt(fehler, "23514", "festschreibung_buchung_art")


def test_buchung_an_anderem_tag_abgelehnt(
    sitzung: Session, haushalt: uuid.UUID, akte: uuid.UUID
) -> None:
    fest = festschreibung(sitzung, akte, MAERZ)
    with pytest.raises(DBAPIError) as fehler:
        verknuepfe(sitzung, fest, buchung(sitzung, haushalt, date(2024, 3, 30)))
    _abgelehnt(fehler, "23514", "festschreibung_buchung_art")


def test_korrektur_nur_einer_frueheren_festschreibung_derselben_akte(
    sitzung: Session, haushalt: uuid.UUID, akte: uuid.UUID
) -> None:
    erste = festschreibung(sitzung, akte, MAERZ)
    zweite = festschreibung(sitzung, akte, JUNI)
    fremde = festschreibung(sitzung, roh_akte(sitzung, haushalt), MAERZ)
    verknuepfe(sitzung, zweite, buchung(sitzung, haushalt, JUNI), korrigiert=erste)
    for korrigiert in (zweite, fremde):
        sitzung.execute(text("SAVEPOINT vorher"))
        with pytest.raises(DBAPIError) as fehler:
            verknuepfe(sitzung, zweite, buchung(sitzung, haushalt, JUNI), korrigiert=korrigiert)
        _abgelehnt(fehler, "23514", "festschreibung_buchung_korrigiert")
        sitzung.execute(text("ROLLBACK TO SAVEPOINT vorher"))


def test_eine_buchung_gehoert_zu_einer_festschreibung(
    sitzung: Session, haushalt: uuid.UUID, akte: uuid.UUID
) -> None:
    fest = festschreibung(sitzung, akte, MAERZ)
    gebucht = buchung(sitzung, haushalt, MAERZ)
    verknuepfe(sitzung, fest, gebucht)
    with pytest.raises(DBAPIError) as fehler:
        verknuepfe(sitzung, fest, gebucht)
    assert sqlstate(fehler.value) == "23505"


@pytest.mark.parametrize(
    ("tabelle", "anweisung"),
    [
        ("festschreibung", "UPDATE festschreibung SET stichtag = stichtag + 1"),
        ("festschreibung", "DELETE FROM festschreibung"),
        ("festschreibung", "TRUNCATE festschreibung CASCADE"),
        ("festschreibung_buchung", "UPDATE festschreibung_buchung SET korrigiert = NULL"),
        ("festschreibung_buchung", "DELETE FROM festschreibung_buchung"),
        ("festschreibung_buchung", "TRUNCATE festschreibung_buchung"),
    ],
    ids=["update", "delete", "truncate", "buchung-update", "buchung-delete", "buchung-truncate"],
)
def test_unveraenderlich(
    sitzung: Session, haushalt: uuid.UUID, akte: uuid.UUID, tabelle: str, anweisung: str
) -> None:
    fest = festschreibung(sitzung, akte, MAERZ)
    gebucht = buchung(sitzung, haushalt, MAERZ)
    roh_postings(
        sitzung,
        gebucht,
        [
            (roh_konto(sitzung, haushalt, "test.soll"), "1.00"),
            (roh_konto(sitzung, haushalt, "test.haben"), "-1.00"),
        ],
    )
    verknuepfe(sitzung, fest, gebucht)
    # Aufgeschobene Trigger vorher auslösen; sonst verweigert PostgreSQL TRUNCATE schon vorher.
    sitzung.execute(text("SET CONSTRAINTS ALL IMMEDIATE"))
    with pytest.raises(DBAPIError) as fehler:
        sitzung.execute(text(anweisung))
    _abgelehnt(fehler, "23001", f"{tabelle}_unveraenderlich")


@pytest.mark.parametrize("tabelle", ["festschreibung", "festschreibung_buchung"])
def test_nur_anhaengend(owner_engine: Engine, tabelle: str) -> None:
    """Die Laufzeitrolle liest und legt an; ändern und löschen kann sie nichts (Kap. 4.5)."""
    erlaubt = {"SELECT", "INSERT"}
    for recht in RECHTE:
        zeilen = katalog(
            owner_engine,
            "SELECT has_table_privilege(:rolle, :tabelle, :recht)",
            rolle=APP_ROLE,
            tabelle=f"public.{tabelle}",
            recht=recht,
        )
        assert zeilen == [(recht in erlaubt,)], recht


def _rueckweg(owner: Engine) -> None:
    with owner.begin() as verbindung:
        command.downgrade(alembic_config(verbindung), "0035")


def test_rueckweg_ohne_festschreibung(admin_url: URL) -> None:
    with neue_testdatenbank(admin_url) as datenbank:
        owner = erzeuge_engine(datenbank.owner_url)
        try:
            _rueckweg(owner)
            assert katalog(
                owner,
                "SELECT count(*) FROM information_schema.tables"
                " WHERE table_name LIKE 'festschreibung%'",
            ) == [(0,)]
            migriere(datenbank.owner_url)
            assert katalog(owner, "SELECT version_num FROM alembic_version") == [(HEAD,)]
        finally:
            owner.dispose()


def test_rueckweg_bricht_ab_solange_eine_festschreibung_besteht(admin_url: URL) -> None:
    with neue_testdatenbank(admin_url) as datenbank:
        owner = erzeuge_engine(datenbank.owner_url)
        try:
            with Session(owner) as sitzung:
                festschreibung(sitzung, roh_akte(sitzung, roh_haushalt(sitzung)), MAERZ)
                sitzung.commit()
            with pytest.raises(DBAPIError) as fehler:
                _rueckweg(owner)
            assert sqlstate(fehler.value) == "55000"
            assert katalog(owner, "SELECT version_num FROM alembic_version") == [(HEAD,)]
        finally:
            owner.dispose()
