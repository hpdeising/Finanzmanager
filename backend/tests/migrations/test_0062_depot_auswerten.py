# SPDX-License-Identifier: AGPL-3.0-or-later
"""Migration 0062: Ziel und Grenze je Depot (Fachkonzept Kap. 4.5, 5.7; E-82). Geprüft werden die
Regeln, der Bestand und der Rückweg. Alle Daten sind erfunden.
"""

from collections.abc import Iterator

import pytest
from alembic import command
from sqlalchemy import URL, Engine, text
from sqlalchemy.exc import DBAPIError
from sqlalchemy.orm import Session

from app.kern.db import erzeuge_engine
from tests.datenbank import (
    alembic_config,
    constraint_name,
    migriere,
    neue_testdatenbank,
    sqlstate,
)
from tests.migrations.test_0008_dokumente import katalog
from tests.migrations.test_0048_depot import Anlage


@pytest.fixture
def anlage(owner_engine: Engine) -> Iterator[Anlage]:
    with Session(owner_engine) as sitzung:
        yield Anlage(sitzung)
        sitzung.rollback()


@pytest.mark.parametrize(
    ("spalte", "wert"),
    [("ziel_monat", "0"), ("anteil_grenze", "0"), ("anteil_grenze", "100")],
)
def test_regeln(anlage: Anlage, spalte: str, wert: str) -> None:
    befehl = f"UPDATE depot SET {spalte} = {wert}"  # noqa: S608 - feste Namen
    with pytest.raises(DBAPIError) as fehler:
        anlage.sitzung.execute(text(befehl))
    assert constraint_name(fehler.value) == f"ck_depot_{spalte}"


@pytest.mark.parametrize("angabe", ["ziel_monat = 60", "anteil_grenze = 12.5"])
def test_bestand_bleibt_und_rueckweg_nur_ohne_angaben(admin_url: URL, angabe: str) -> None:
    bestand = "SELECT id, eigentuemer_id, geschlossen_am FROM depot"

    def rueckweg() -> None:
        with owner.begin() as verbindung:
            command.downgrade(alembic_config(verbindung), "0061")

    with neue_testdatenbank(admin_url) as datenbank:
        owner = erzeuge_engine(datenbank.owner_url)
        try:
            rueckweg()
            with Session(owner) as sitzung:
                Anlage(sitzung)
                sitzung.commit()
            vorher = katalog(owner, bestand)
            assert len(vorher) == 1
            migriere(datenbank.owner_url)
            assert katalog(owner, bestand) == vorher
            assert katalog(owner, "SELECT ziel_monat, anteil_grenze FROM depot") == [(None, None)]
            rueckweg()
            assert katalog(owner, bestand) == vorher
            migriere(datenbank.owner_url)
            with owner.begin() as verbindung:
                verbindung.execute(text(f"UPDATE depot SET {angabe}"))  # noqa: S608
            with pytest.raises(DBAPIError) as fehler:
                rueckweg()
            assert sqlstate(fehler.value) == "55000"
        finally:
            owner.dispose()
