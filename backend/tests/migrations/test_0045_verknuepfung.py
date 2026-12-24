# SPDX-License-Identifier: AGPL-3.0-or-later
"""Migration 0045: verknüpfte Zahlungen und Umbuchungen (Fachkonzept Kap. 4.5, 11.1; E-68).

Alle Daten sind erfunden.
"""

import uuid
from collections.abc import Iterator
from datetime import date
from decimal import Decimal

import pytest
from alembic import command
from sqlalchemy import URL, Engine, text
from sqlalchemy.exc import DBAPIError
from sqlalchemy.orm import Session

from app.kern.db import erzeuge_engine
from app.kern.db.bootstrap import APP_ROLE
from app.kern.ledger import PostingEingabe, buche
from tests.datenbank import (
    HEAD,
    alembic_config,
    constraint_name,
    migriere,
    neue_testdatenbank,
    roh_haushalt,
    roh_konto,
    sqlstate,
)
from tests.migrations.test_0008_dokumente import RECHTE, katalog
from tests.migrations.test_0043_konten import bankkonto, umsatz


def verbinde(sitzung: Session, abgang: uuid.UUID, zugang: uuid.UUID) -> None:
    sitzung.execute(
        text("INSERT INTO umbuchung (abgang_id, zugang_id) VALUES (:ab, :zu)"),
        {"ab": abgang, "zu": zugang},
    )


@pytest.fixture
def sitzung(owner_engine: Engine) -> Iterator[Session]:
    with Session(owner_engine) as sitzung:
        yield sitzung
        sitzung.rollback()


@pytest.fixture
def umsaetze(sitzung: Session) -> list[uuid.UUID]:
    haushalt = roh_haushalt(sitzung)
    konto = bankkonto(sitzung, haushalt)
    return [umsatz(sitzung, haushalt, konto) for _ in range(3)]


def test_umsatz_in_hoechstens_einer_umbuchung(sitzung: Session, umsaetze: list[uuid.UUID]) -> None:
    eins, zwei, drei = umsaetze
    verbinde(sitzung, eins, zwei)
    for ab, zu, regel in (
        (eins, drei, "pk_umbuchung"),
        (drei, zwei, "uq_umbuchung_zugang_id"),
    ):
        with pytest.raises(DBAPIError) as fehler, sitzung.begin_nested():
            verbinde(sitzung, ab, zu)
        assert constraint_name(fehler.value) == regel


def test_buchung_an_hoechstens_einem_umsatz(sitzung: Session) -> None:
    haushalt = roh_haushalt(sitzung)
    konto = bankkonto(sitzung, haushalt)
    konten = [roh_konto(sitzung, haushalt) for _ in range(2)]
    buchung = buche(
        sitzung,
        haushalt_id=haushalt,
        art="konten.einnahme",
        wertstellung=date(2026, 12, 2),
        postings=[PostingEingabe(konten[0], Decimal(5)), PostingEingabe(konten[1], Decimal(-5))],
    )
    anweisung = text(
        "INSERT INTO umsatz_verknuepfung (umsatz_id, buchung_id, quelle, ziel)"
        " VALUES (:umsatz, :buchung, 'a.b', 'x')"
    )
    eins, zwei = umsatz(sitzung, haushalt, konto), umsatz(sitzung, haushalt, konto)
    sitzung.execute(anweisung, {"umsatz": eins, "buchung": buchung.id})
    with pytest.raises(DBAPIError) as fehler:
        sitzung.execute(anweisung, {"umsatz": zwei, "buchung": buchung.id})
    assert constraint_name(fehler.value) == "uq_umsatz_verknuepfung_buchung_id"


@pytest.mark.parametrize("tabelle", ["umsatz_verknuepfung", "umbuchung"])
def test_rechte_der_laufzeitrolle(owner_engine: Engine, tabelle: str) -> None:
    """Lesen, anlegen und löschen, nie ändern."""
    for recht in RECHTE:
        zeilen = katalog(
            owner_engine,
            "SELECT has_table_privilege(:rolle, :tabelle, :recht)",
            rolle=APP_ROLE,
            tabelle=f"public.{tabelle}",
            recht=recht,
        )
        assert zeilen == [(recht in {"SELECT", "INSERT", "DELETE"},)], recht
    assert katalog(
        owner_engine,
        "SELECT has_any_column_privilege(:rolle, :tabelle, 'UPDATE')",
        rolle=APP_ROLE,
        tabelle=f"public.{tabelle}",
    ) == [(False,)]


def _rueckweg(owner: Engine) -> None:
    with owner.begin() as verbindung:
        command.downgrade(alembic_config(verbindung), "0044")


def test_rueckweg(admin_url: URL) -> None:
    """Leer geht der Rückweg, mit einer Umbuchung bricht er ab."""
    with neue_testdatenbank(admin_url) as datenbank:
        owner = erzeuge_engine(datenbank.owner_url)
        try:
            _rueckweg(owner)
            assert katalog(
                owner,
                "SELECT count(*) FROM information_schema.tables"
                " WHERE table_name IN ('umsatz_verknuepfung', 'umbuchung')",
            ) == [(0,)]
            migriere(datenbank.owner_url)
            with Session(owner) as sitzung:
                haushalt = roh_haushalt(sitzung)
                konto = bankkonto(sitzung, haushalt)
                verbinde(
                    sitzung, umsatz(sitzung, haushalt, konto), umsatz(sitzung, haushalt, konto)
                )
                sitzung.commit()
            with pytest.raises(DBAPIError) as fehler:
                _rueckweg(owner)
            assert sqlstate(fehler.value) == "55000"
            assert katalog(owner, "SELECT version_num FROM alembic_version") == [(HEAD,)]
        finally:
            owner.dispose()
