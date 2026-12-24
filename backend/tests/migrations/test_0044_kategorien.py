# SPDX-License-Identifier: AGPL-3.0-or-later
"""Migration 0044: Kategorien, Regeln und Budgets (Fachkonzept Kap. 4.5, 11.1; E-68).

Geprüft werden die Regeln der Tabellen, die Summe der Kategorien eines Umsatzes, die Rechte der
Laufzeitrolle und der Rückweg. Alle Daten sind erfunden.
"""

import uuid
from collections.abc import Iterator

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
from tests.migrations.test_0043_konten import TEXT, bankkonto, einfuegen, umsatz


def kategorie(sitzung: Session, haushalt: uuid.UUID, **werte: object) -> uuid.UUID:
    return einfuegen(
        sitzung,
        "kategorie",
        {
            "haushalt_id": haushalt,
            "eigentuemer_id": person(sitzung, haushalt),
            "name": TEXT,
            "schluesselversion": 1,
            "richtung": "ausgabe",
        }
        | werte,
    )


def regel(sitzung: Session, haushalt: uuid.UUID, **werte: object) -> uuid.UUID:
    return einfuegen(
        sitzung,
        "kategorie_regel",
        {
            "haushalt_id": haushalt,
            "eigentuemer_id": person(sitzung, haushalt),
            "kategorie_id": kategorie(sitzung, haushalt),
            "suchtext": TEXT,
            "schluesselversion": 1,
            "sucht_in": "beides",
            "reihenfolge": 1,
        }
        | werte,
    )


def teil(sitzung: Session, umsatz_id: uuid.UUID, kategorie_id: uuid.UUID, betrag: str) -> None:
    sitzung.execute(
        text("INSERT INTO umsatz_kategorie VALUES (:umsatz, :kategorie, :betrag)"),
        {"umsatz": umsatz_id, "kategorie": kategorie_id, "betrag": betrag},
    )


def pruefe_jetzt(sitzung: Session) -> None:
    """Zurückgestellte Prüfungen laufen lassen wie am Ende der Transaktion."""
    sitzung.execute(text("SET CONSTRAINTS ALL IMMEDIATE"))
    sitzung.execute(text("SET CONSTRAINTS ALL DEFERRED"))


@pytest.fixture
def sitzung(owner_engine: Engine) -> Iterator[Session]:
    with Session(owner_engine) as sitzung:
        yield sitzung
        sitzung.rollback()


@pytest.fixture
def haushalt(sitzung: Session) -> uuid.UUID:
    return roh_haushalt(sitzung)


def test_regeln_der_tabellen(sitzung: Session, haushalt: uuid.UUID) -> None:
    ziel = kategorie(sitzung, haushalt)
    budget: dict[str, object] = {"kategorie_id": ziel, "monatsbetrag": 5, "gilt_ab": "2026-12-01"}
    einfuegen(sitzung, "budget", budget)
    regel(sitzung, haushalt)
    faelle = (
        (lambda: kategorie(sitzung, haushalt, richtung="beides"), "ck_kategorie_richtung"),
        (
            lambda: kategorie(sitzung, haushalt, schluesselversion=0),
            "ck_kategorie_schluesselversion",
        ),
        (
            lambda: kategorie(
                sitzung, haushalt, eigentuemer_id=person(sitzung, roh_haushalt(sitzung))
            ),
            "fk_kategorie_eigentuemer_id_benutzer",
        ),
        (lambda: regel(sitzung, haushalt, sucht_in="betrag"), "ck_kategorie_regel_sucht_in"),
        (lambda: einfuegen(sitzung, "budget", budget), "uq_budget_kategorie_id"),
        (
            lambda: einfuegen(sitzung, "budget", budget | {"gilt_ab": "2026-12-02"}),
            "ck_budget_gilt_ab",
        ),
        (
            lambda: einfuegen(
                sitzung, "budget", budget | {"monatsbetrag": 0, "gilt_ab": "2027-01-01"}
            ),
            "ck_budget_monatsbetrag",
        ),
    )
    for versuch, name in faelle:
        with pytest.raises(DBAPIError) as fehler, sitzung.begin_nested():
            versuch()
        assert constraint_name(fehler.value) == name


def test_teile_ergeben_den_betrag(sitzung: Session, haushalt: uuid.UUID) -> None:
    """Geprüft wird am Ende der Transaktion, beim Anlegen, Ändern und Löschen."""
    ziel = umsatz(sitzung, haushalt, bankkonto(sitzung, haushalt), betrag="-5.00")
    eins, zwei = kategorie(sitzung, haushalt), kategorie(sitzung, haushalt)
    teil(sitzung, ziel, eins, "-2.00")
    teil(sitzung, ziel, zwei, "-3.00")
    pruefe_jetzt(sitzung)

    def fuehre_aus(anweisung: str) -> None:
        sitzung.execute(text(anweisung), {"eins": eins})
        pruefe_jetzt(sitzung)

    for anweisung in (
        "UPDATE umsatz_kategorie SET betrag = betrag - 1 WHERE kategorie_id = :eins",
        "DELETE FROM umsatz_kategorie WHERE kategorie_id = :eins",
    ):
        with pytest.raises(DBAPIError) as fehler, sitzung.begin_nested():
            fuehre_aus(anweisung)
        assert (sqlstate(fehler.value), constraint_name(fehler.value)) == (
            "23514",
            "umsatz_kategorie_summe",
        )
    sitzung.execute(text("DELETE FROM umsatz_kategorie WHERE umsatz_id = :id"), {"id": ziel})
    pruefe_jetzt(sitzung)


@pytest.mark.parametrize(
    ("tabelle", "aenderbar"),
    [
        ("kategorie", "ausgeblendet name schluesselversion"),
        ("umsatz_kategorie", ""),
        ("kategorie_regel", "kategorie_id reihenfolge schluesselversion sucht_in suchtext"),
        ("budget", "monatsbetrag"),
    ],
)
def test_rechte_der_laufzeitrolle(owner_engine: Engine, tabelle: str, aenderbar: str) -> None:
    """Lesen, anlegen und löschen; ändern nur, was sich ändern darf."""
    for recht in RECHTE:
        zeilen = katalog(
            owner_engine,
            "SELECT has_table_privilege(:rolle, :tabelle, :recht)",
            rolle=APP_ROLE,
            tabelle=f"public.{tabelle}",
            recht=recht,
        )
        assert zeilen == [(recht in {"SELECT", "INSERT", "DELETE"},)], recht
    spalten = katalog(
        owner_engine,
        "SELECT attname FROM pg_attribute WHERE attrelid = CAST(:tabelle AS regclass)"
        " AND attnum > 0 AND NOT attisdropped"
        " AND has_column_privilege(:rolle, attrelid, attnum, 'UPDATE') ORDER BY attname",
        rolle=APP_ROLE,
        tabelle=f"public.{tabelle}",
    )
    assert [spalte for (spalte,) in spalten] == aenderbar.split()


def _rueckweg(owner: Engine) -> None:
    with owner.begin() as verbindung:
        command.downgrade(alembic_config(verbindung), "0043")


def test_rueckweg(admin_url: URL) -> None:
    """Leer geht der Rückweg, mit einer Kategorie bricht er ab."""
    with neue_testdatenbank(admin_url) as datenbank:
        owner = erzeuge_engine(datenbank.owner_url)
        try:
            _rueckweg(owner)
            assert katalog(
                owner,
                "SELECT count(*) FROM information_schema.tables WHERE table_name IN"
                " ('kategorie', 'umsatz_kategorie', 'kategorie_regel', 'budget')",
            ) == [(0,)]
            migriere(datenbank.owner_url)
            with Session(owner) as sitzung:
                kategorie(sitzung, roh_haushalt(sitzung))
                sitzung.commit()
            with pytest.raises(DBAPIError) as fehler:
                _rueckweg(owner)
            assert sqlstate(fehler.value) == "55000"
            assert katalog(owner, "SELECT version_num FROM alembic_version") == [(HEAD,)]
        finally:
            owner.dispose()
