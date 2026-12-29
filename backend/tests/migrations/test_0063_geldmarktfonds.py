# SPDX-License-Identifier: AGPL-3.0-or-later
"""Migration 0063: Geldmarktfonds als Konto (Fachkonzept Kap. 4.5, 5.11, 8; E-84).

Geprüft werden Regeln, Rechte der Laufzeitrolle und der Rückweg. Alle Daten sind erfunden.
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
    roh_haushalt,
    sqlstate,
)
from tests.migrations.test_0008_dokumente import RECHTE, katalog
from tests.migrations.test_0043_konten import TEXT, bankkonto, einfuegen
from tests.migrations.test_0057_unterkonten import lauf


@pytest.fixture
def sitzung(owner_engine: Engine) -> Iterator[Session]:
    with Session(owner_engine) as sitzung:
        yield sitzung
        sitzung.rollback()


def zeile(haushalt: uuid.UUID, konto: uuid.UUID, **werte: object) -> dict[str, object]:
    return {
        "haushalt_id": haushalt,
        "bankkonto_id": konto,
        "datei_id": uuid.uuid4(),
        "merkmal": TEXT,
        "schluesselversion": 1,
        **werte,
    }


def test_neue_werte_und_gemerkte_zeilen(sitzung: Session) -> None:
    haushalt = roh_haushalt(sitzung)
    konto = bankkonto(sitzung, haushalt, art="geldmarktfonds")
    lauf(sitzung, haushalt, konto, format="revolut_geldmarkt")
    einfuegen(sitzung, "fonds_zeile", zeile(haushalt, konto))


def test_regeln_der_gemerkten_zeilen(sitzung: Session) -> None:
    haushalt, anderer = roh_haushalt(sitzung), roh_haushalt(sitzung)
    konto = bankkonto(sitzung, haushalt)
    for werte, name in (
        (zeile(haushalt, konto, schluesselversion=0), "ck_fonds_zeile_schluesselversion"),
        (zeile(anderer, konto), "fk_fonds_zeile_bankkonto_id_bankkonto"),
    ):
        with pytest.raises(DBAPIError) as fehler, sitzung.begin_nested():
            einfuegen(sitzung, "fonds_zeile", werte)
        assert constraint_name(fehler.value) == name


def test_rechte(owner_engine: Engine) -> None:
    with owner_engine.connect() as verbindung:
        erlaubt = {
            recht
            for recht in RECHTE
            if verbindung.scalar(
                text("SELECT has_table_privilege(:rolle, 'fonds_zeile', :recht)"),
                {"rolle": APP_ROLE, "recht": recht},
            )
        }
        aenderbar = set(
            verbindung.scalars(
                text(
                    "SELECT attname FROM pg_attribute WHERE attrelid = 'fonds_zeile'::regclass"
                    " AND attnum > 0 AND NOT attisdropped"
                    " AND has_column_privilege(:rolle, attrelid, attnum, 'UPDATE')"
                ),
                {"rolle": APP_ROLE},
            )
        )
    assert erlaubt == {"SELECT", "INSERT", "DELETE"}
    assert aenderbar == {"merkmal", "schluesselversion"}


# --- Rückweg ------------------------------------------------------------------------------------


def _rueckweg(owner: Engine) -> None:
    with owner.begin() as verbindung:
        command.downgrade(alembic_config(verbindung), "0062")


def test_bestand_bleibt(admin_url: URL) -> None:
    with neue_testdatenbank(admin_url) as datenbank:
        owner = erzeuge_engine(datenbank.owner_url)
        try:
            with Session(owner) as sitzung:
                haushalt = roh_haushalt(sitzung)
                lauf(sitzung, haushalt, bankkonto(sitzung, haushalt, art="sparen"))
                sitzung.commit()
            abfrage = "SELECT b.art, i.format FROM bankkonto b JOIN umsatz_import i ON true"
            vorher = katalog(owner, abfrage)
            _rueckweg(owner)
            assert katalog(owner, abfrage) == vorher
            assert katalog(owner, "SELECT to_regclass('fonds_zeile')") == [(None,)]
            migriere(datenbank.owner_url)
            assert katalog(owner, abfrage) == vorher
        finally:
            owner.dispose()


def _mit_konto(sitzung: Session) -> None:
    bankkonto(sitzung, roh_haushalt(sitzung), art="geldmarktfonds")


def _mit_import(sitzung: Session) -> None:
    haushalt = roh_haushalt(sitzung)
    lauf(sitzung, haushalt, bankkonto(sitzung, haushalt), format="revolut_geldmarkt")


@pytest.mark.parametrize("anlegen", [_mit_konto, _mit_import])
def test_rueckweg_nur_ohne_neues(admin_url: URL, anlegen: Callable[[Session], None]) -> None:
    with neue_testdatenbank(admin_url) as datenbank:
        owner = erzeuge_engine(datenbank.owner_url)
        try:
            with Session(owner) as sitzung:
                anlegen(sitzung)
                sitzung.commit()
            with pytest.raises(DBAPIError) as fehler:
                _rueckweg(owner)
            assert sqlstate(fehler.value) == "55000"
            assert katalog(owner, "SELECT version_num FROM alembic_version") == [(HEAD,)]
        finally:
            owner.dispose()
