# SPDX-License-Identifier: AGPL-3.0-or-later
"""Migration 0046: Posten und Einstellung der Vorschau (Fachkonzept Kap. 4.5, 11.1; E-69).

Geprüft werden die Regeln der Tabellen, die Rechte der Laufzeitrolle und der Rückweg. Alle Daten
sind erfunden.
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
from tests.migrations.test_0043_konten import TEXT, einfuegen


def posten(sitzung: Session, haushalt: uuid.UUID, **werte: object) -> uuid.UUID:
    return einfuegen(
        sitzung,
        "liquiditaet_posten",
        {
            "haushalt_id": haushalt,
            "eigentuemer_id": person(sitzung, haushalt),
            "bezeichnung": TEXT,
            "schluesselversion": 1,
            "richtung": "ausgabe",
            "betrag": 5,
            "rhythmus": "monatlich",
            "beginn": "2027-01-01",
        }
        | werte,
    )


def einstellung(sitzung: Session, haushalt: uuid.UUID, **werte: object) -> None:
    vorgabe: dict[str, object] = {
        "eigentuemer_id": person(sitzung, haushalt),
        "haushalt_id": haushalt,
        "puffer": 0,
        "startbestand": None,
        "startbestand_am": None,
        "geldbestaende": [],
        "quellen_ein": [],
        "quellen_aus": [],
    }
    sitzung.execute(
        text(
            "INSERT INTO liquiditaet_einstellung (eigentuemer_id, haushalt_id, puffer,"
            " startbestand, startbestand_am, geldbestaende, quellen_ein, quellen_aus) VALUES"
            " (:eigentuemer_id, :haushalt_id, :puffer, :startbestand, :startbestand_am,"
            " CAST(:geldbestaende AS text[]), CAST(:quellen_ein AS text[]),"
            " CAST(:quellen_aus AS text[]))"
        ),
        vorgabe | werte,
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
    ("werte", "name"),
    [
        ({"richtung": "beides"}, "richtung"),
        ({"rhythmus": "stuendlich"}, "rhythmus"),
        ({"betrag": 0}, "betrag"),
        ({"ende": "2026-12-31"}, "ende"),
        ({"rhythmus": "einmalig", "ende": "2027-01-01"}, "einmalig_ohne_ende"),
        ({"schluesselversion": 0}, "schluesselversion"),
    ],
)
def test_regeln_des_postens(
    sitzung: Session, haushalt: uuid.UUID, werte: dict[str, object], name: str
) -> None:
    posten(sitzung, haushalt)
    with pytest.raises(DBAPIError) as fehler:
        posten(sitzung, haushalt, **werte)
    assert constraint_name(fehler.value) == f"ck_liquiditaet_posten_{name}"


def test_posten_gehoert_einer_person_des_haushalts(sitzung: Session, haushalt: uuid.UUID) -> None:
    with pytest.raises(DBAPIError) as fehler:
        posten(sitzung, haushalt, eigentuemer_id=person(sitzung, roh_haushalt(sitzung)))
    assert constraint_name(fehler.value) == "fk_liquiditaet_posten_eigentuemer_id_benutzer"


@pytest.mark.parametrize(
    ("werte", "name"),
    [
        ({"puffer": -1}, "puffer"),
        ({"startbestand": 5}, "startbestand_mit_tag"),
        (
            {"startbestand": 5, "startbestand_am": "2027-01-01", "geldbestaende": ["a"]},
            "ein_startbestand",
        ),
        ({"quellen_ein": ["a", "b"], "quellen_aus": ["b"]}, "quellen_eindeutig"),
    ],
)
def test_regeln_der_einstellung(
    sitzung: Session, haushalt: uuid.UUID, werte: dict[str, object], name: str
) -> None:
    einstellung(sitzung, haushalt, quellen_ein=["a"], quellen_aus=["b"], geldbestaende=["c"])
    with pytest.raises(DBAPIError) as fehler:
        einstellung(sitzung, haushalt, **werte)
    assert constraint_name(fehler.value) == f"ck_liquiditaet_einstellung_{name}"


@pytest.mark.parametrize(
    ("tabelle", "aenderbar"),
    [
        (
            "liquiditaet_posten",
            "beginn betrag bezeichnung ende rhythmus richtung schluesselversion",
        ),
        (
            "liquiditaet_einstellung",
            "geldbestaende puffer quellen_aus quellen_ein startbestand startbestand_am",
        ),
    ],
)
def test_rechte_der_laufzeitrolle(owner_engine: Engine, tabelle: str, aenderbar: str) -> None:
    """Lesen, anlegen und löschen; ändern alles außer Eigentümer und Haushalt."""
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
        command.downgrade(alembic_config(verbindung), "0045")


@pytest.mark.parametrize("eintrag", [posten, einstellung])
def test_rueckweg(admin_url: URL, eintrag: object) -> None:
    """Leer geht der Rückweg, mit einem Eintrag bricht er ab."""
    with neue_testdatenbank(admin_url) as datenbank:
        owner = erzeuge_engine(datenbank.owner_url)
        try:
            _rueckweg(owner)
            assert katalog(
                owner,
                "SELECT count(*) FROM information_schema.tables WHERE table_name IN"
                " ('liquiditaet_posten', 'liquiditaet_einstellung')",
            ) == [(0,)]
            migriere(datenbank.owner_url)
            with Session(owner) as sitzung:
                haushalt = roh_haushalt(sitzung)
                if eintrag is posten:
                    posten(sitzung, haushalt)
                else:
                    einstellung(sitzung, haushalt)
                sitzung.commit()
            with pytest.raises(DBAPIError) as fehler:
                _rueckweg(owner)
            assert sqlstate(fehler.value) == "55000"
            assert katalog(owner, "SELECT version_num FROM alembic_version") == [(HEAD,)]
        finally:
            owner.dispose()
