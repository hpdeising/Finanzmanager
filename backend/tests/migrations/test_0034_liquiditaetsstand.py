# SPDX-License-Identifier: AGPL-3.0-or-later
"""Migration 0034: Liquiditätsstände des Moduls Liquidität (Fachkonzept Kap. 4.5, 11.1; E-61).

Geprüft werden die Regeln der Tabelle ``liquiditaetsstand``, der gemeinsame Haushalt von Stand
und Eigentümer, ein Stand je Eigentümer und Stichtag, die Rechte der Laufzeitrolle und der
Rückweg; das Audit-Log prüfen ``test_0019_audit_log`` und die Tests der API. Die Datenbank sieht
nur Bytes; ob eine Notiz sich öffnen lässt, prüft sie nicht. Alle Daten sind erfunden.
"""

import uuid
from collections.abc import Iterator
from decimal import Decimal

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
from tests.migrations.test_0008_dokumente import RECHTE, anzahl, katalog
from tests.migrations.test_0018_mehrere_benutzer import roh_benutzer

NOTIZ = bytes(40)  # Platzhalter für Nonce, Chiffrat und Tag


def stand(
    sitzung: Session,
    haushalt: uuid.UUID,
    *,
    eigentuemer: uuid.UUID | None = None,
    stichtag: str = "2026-11-30",
    einkommen: Decimal | None = Decimal("350.25"),
    einmalsumme: Decimal | None = None,
    quote: Decimal | None = None,
    notiz: bytes | None = None,
    version: int | None = None,
) -> uuid.UUID:
    """Liquiditätsstand roh einfügen."""
    return sitzung.execute(
        text(
            "INSERT INTO liquiditaetsstand (haushalt_id, eigentuemer_id, stichtag,"
            " pfaendbares_einkommen, einmalsumme, quote_insolvenzplan, notiz, schluesselversion)"
            " VALUES (:h, :e, :stichtag, :einkommen, :einmalsumme, :quote, :notiz, :version)"
            " RETURNING id"
        ),
        {
            "h": haushalt,
            "e": eigentuemer or person(sitzung, haushalt),
            "stichtag": stichtag,
            "einkommen": einkommen,
            "einmalsumme": einmalsumme,
            "quote": quote,
            "notiz": notiz,
            "version": version,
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


def test_stand_mit_allen_angaben(sitzung: Session, haushalt: uuid.UUID) -> None:
    stand(
        sitzung,
        haushalt,
        einmalsumme=Decimal("1200.0001"),
        quote=Decimal(100),
        notiz=NOTIZ,
        version=1,
    )
    stand(sitzung, haushalt, stichtag="2026-12-31", einkommen=Decimal(0), quote=Decimal(0))
    stand(sitzung, haushalt, stichtag="2027-01-31", einkommen=None, notiz=NOTIZ, version=1)
    assert anzahl(sitzung, "liquiditaetsstand") == 3


def test_spalten_sind_numeric_19_4(owner_engine: Engine) -> None:
    zeilen = katalog(
        owner_engine,
        "SELECT attname, format_type(atttypid, atttypmod) FROM pg_attribute"
        " WHERE attrelid = 'public.liquiditaetsstand'::regclass"
        " AND attname IN ('pfaendbares_einkommen', 'einmalsumme', 'quote_insolvenzplan')"
        " ORDER BY attname",
    )
    assert zeilen == [
        ("einmalsumme", "numeric(19,4)"),
        ("pfaendbares_einkommen", "numeric(19,4)"),
        ("quote_insolvenzplan", "numeric(19,4)"),
    ]


@pytest.mark.parametrize(
    ("angaben", "regel"),
    [
        ({"einkommen": Decimal("-0.01")}, "ck_liquiditaetsstand_pfaendbares_einkommen"),
        ({"einmalsumme": Decimal(-1)}, "ck_liquiditaetsstand_einmalsumme"),
        ({"quote": Decimal("-0.0001")}, "ck_liquiditaetsstand_quote_insolvenzplan"),
        ({"quote": Decimal("100.0001")}, "ck_liquiditaetsstand_quote_insolvenzplan"),
        ({"einkommen": None}, "ck_liquiditaetsstand_angabe"),
        ({"notiz": bytes(28), "version": 1}, "ck_liquiditaetsstand_notiz_laenge"),
        ({"notiz": NOTIZ}, "ck_liquiditaetsstand_texte_version"),
        ({"version": 1}, "ck_liquiditaetsstand_texte_version"),
        ({"notiz": NOTIZ, "version": 0}, "ck_liquiditaetsstand_schluesselversion"),
    ],
    ids=[
        "einkommen-negativ",
        "einmalsumme-negativ",
        "quote-negativ",
        "quote-ueber-100",
        "ohne-angabe",
        "notiz-zu-kurz",
        "notiz-ohne-version",
        "version-ohne-notiz",
        "version-null",
    ],
)
def test_regeln_des_stands(
    sitzung: Session, haushalt: uuid.UUID, angaben: dict[str, object], regel: str
) -> None:
    einkommen = angaben.get("einkommen", Decimal("350.25"))
    einmalsumme = angaben.get("einmalsumme")
    quote = angaben.get("quote")
    notiz = angaben.get("notiz")
    version = angaben.get("version")
    assert einkommen is None or isinstance(einkommen, Decimal)
    assert einmalsumme is None or isinstance(einmalsumme, Decimal)
    assert quote is None or isinstance(quote, Decimal)
    assert notiz is None or isinstance(notiz, bytes)
    assert version is None or isinstance(version, int)
    with pytest.raises(DBAPIError) as fehler:
        stand(
            sitzung,
            haushalt,
            einkommen=einkommen,
            einmalsumme=einmalsumme,
            quote=quote,
            notiz=notiz,
            version=version,
        )
    assert sqlstate(fehler.value) == "23514"
    assert constraint_name(fehler.value) == regel


def test_ein_stand_je_eigentuemer_und_stichtag(sitzung: Session, haushalt: uuid.UUID) -> None:
    erika = person(sitzung, haushalt)
    jonas = roh_benutzer(sitzung, haushalt, "jonas", verwalter=False)
    stand(sitzung, haushalt, eigentuemer=erika)
    stand(sitzung, haushalt, eigentuemer=jonas)
    with pytest.raises(DBAPIError) as fehler:
        stand(sitzung, haushalt, eigentuemer=erika, einkommen=None, einmalsumme=Decimal(5))
    assert sqlstate(fehler.value) == "23505"
    assert constraint_name(fehler.value) == "uq_liquiditaetsstand_eigentuemer_id"


def test_eigentuemer_aus_demselben_haushalt(sitzung: Session, haushalt: uuid.UUID) -> None:
    fremd = person(sitzung, roh_haushalt(sitzung))
    with pytest.raises(DBAPIError) as fehler:
        stand(sitzung, haushalt, eigentuemer=fremd)
    assert sqlstate(fehler.value) == "23503"
    assert constraint_name(fehler.value) == "fk_liquiditaetsstand_eigentuemer_id_benutzer"


def test_rechte_der_laufzeitrolle(owner_engine: Engine) -> None:
    """Anlegen, lesen und löschen; ändern nur die Angaben, nie Haushalt oder Eigentümer."""
    erlaubt = {"SELECT", "INSERT", "DELETE"}
    for recht in RECHTE:
        zeilen = katalog(
            owner_engine,
            "SELECT has_table_privilege(:rolle, 'public.liquiditaetsstand', :recht)",
            rolle=APP_ROLE,
            recht=recht,
        )
        assert zeilen == [(recht in erlaubt,)], recht
    spalten = katalog(
        owner_engine,
        "SELECT attname FROM pg_attribute"
        " WHERE attrelid = 'public.liquiditaetsstand'::regclass"
        " AND attnum > 0 AND NOT attisdropped"
        " AND has_column_privilege(:rolle, attrelid, attnum, 'UPDATE') ORDER BY attname",
        rolle=APP_ROLE,
    )
    assert [spalte for (spalte,) in spalten] == [
        "einmalsumme",
        "notiz",
        "pfaendbares_einkommen",
        "quote_insolvenzplan",
        "schluesselversion",
        "stichtag",
    ]


def _rueckweg(owner: Engine) -> None:
    with owner.begin() as verbindung:
        command.downgrade(alembic_config(verbindung), "0033")


def test_rueckweg_ohne_staende(admin_url: URL) -> None:
    with neue_testdatenbank(admin_url) as datenbank:
        owner = erzeuge_engine(datenbank.owner_url)
        try:
            _rueckweg(owner)
            assert katalog(
                owner,
                "SELECT count(*) FROM information_schema.tables"
                " WHERE table_name = 'liquiditaetsstand'",
            ) == [(0,)]
            migriere(datenbank.owner_url)
            assert katalog(owner, "SELECT version_num FROM alembic_version") == [(HEAD,)]
        finally:
            owner.dispose()


def test_rueckweg_bricht_ab_solange_ein_stand_besteht(admin_url: URL) -> None:
    with neue_testdatenbank(admin_url) as datenbank:
        owner = erzeuge_engine(datenbank.owner_url)
        try:
            with Session(owner) as sitzung:
                stand(sitzung, roh_haushalt(sitzung))
                sitzung.commit()
            with pytest.raises(DBAPIError) as fehler:
                _rueckweg(owner)
            assert sqlstate(fehler.value) == "55000"
            assert katalog(owner, "SELECT version_num FROM alembic_version") == [(HEAD,)]
        finally:
            owner.dispose()
