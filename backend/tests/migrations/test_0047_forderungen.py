# SPDX-License-Identifier: AGPL-3.0-or-later
"""Migration 0047: Tabellen der eigenen Forderungen (Fachkonzept Kap. 4.5, 11.1; E-70).

Geprüft werden die Regeln der Tabellen, die Rechte der Laufzeitrolle, die Trigger und der
Rückweg. Alle Daten sind erfunden.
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
    roh_buchung,
    roh_haushalt,
    roh_konto,
    sqlstate,
)
from tests.migrations.test_0008_dokumente import RECHTE, katalog
from tests.migrations.test_0043_konten import TEXT, einfuegen

TABELLEN = {
    "schuldner": (True, "anschrift kontakt name notiz schluesselversion"),
    "forderung": (
        False,
        "anrechnung reihenfolge bezeichnung irrtuemlich_am notiz p01 p02 p17"
        " rechtsgrund schluesselversion schuldner_id tageszaehlung teilung zahltag zinsbeginn",
    ),
    "forderung_konto": (False, ""),
    "forderung_bestandteil": (
        False,
        "bezeichnung faellig_am kenntnis_am schluesselversion storniert_am",
    ),
    "forderung_zinsregel": (True, ""),
    "forderung_titel": (True, "aktenzeichen art erlassen_am land schluesselversion stelle"),
    "forderung_ereignis": (True, ""),
    "forderung_dokument": (
        True,
        "bezeichnung datum_schreiben schluesselversion versendet_am",
    ),
    "forderung_wiedervorlage": (
        True,
        "betreff erledigt_am faellig_am notiz schluesselversion",
    ),
}


def schuldner(sitzung: Session, haushalt: uuid.UUID, **werte: object) -> uuid.UUID:
    return einfuegen(
        sitzung,
        "schuldner",
        {
            "haushalt_id": haushalt,
            "eigentuemer_id": person(sitzung, haushalt),
            "name": TEXT,
            "schluesselversion": 1,
        }
        | werte,
    )


def forderung(sitzung: Session, haushalt: uuid.UUID, **werte: object) -> uuid.UUID:
    return einfuegen(
        sitzung,
        "forderung",
        {
            "haushalt_id": haushalt,
            "eigentuemer_id": person(sitzung, haushalt),
            "schuldner_id": werte.pop("schuldner_id", None) or schuldner(sitzung, haushalt),
            "bezeichnung": TEXT,
            "schluesselversion": 1,
            "anrechnung": "bgb_367",
            "tageszaehlung": "act_365",
            "zinsbeginn": "genannter_tag",
            "zahltag": "alter_betrag",
            "teilung": "kalender",
            "p01": "frueheres_ende",
            "p02": "frueheres_ende",
            "p17": "frueheres_ende",
            "eroeffnet_am": "2026-01-01",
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


@pytest.mark.parametrize("werte", [{"anrechnung": "bgb_497"}, {"p01": "ja"}, {"p17": "x"}])
def test_regeln_der_forderung(
    sitzung: Session, haushalt: uuid.UUID, werte: dict[str, object]
) -> None:
    forderung(sitzung, haushalt)
    with pytest.raises(DBAPIError) as fehler:
        forderung(sitzung, haushalt, **werte)
    assert sqlstate(fehler.value) == "23514"


def test_schuldner_desselben_haushalts(sitzung: Session, haushalt: uuid.UUID) -> None:
    fremd = schuldner(sitzung, roh_haushalt(sitzung))
    with pytest.raises(DBAPIError) as fehler:
        forderung(sitzung, haushalt, schuldner_id=fremd)
    assert sqlstate(fehler.value) in {"23503", "23514"}


def test_kennung_je_forderung_nur_einmal(sitzung: Session, haushalt: uuid.UUID) -> None:
    ziel = forderung(sitzung, haushalt)

    def teil() -> None:
        konto = roh_konto(sitzung, haushalt, "forderungen.bestandteil")
        sitzung.execute(
            text("INSERT INTO forderung_konto (forderung_id, konto_id) VALUES (:ziel, :konto)"),
            {"ziel": ziel, "konto": konto},
        )
        einfuegen(
            sitzung,
            "forderung_bestandteil",
            {
                "forderung_id": ziel,
                "konto_id": konto,
                "buchung_id": roh_buchung(sitzung, haushalt),
                "art": "hauptforderung",
                "kennung": "Hauptforderung",
                "ursprungsbetrag": 5,
            },
        )

    teil()
    with pytest.raises(DBAPIError) as fehler:
        teil()
    assert constraint_name(fehler.value) == "uq_forderung_bestandteil_forderung_id"


def test_gebuchte_zahlung_bleibt(sitzung: Session, haushalt: uuid.UUID) -> None:
    """Eine gebuchte Zahlung lässt sich nicht löschen, ein Ereignis ohne Buchung schon."""
    ziel = forderung(sitzung, haushalt)
    zahlung = einfuegen(
        sitzung,
        "forderung_ereignis",
        {
            "forderung_id": ziel,
            "typ": "zahlung",
            "datum": "2025-05-01",
            "buchung_id": roh_buchung(sitzung, haushalt),
            "details": "{}",
        },
    )
    ohne = einfuegen(
        sitzung,
        "forderung_ereignis",
        {"forderung_id": ziel, "typ": "anerkenntnis", "datum": "2025-05-01", "details": "{}"},
    )
    loesche = text("DELETE FROM forderung_ereignis WHERE id = :id")
    sitzung.execute(loesche, {"id": ohne})
    with pytest.raises(DBAPIError):
        sitzung.execute(loesche, {"id": zahlung})


@pytest.mark.parametrize("tabelle", sorted(TABELLEN))
def test_rechte_der_laufzeitrolle(owner_engine: Engine, tabelle: str) -> None:
    """Löschbar ist nur, was keine Buchung trägt; Eigentümer und Haushalt bleiben fest."""
    loeschbar, aenderbar = TABELLEN[tabelle]
    for recht in RECHTE:
        zeilen = katalog(
            owner_engine,
            "SELECT has_table_privilege(:rolle, :tabelle, :recht)",
            rolle=APP_ROLE,
            tabelle=f"public.{tabelle}",
            recht=recht,
        )
        erlaubt = recht in {"SELECT", "INSERT"} or (recht == "DELETE" and loeschbar)
        assert zeilen == [(erlaubt,)], recht
    spalten = katalog(
        owner_engine,
        "SELECT attname FROM pg_attribute WHERE attrelid = CAST(:tabelle AS regclass)"
        " AND attnum > 0 AND NOT attisdropped"
        " AND has_column_privilege(:rolle, attrelid, attnum, 'UPDATE') ORDER BY attname",
        rolle=APP_ROLE,
        tabelle=f"public.{tabelle}",
    )
    assert [spalte for (spalte,) in spalten] == sorted(aenderbar.split())


def _rueckweg(owner: Engine) -> None:
    with owner.begin() as verbindung:
        command.downgrade(alembic_config(verbindung), "0046")


def test_rueckweg(admin_url: URL) -> None:
    """Leer geht der Rückweg, mit einem Schuldner bricht er ab."""
    with neue_testdatenbank(admin_url) as datenbank:
        owner = erzeuge_engine(datenbank.owner_url)
        try:
            _rueckweg(owner)
            assert katalog(
                owner,
                "SELECT count(*) FROM information_schema.tables WHERE table_schema = 'public'"
                " AND (table_name = 'schuldner' OR table_name LIKE 'forderung%')",
            ) == [(0,)]
            assert katalog(
                owner, "SELECT count(*) FROM pg_proc WHERE proname LIKE 'forderungen%'"
            ) == [(0,)]
            migriere(datenbank.owner_url)
            with Session(owner) as sitzung:
                schuldner(sitzung, roh_haushalt(sitzung))
                sitzung.commit()
            with pytest.raises(DBAPIError) as fehler:
                _rueckweg(owner)
            assert sqlstate(fehler.value) == "55000"
            assert katalog(owner, "SELECT version_num FROM alembic_version") == [(HEAD,)]
        finally:
            owner.dispose()
