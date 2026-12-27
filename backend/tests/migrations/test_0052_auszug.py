# SPDX-License-Identifier: AGPL-3.0-or-later
"""Migration 0052: Auszüge mit Vorlage (Fachkonzept Kap. 4.5, 5.7, 11.1; E-74).

Geprüft werden die Regeln der Tabelle, die Rechte der Laufzeitrolle, der Weg vorhandener Vorgänge
und der Rückweg. Alle Daten sind erfunden.
"""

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


def _kuerzel(anlage: Anlage, vorlage: str = "revolut", version: int = 1) -> None:
    anlage.sitzung.execute(
        text(
            "INSERT INTO auszug_kuerzel (wertpapier_id, vorlage, kuerzel, schluesselversion)"
            " VALUES (:papier, :vorlage, :kuerzel, :version)"
        ),
        {"papier": anlage.papier, "vorlage": vorlage, "kuerzel": TEXT, "version": version},
    )


@pytest.mark.parametrize(
    ("vorlage", "version", "constraint"),
    [("unbekannt", 1, "vorlage"), ("revolut", 0, "schluesselversion")],
)
def test_regeln_des_kuerzels(
    owner_engine: Engine, vorlage: str, version: int, constraint: str
) -> None:
    with Session(owner_engine) as sitzung:
        with pytest.raises(DBAPIError) as fehler:
            _kuerzel(Anlage(sitzung), vorlage, version)
        assert constraint_name(fehler.value) == f"ck_auszug_kuerzel_{constraint}"
        sitzung.rollback()


def test_rechte_der_laufzeitrolle(owner_engine: Engine) -> None:
    """Wertpapier und Vorlage eines Kürzels bleiben fest."""
    for recht in RECHTE:
        zeilen = katalog(
            owner_engine,
            "SELECT has_table_privilege(:rolle, 'public.auszug_kuerzel', :recht)",
            rolle=APP_ROLE,
            recht=recht,
        )
        assert zeilen == [(recht in {"SELECT", "INSERT", "DELETE"},)], recht
    spalten = katalog(
        owner_engine,
        "SELECT attname FROM pg_attribute WHERE attrelid = 'public.auszug_kuerzel'::regclass"
        " AND attnum > 0 AND NOT attisdropped"
        " AND has_column_privilege(:rolle, attrelid, attnum, 'UPDATE') ORDER BY attname",
        rolle=APP_ROLE,
    )
    assert spalten == [("kuerzel",), ("schluesselversion",)]


def _rueckweg(owner: Engine) -> None:
    with owner.begin() as verbindung:
        command.downgrade(alembic_config(verbindung), "0051")


@pytest.mark.parametrize("rest", ["kuerzel", "merkmal"])
def test_vorhandene_vorgaenge_und_rueckweg(admin_url: URL, rest: str) -> None:
    """Alte Vorgänge bleiben ohne Merkmal; mit Kürzel oder Merkmal bricht der Rückweg ab."""
    with neue_testdatenbank(admin_url) as datenbank:
        owner = erzeuge_engine(datenbank.owner_url)
        try:
            _rueckweg(owner)
            with Session(owner) as sitzung:
                anlage = Anlage(sitzung)
                anlage.vorgang(notiz=TEXT, schluesselversion=1)
                sitzung.commit()
                migriere(datenbank.owner_url)
                assert katalog(owner, "SELECT merkmal FROM depot_vorgang") == [(None,)]
                _rueckweg(owner)
                migriere(datenbank.owner_url)
                if rest == "kuerzel":
                    _kuerzel(anlage)
                else:
                    sitzung.execute(text("UPDATE depot_vorgang SET merkmal = :m"), {"m": TEXT})
                sitzung.commit()
            with pytest.raises(DBAPIError) as fehler:
                _rueckweg(owner)
            assert sqlstate(fehler.value) == "55000"
            assert katalog(owner, "SELECT version_num FROM alembic_version") == [(HEAD,)]
        finally:
            owner.dispose()
