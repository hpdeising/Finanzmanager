# SPDX-License-Identifier: AGPL-3.0-or-later
"""Migration 0054: Kurse in fremder Währung im Depot (Fachkonzept Kap. 4.5, 5.7; E-75).

Geprüft werden Regeln, Rechte der Laufzeitrolle, der Weg vorhandener Kennungen und der Rückweg.
Alle Daten sind erfunden.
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

UMRECHNUNG: dict[str, object] = {
    "herkunft": "quelle",
    "quelle_kurs": "141.12345678901234567",
    "quelle_waehrung": "USD",
    "referenzkurs": "1.25",
    "referenz_tag": "2025-01-02",
}
RECHTE_JE_TABELLE = {
    "kurs_offen": ({"SELECT", "INSERT", "DELETE"}, {"kurs", "waehrung", "vorlaeufig"}),
    "wechselkurs": ({"SELECT", "INSERT"}, set[str]()),
    "wechselkurs_stand": (
        {"SELECT", "INSERT"},
        {"von", "bis", "versuch_tag", "geladen_tag"},
    ),
}


@pytest.fixture
def anlage(owner_engine: Engine) -> Iterator[Anlage]:
    with Session(owner_engine) as sitzung:
        yield Anlage(sitzung)
        sitzung.rollback()


def _fuege_ein(sitzung: Session, tabelle: str, werte: dict[str, object]) -> None:
    spalten, platz = ", ".join(werte), ", ".join(f":{name}" for name in werte)
    befehl = f"INSERT INTO {tabelle} ({spalten}) VALUES ({platz})"  # noqa: S608 - feste Namen
    sitzung.execute(text(befehl), werte)


def _kurs(anlage: Anlage, **werte: object) -> None:
    grund: dict[str, object] = {"wertpapier_id": anlage.papier, "tag": "2025-01-02", "kurs": 1}
    _fuege_ein(anlage.sitzung, "kurs", grund | werte)


def _kennung(anlage: Anlage, **werte: object) -> None:
    grund: dict[str, object] = {
        "wertpapier_id": anlage.papier,
        "quelle": "eodhd",
        "kennung": TEXT,
        "schluesselversion": 1,
    }
    _fuege_ein(anlage.sitzung, "kurs_kennung", grund | werte)


def _verstoss(fehler: pytest.ExceptionInfo[DBAPIError]) -> str | None:
    return constraint_name(fehler.value)


def test_umgerechneter_kurs_bleibt_genau(anlage: Anlage) -> None:
    _kurs(anlage, **UMRECHNUNG, umrechnung_vorlaeufig=True)
    gespeichert = anlage.sitzung.execute(text("SELECT trim_scale(quelle_kurs)::text FROM kurs"))
    assert gespeichert.scalar_one() == UMRECHNUNG["quelle_kurs"]


def test_umrechnung_neben_einem_kurs_von_hand(anlage: Anlage) -> None:
    _kurs(anlage, **UMRECHNUNG | {"herkunft": "hand"}, abgerufen=2)


@pytest.mark.parametrize(
    ("werte", "regel"),
    [
        ({"quelle_waehrung": None}, "umrechnung"),
        ({"referenz_tag": None}, "umrechnung"),
        ({"herkunft": "hand"}, "umrechnung"),
        ({"herkunft": None}, "umrechnung"),
        ({"quelle_kurs": 0}, "umrechnung_werte"),
        ({"referenzkurs": 0}, "umrechnung_werte"),
        ({"quelle_waehrung": "EUR"}, "umrechnung_werte"),
        ({"quelle_waehrung": "GBp"}, "umrechnung_werte"),
        ({"referenz_tag": "2025-01-03"}, "umrechnung_werte"),
        ({"referenz_tag": "2024-12-25"}, "umrechnung_werte"),
    ],
)
def test_regeln_der_umrechnung(anlage: Anlage, werte: dict[str, object], regel: str) -> None:
    with pytest.raises(DBAPIError) as fehler:
        _kurs(anlage, **UMRECHNUNG | werte)
    assert _verstoss(fehler) == f"ck_kurs_{regel}"


def test_vorlaeufig_nur_mit_umrechnung(anlage: Anlage) -> None:
    with pytest.raises(DBAPIError) as fehler:
        _kurs(anlage, herkunft="quelle", umrechnung_vorlaeufig=True)
    assert _verstoss(fehler) == "ck_kurs_umrechnung"


@pytest.mark.parametrize(
    ("werte", "regel"),
    [
        ({"waehrung": "usd"}, "waehrung"),
        ({"waehrung": "USD", "kennung": None}, "kennung"),
    ],
)
def test_regeln_der_kennung(anlage: Anlage, werte: dict[str, object], regel: str) -> None:
    with pytest.raises(DBAPIError) as fehler:
        _kennung(anlage, **werte)
    assert _verstoss(fehler) == f"ck_kurs_kennung_{regel}"


def test_eigene_adresse_nur_mit_waehrung(anlage: Anlage) -> None:
    _kennung(anlage, quelle="eigene", kennung=None, waehrung="USD")


@pytest.mark.parametrize(
    ("tabelle", "werte", "regel"),
    [
        ("wechselkurs", {"waehrung": "EUR"}, "waehrung"),
        ("wechselkurs", {"kurs": 0}, "kurs"),
        ("kurs_offen", {"waehrung": "EUR"}, "waehrung"),
        ("kurs_offen", {"kurs": 0}, "kurs"),
        ("wechselkurs_stand", {"id": 2}, "id"),
        ("wechselkurs_stand", {"von": "2025-01-02"}, "zeitraum"),
        (
            "wechselkurs_stand",
            {"von": "2025-01-02", "bis": "2025-01-01", "geladen_tag": "2025-01-03"},
            "zeitraum",
        ),
    ],
)
def test_regeln_der_neuen_tabellen(
    anlage: Anlage, tabelle: str, werte: dict[str, object], regel: str
) -> None:
    kurs: dict[str, object] = {"tag": "2025-01-02", "waehrung": "USD", "kurs": 1}
    grund = {
        "wechselkurs": kurs,
        "kurs_offen": kurs | {"wertpapier_id": anlage.papier, "vorlaeufig": False},
        "wechselkurs_stand": {"id": 1},
    }[tabelle]
    with pytest.raises(DBAPIError) as fehler:
        _fuege_ein(anlage.sitzung, tabelle, grund | werte)
    assert _verstoss(fehler) == f"ck_{tabelle}_{regel}"


@pytest.mark.parametrize("tabelle", sorted(RECHTE_JE_TABELLE))
def test_rechte_der_laufzeitrolle(owner_engine: Engine, tabelle: str) -> None:
    ganze, spalten = RECHTE_JE_TABELLE[tabelle]
    with owner_engine.connect() as verbindung:
        erlaubt = {
            recht
            for recht in RECHTE
            if verbindung.scalar(
                text("SELECT has_table_privilege(:rolle, :tabelle, :recht)"),
                {"rolle": APP_ROLE, "tabelle": f"public.{tabelle}", "recht": recht},
            )
        }
        aenderbar = set(
            verbindung.scalars(
                text(
                    "SELECT attname FROM pg_attribute WHERE attrelid = CAST(:tabelle AS regclass)"
                    " AND attnum > 0 AND NOT attisdropped"
                    " AND has_column_privilege(:rolle, attrelid, attnum, 'UPDATE')"
                ),
                {"rolle": APP_ROLE, "tabelle": f"public.{tabelle}"},
            )
        )
    assert (erlaubt, aenderbar) == (ganze, spalten)


def _rueckweg(owner: Engine) -> None:
    with owner.begin() as verbindung:
        command.downgrade(alembic_config(verbindung), "0053")


@pytest.mark.parametrize(
    "befehl",
    [
        "UPDATE kurs_kennung SET waehrung = 'USD'",
        "UPDATE kurs_kennung SET quelle = 'eigene', kennung = NULL",
        "INSERT INTO kurs_offen SELECT id, '2025-01-02', 1, 'USD', false FROM wertpapier",
        "INSERT INTO kurs (wertpapier_id, tag, kurs, herkunft, quelle_kurs, quelle_waehrung,"
        " referenzkurs, referenz_tag)"
        " SELECT id, '2025-01-02', 1, 'quelle', 1, 'USD', 1, '2025-01-02' FROM wertpapier",
    ],
)
def test_vorhandene_kennungen_und_rueckweg(admin_url: URL, befehl: str) -> None:
    """Alte Kennungen stehen in Euro; mit etwas in fremder Währung bricht der Rückweg ab."""
    with neue_testdatenbank(admin_url) as datenbank:
        owner = erzeuge_engine(datenbank.owner_url)
        try:
            _rueckweg(owner)
            with Session(owner) as sitzung:
                _kennung(Anlage(sitzung))
                sitzung.commit()
                migriere(datenbank.owner_url)
                assert katalog(owner, "SELECT waehrung FROM kurs_kennung") == [("EUR",)]
                _rueckweg(owner)
                migriere(datenbank.owner_url)
                sitzung.execute(text(befehl))
                sitzung.commit()
            with pytest.raises(DBAPIError) as fehler:
                _rueckweg(owner)
            assert sqlstate(fehler.value) == "55000"
            assert katalog(owner, "SELECT version_num FROM alembic_version") == [(HEAD,)]
        finally:
            owner.dispose()
