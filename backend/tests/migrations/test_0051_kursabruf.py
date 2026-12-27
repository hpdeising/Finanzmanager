# SPDX-License-Identifier: AGPL-3.0-or-later
"""Migration 0051: Kursabruf im Depot (Fachkonzept Kap. 4.5, 5.7, 11.1; E-73).

Geprüft werden die Regeln der Tabellen, die Rechte der Laufzeitrolle, der Weg vorhandener Kurse
und der Rückweg. Alle Daten sind erfunden.
"""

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
    sqlstate,
)
from tests.migrations.test_0008_dokumente import RECHTE, katalog
from tests.migrations.test_0043_konten import TEXT
from tests.migrations.test_0048_depot import Anlage

AENDERBAR = {
    "kursquelle": "abruf_am abruf_ergebnis abruf_offen abruf_tag adresse ezb_seit geaendert_am"
    " pfad_kurs pfad_tag pfad_waehrung quelle schluessel schluesselversion",
    "kurs_kennung": "boersenplatz kennung name schluesselversion waehrung",
}
PFADE = {"pfad_tag": "tag", "pfad_kurs": "kurs", "pfad_waehrung": "waehrung"}


@pytest.fixture
def anlage(owner_engine: Engine) -> Iterator[Anlage]:
    with Session(owner_engine) as sitzung:
        yield Anlage(sitzung)
        sitzung.rollback()


def _fuege_ein(sitzung: Session, tabelle: str, werte: dict[str, object]) -> None:
    spalten, platz = ", ".join(werte), ", ".join(f":{name}" for name in werte)
    befehl = f"INSERT INTO {tabelle} ({spalten}) VALUES ({platz})"  # noqa: S608 - feste Namen
    sitzung.execute(text(befehl), werte)


def _quelle(anlage: Anlage, **werte: object) -> None:
    grund: dict[str, object] = {
        "benutzer_id": anlage.eigentuemer,
        "quelle": "eodhd",
        "schluessel": TEXT,
        "schluesselversion": 1,
    }
    _fuege_ein(anlage.sitzung, "kursquelle", grund | werte)


def _kurs(anlage: Anlage, **werte: object) -> None:
    grund: dict[str, object] = {"wertpapier_id": anlage.papier, "tag": "2025-01-02", "kurs": 1}
    _fuege_ein(anlage.sitzung, "kurs", grund | werte)


@pytest.mark.parametrize(
    ("werte", "constraint"),
    [
        ({"quelle": "unbekannt"}, "quelle"),
        ({"schluessel": None}, "schluessel"),
        ({"adresse": TEXT}, "adresse"),
        ({"quelle": "eigene", **PFADE}, "adresse"),
        ({"quelle": "eigene", "adresse": TEXT}, "pfade"),
        ({"quelle": "eigene", "adresse": TEXT, **PFADE, "pfad_waehrung": None}, "pfade"),
        ({"pfad_tag": "tag", "pfad_kurs": "kurs", "pfad_waehrung": "waehrung"}, "pfade"),
        ({"abruf_offen": -1}, "abruf_offen"),
        ({"abruf_ergebnis": "ok"}, "abruf"),
        ({"schluesselversion": 0}, "schluesselversion"),
    ],
)
def test_regeln_der_kursquelle(anlage: Anlage, werte: dict[str, object], constraint: str) -> None:
    with pytest.raises(DBAPIError) as fehler:
        _quelle(anlage, **werte)
    assert constraint_name(fehler.value) == f"ck_kursquelle_{constraint}"


def test_eigene_adresse_ohne_schluessel(anlage: Anlage) -> None:
    _quelle(anlage, quelle="eigene", adresse=TEXT, schluessel=None, **PFADE)


@pytest.mark.parametrize(
    ("werte", "constraint"),
    [
        ({"herkunft": "geraten"}, "herkunft"),
        ({"herkunft": "hand", "abgerufen": 0}, "abgerufen"),
        ({"herkunft": "quelle", "abgerufen": 1}, "abgerufen"),
    ],
)
def test_regeln_des_kurses(anlage: Anlage, werte: dict[str, object], constraint: str) -> None:
    with pytest.raises(DBAPIError) as fehler:
        _kurs(anlage, **werte)
    assert constraint_name(fehler.value) == f"ck_kurs_{constraint}"


def test_kennung_je_quelle_einmal(anlage: Anlage) -> None:
    werte: dict[str, object] = {
        "wertpapier_id": anlage.papier,
        "kennung": TEXT,
        "schluesselversion": 1,
        "waehrung": "EUR",
    }
    for quelle in ("eodhd", "eigene"):
        _fuege_ein(anlage.sitzung, "kurs_kennung", werte | {"quelle": quelle})
    with pytest.raises(DBAPIError) as fehler:
        _fuege_ein(anlage.sitzung, "kurs_kennung", werte | {"quelle": "eodhd"})
    assert constraint_name(fehler.value) == "uq_kurs_kennung_wertpapier_id"


@pytest.mark.parametrize("tabelle", sorted(AENDERBAR))
def test_rechte_der_laufzeitrolle(owner_engine: Engine, tabelle: str) -> None:
    """Benutzer, Wertpapier und Quelle einer Kennung bleiben fest."""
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
    assert [spalte for (spalte,) in spalten] == sorted(AENDERBAR[tabelle].split())


def _rueckweg(owner: Engine) -> None:
    with owner.begin() as verbindung:
        command.downgrade(alembic_config(verbindung), "0050")


def test_vorhandene_kurse_und_rueckweg(admin_url: URL) -> None:
    """Alte Kurse bleiben ohne Herkunft; mit einer Einrichtung bricht der Rückweg ab."""
    with neue_testdatenbank(admin_url) as datenbank:
        owner = erzeuge_engine(datenbank.owner_url)
        try:
            _rueckweg(owner)
            with Session(owner) as sitzung:
                anlage = Anlage(sitzung)
                _kurs(anlage)
                sitzung.commit()
                migriere(datenbank.owner_url)
                assert katalog(owner, "SELECT herkunft, abgerufen FROM kurs") == [(None, None)]
                _rueckweg(owner)
                migriere(datenbank.owner_url)
                _quelle(anlage)
                sitzung.commit()
            with pytest.raises(DBAPIError) as fehler:
                _rueckweg(owner)
            assert sqlstate(fehler.value) == "55000"
            assert katalog(owner, "SELECT version_num FROM alembic_version") == [(HEAD,)]
        finally:
            owner.dispose()
