# SPDX-License-Identifier: AGPL-3.0-or-later
"""Migration 0058: tägliche und wöchentliche Zahlungen (Fachkonzept Kap. 4.5, 5.6; E-69, E-71).

Geprüft werden die Regel in der Datenbank, der Bestand und der Rückweg. Alle Daten sind erfunden.
"""

import uuid

import pytest
from alembic import command
from sqlalchemy import URL, Engine
from sqlalchemy.exc import DBAPIError
from sqlalchemy.orm import Session

from app.kern.db import erzeuge_engine
from app.kern.rhythmus import Rhythmus
from tests.datenbank import (
    HEAD,
    alembic_config,
    constraint_name,
    migriere,
    neue_testdatenbank,
    roh_haushalt,
    sqlstate,
)
from tests.migrations.test_0008_dokumente import katalog
from tests.migrations.test_0043_konten import einfuegen
from tests.migrations.test_0046_vorschau import posten
from tests.migrations.test_0048_depot import Anlage

NEU = ["taeglich", "woechentlich"]
BESTAND = {
    "sparplan": "SELECT * FROM sparplan ORDER BY id",
    "liquiditaet_posten": "SELECT * FROM liquiditaet_posten ORDER BY id",
}
BISHER = ["monatlich", "vierteljaehrlich", "halbjaehrlich", "jaehrlich", "einmalig"]


def sparplan(sitzung: Session, rhythmus: str) -> uuid.UUID:
    anlage = Anlage(sitzung)
    return einfuegen(
        sitzung,
        "sparplan",
        {
            "depot_id": anlage.depot,
            "wertpapier_id": anlage.papier,
            "betrag": 1,
            "rhythmus": rhythmus,
            "beginn": "2027-01-01",
        },
    )


def lege_an(sitzung: Session, tabelle: str, rhythmus: str) -> uuid.UUID:
    if tabelle == "sparplan":
        return sparplan(sitzung, rhythmus)
    return posten(sitzung, roh_haushalt(sitzung), rhythmus=rhythmus)


@pytest.mark.parametrize("tabelle", sorted(BESTAND))
def test_jeder_rhythmus_und_kein_anderer(owner_engine: Engine, tabelle: str) -> None:
    with Session(owner_engine) as sitzung:
        for rhythmus in Rhythmus:
            lege_an(sitzung, tabelle, rhythmus.value)
        with pytest.raises(DBAPIError) as fehler:
            lege_an(sitzung, tabelle, "stuendlich")
        assert constraint_name(fehler.value) == f"ck_{tabelle}_rhythmus"
        sitzung.rollback()


def _rueckweg(owner: Engine) -> None:
    with owner.begin() as verbindung:
        command.downgrade(alembic_config(verbindung), "0057")


def test_vor_und_zurueck_ohne_aenderung_am_bestand(admin_url: URL) -> None:
    with neue_testdatenbank(admin_url) as datenbank:
        owner = erzeuge_engine(datenbank.owner_url)
        try:
            _rueckweg(owner)
            with Session(owner) as sitzung:
                for tabelle in BESTAND:
                    for rhythmus in BISHER:
                        lege_an(sitzung, tabelle, rhythmus)
                    for rhythmus in NEU:
                        with pytest.raises(DBAPIError) as fehler, sitzung.begin_nested():
                            lege_an(sitzung, tabelle, rhythmus)
                        assert constraint_name(fehler.value) == f"ck_{tabelle}_rhythmus"
                sitzung.commit()
            vorher = [katalog(owner, abfrage) for abfrage in BESTAND.values()]
            assert [len(zeilen) for zeilen in vorher] == [len(BISHER)] * 2
            migriere(datenbank.owner_url)
            assert [katalog(owner, abfrage) for abfrage in BESTAND.values()] == vorher
            _rueckweg(owner)
            assert [katalog(owner, abfrage) for abfrage in BESTAND.values()] == vorher
        finally:
            owner.dispose()


@pytest.mark.parametrize("tabelle", sorted(BESTAND))
@pytest.mark.parametrize("rhythmus", NEU)
def test_rueckweg_nur_ohne_neue_rhythmen(admin_url: URL, tabelle: str, rhythmus: str) -> None:
    """Nichts wird still umgeschrieben: Der Rückweg bricht ab, und alles bleibt, wie es war."""
    with neue_testdatenbank(admin_url) as datenbank:
        owner = erzeuge_engine(datenbank.owner_url)
        try:
            with Session(owner) as sitzung:
                lege_an(sitzung, tabelle, rhythmus)
                sitzung.commit()
            with pytest.raises(DBAPIError) as fehler:
                _rueckweg(owner)
            assert sqlstate(fehler.value) == "55000"
            assert katalog(owner, "SELECT version_num FROM alembic_version") == [(HEAD,)]
            [zeile] = katalog(owner, BESTAND[tabelle])
            assert rhythmus in zeile
        finally:
            owner.dispose()
