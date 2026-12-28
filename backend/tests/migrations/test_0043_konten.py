# SPDX-License-Identifier: AGPL-3.0-or-later
"""Migration 0043: Konten und Umsätze des Moduls Konten (Fachkonzept Kap. 4.5, 11.1; E-68).

Geprüft werden die Regeln der Tabellen, der gemeinsame Haushalt, die Rechte der Laufzeitrolle und
der Rückweg. Alle Daten sind erfunden.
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
    roh_konto,
    sqlstate,
)
from tests.migrations.test_0008_dokumente import RECHTE, katalog

TEXT = bytes(40)  # Platzhalter für Nonce, Chiffrat und Tag


def einfuegen(sitzung: Session, tabelle: str, werte: dict[str, object]) -> uuid.UUID:
    spalten = ", ".join(werte)
    platzhalter = ", ".join(f":{name}" for name in werte)
    return sitzung.execute(
        text(f"INSERT INTO {tabelle} ({spalten}) VALUES ({platzhalter}) RETURNING id"),  # noqa: S608 - feste Namen aus diesem Test
        werte,
    ).scalar_one()


def bankkonto(sitzung: Session, haushalt: uuid.UUID, **werte: object) -> uuid.UUID:
    return einfuegen(
        sitzung,
        "bankkonto",
        {
            "haushalt_id": haushalt,
            "eigentuemer_id": person(sitzung, haushalt),
            "art": "giro",
            "name": TEXT,
            "schluesselversion": 1,
            "anfangsbestand": 0,
            "anfang_am": "2026-12-01",
            "konto_id": roh_konto(sitzung, haushalt),
        }
        | werte,
    )


def umsatz(sitzung: Session, haushalt: uuid.UUID, konto: uuid.UUID, **werte: object) -> uuid.UUID:
    return einfuegen(
        sitzung,
        "umsatz",
        {
            "haushalt_id": haushalt,
            "bankkonto_id": konto,
            "buchungstag": "2026-12-02",
            "betrag": -5,
            "herkunft": "hand",
            "stand": "storniert",
        }
        | werte,
    )


@pytest.fixture
def sitzung(owner_engine: Engine) -> Iterator[Session]:
    with Session(owner_engine) as sitzung:
        yield sitzung
        sitzung.rollback()


@pytest.fixture
def haushalt(sitzung: Session) -> uuid.UUID:
    return roh_haushalt(sitzung)


@pytest.mark.parametrize(
    ("werte", "regel"),
    [
        ({"art": "festgeld"}, "ck_bankkonto_art"),
        ({"anfangsbestand": 5}, "ck_bankkonto_anfang_gebucht"),
        ({"geschlossen_am": "2026-11-30"}, "ck_bankkonto_geschlossen_am"),
        ({"schluesselversion": 0}, "ck_bankkonto_schluesselversion"),
    ],
)
def test_regeln_des_kontos(
    sitzung: Session, haushalt: uuid.UUID, werte: dict[str, object], regel: str
) -> None:
    with pytest.raises(DBAPIError) as fehler:
        bankkonto(sitzung, haushalt, **werte)
    assert (sqlstate(fehler.value), constraint_name(fehler.value)) == ("23514", regel)


def test_eigentuemer_aus_demselben_haushalt(sitzung: Session, haushalt: uuid.UUID) -> None:
    fremd = person(sitzung, roh_haushalt(sitzung))
    with pytest.raises(DBAPIError) as fehler:
        bankkonto(sitzung, haushalt, eigentuemer_id=fremd)
    assert constraint_name(fehler.value) == "fk_bankkonto_eigentuemer_id_benutzer"


@pytest.mark.parametrize(
    ("werte", "regel"),
    [
        ({"betrag": 0}, "ck_umsatz_betrag"),
        ({"herkunft": "import"}, "ck_umsatz_import"),
        ({"stand": "gebucht"}, "ck_umsatz_gebucht"),
        ({"stand": "offen"}, "ck_umsatz_stand"),
        ({"position": 1}, "ck_umsatz_position"),
        ({"notiz": TEXT}, "ck_umsatz_texte_version"),
        ({"schluesselversion": 1}, "ck_umsatz_texte_version"),
    ],
)
def test_regeln_des_umsatzes(
    sitzung: Session, haushalt: uuid.UUID, werte: dict[str, object], regel: str
) -> None:
    konto = bankkonto(sitzung, haushalt)
    umsatz(sitzung, haushalt, konto, gegenueber=TEXT, schluesselversion=1)
    with pytest.raises(DBAPIError) as fehler:
        umsatz(sitzung, haushalt, konto, **werte)
    assert (sqlstate(fehler.value), constraint_name(fehler.value)) == ("23514", regel)


def test_import_gehoert_zum_selben_haushalt(sitzung: Session, haushalt: uuid.UUID) -> None:
    """Seit E-78 darf der Umsatz in einem anderen Konto stehen, weil er in einen Topf wandert."""
    eins, zwei = bankkonto(sitzung, haushalt), bankkonto(sitzung, haushalt)
    fremd = roh_haushalt(sitzung)
    lauf = einfuegen(
        sitzung,
        "umsatz_import",
        {
            "haushalt_id": haushalt,
            "bankkonto_id": eins,
            "format": "csv",
            "zeilen": 1,
            "von": "2026-12-02",
            "bis": "2026-12-02",
            "datei_id": uuid.uuid4(),
        },
    )
    umsatz(sitzung, haushalt, eins, herkunft="import", import_id=lauf, position=1)
    umsatz(sitzung, haushalt, zwei, herkunft="import", import_id=lauf, position=1)
    anderes = bankkonto(sitzung, fremd)
    with pytest.raises(DBAPIError) as fehler:
        umsatz(sitzung, fremd, anderes, herkunft="import", import_id=lauf, position=1)
    assert constraint_name(fehler.value) == "fk_umsatz_import_id_umsatz_import"


@pytest.mark.parametrize(
    ("tabelle", "aenderbar"),
    [
        (
            "bankkonto",
            # Die drei Angaben zum bekannten Stand seit E-76, das Hauptkonto seit E-78.
            "anfang_am anfang_buchung_id anfangsbestand art bank bekannt_am bekannt_offen"
            " bekannter_stand geschlossen_am hauptkonto_id iban name"
            " schluesselversion sichtbar",
        ),
        ("umsatz_import", ""),
        (
            "umsatz",
            # gleicht_id seit den Dubletten mit Verweis, nach_stand seit E-76; Beginn, Gebühr,
            # Merkmal und Umschichtung seit E-78,
            # die Gegenseite seit E-80.
            "begonnen_am buchung_id gebuehr gegen_iban gegenseite_id gegenueber gleicht_id merkmal"
            " nach_stand notiz schluesselversion stand umgeschichtet verwendungszweck"
            " war_umgeschichtet",
        ),
    ],
)
def test_rechte_der_laufzeitrolle(owner_engine: Engine, tabelle: str, aenderbar: str) -> None:
    """Lesen und anlegen; Haushalt, Konto, Tag und Betrag ändern sich nie. Löschen lässt sich seit
    E-80 nur ein leeres Konto (Migration 0059)."""
    erlaubt = {"SELECT", "INSERT"} | ({"DELETE"} if tabelle == "bankkonto" else set[str]())
    for recht in RECHTE:
        zeilen = katalog(
            owner_engine,
            "SELECT has_table_privilege(:rolle, :tabelle, :recht)",
            rolle=APP_ROLE,
            tabelle=f"public.{tabelle}",
            recht=recht,
        )
        assert zeilen == [(recht in erlaubt,)], recht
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
        command.downgrade(alembic_config(verbindung), "0042")


def test_rueckweg(admin_url: URL) -> None:
    """Leer geht der Rückweg, mit einem Konto bricht er ab."""
    with neue_testdatenbank(admin_url) as datenbank:
        owner = erzeuge_engine(datenbank.owner_url)
        try:
            _rueckweg(owner)
            assert katalog(
                owner,
                "SELECT count(*) FROM information_schema.tables"
                " WHERE table_name IN ('bankkonto', 'umsatz', 'umsatz_import')",
            ) == [(0,)]
            migriere(datenbank.owner_url)
            with Session(owner) as sitzung:
                bankkonto(sitzung, roh_haushalt(sitzung))
                sitzung.commit()
            with pytest.raises(DBAPIError) as fehler:
                _rueckweg(owner)
            assert sqlstate(fehler.value) == "55000"
            assert katalog(owner, "SELECT version_num FROM alembic_version") == [(HEAD,)]
        finally:
            owner.dispose()
