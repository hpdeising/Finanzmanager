# SPDX-License-Identifier: AGPL-3.0-or-later
"""Migration 0061: eigener Wechselkurs im Depot (Fachkonzept Kap. 4.5, 5.7; E-81). Geprüft werden
die Regeln, der Bestand und der Rückweg. Alle Daten sind erfunden.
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

UMRECHNUNG: dict[str, object] = {
    "tag": "2025-01-02",
    "kurs": 1,
    "herkunft": "quelle",
    "quelle_kurs": 141,
    "quelle_waehrung": "TWD",
    "referenzkurs": 35,
    "referenz_tag": "2024-01-02",
    "eigener_kurs": True,
}


@pytest.fixture
def anlage(owner_engine: Engine) -> Iterator[Anlage]:
    with Session(owner_engine) as sitzung:
        yield Anlage(sitzung)
        sitzung.rollback()


def _kurs(anlage: Anlage, **werte: object) -> None:
    alle = {"wertpapier_id": anlage.papier, **UMRECHNUNG, **werte}
    spalten, platz = ", ".join(alle), ", ".join(f":{name}" for name in alle)
    befehl = f"INSERT INTO kurs ({spalten}) VALUES ({platz})"  # noqa: S608 - feste Namen
    anlage.sitzung.execute(text(befehl), alle)


def test_eigener_kurs_darf_alt_sein(anlage: Anlage) -> None:
    _kurs(anlage)


@pytest.mark.parametrize(
    ("werte", "regel"),
    [
        ({"eigener_kurs": False}, "umrechnung_werte"),
        ({"referenz_tag": "2025-01-03"}, "umrechnung_werte"),
        (
            dict.fromkeys(("quelle_kurs", "quelle_waehrung", "referenzkurs", "referenz_tag")),
            "umrechnung",
        ),
    ],
    ids=["ezb_zu_alt", "nach_dem_kurstag", "ohne_umrechnung"],
)
def test_regeln(anlage: Anlage, werte: dict[str, object], regel: str) -> None:
    with pytest.raises(DBAPIError) as fehler:
        _kurs(anlage, **werte)
    assert constraint_name(fehler.value) == f"ck_kurs_{regel}"


def test_bestand_bleibt_und_rueckweg_nur_ohne_eigene_kurse(admin_url: URL) -> None:
    bestand = "SELECT tag, kurs, referenzkurs, referenz_tag FROM kurs ORDER BY tag"

    def rueckweg() -> None:
        with owner.begin() as verbindung:
            command.downgrade(alembic_config(verbindung), "0060")

    with neue_testdatenbank(admin_url) as datenbank:
        owner = erzeuge_engine(datenbank.owner_url)
        try:
            rueckweg()
            with Session(owner) as sitzung:
                anlage = Anlage(sitzung)
                ezb = {k: v for k, v in UMRECHNUNG.items() if k != "eigener_kurs"}
                spalten = {"wertpapier_id": anlage.papier, **ezb, "referenz_tag": "2025-01-01"}
                platz = ", ".join(f":{name}" for name in spalten)
                befehl = f"INSERT INTO kurs ({', '.join(spalten)}) VALUES ({platz})"  # noqa: S608
                sitzung.execute(text(befehl), spalten)
                sitzung.commit()
            vorher = katalog(owner, bestand)
            assert len(vorher) == 1
            migriere(datenbank.owner_url)
            assert katalog(owner, bestand) == vorher
            assert katalog(owner, "SELECT eigener_kurs FROM kurs") == [(False,)]
            rueckweg()
            assert katalog(owner, bestand) == vorher
            migriere(datenbank.owner_url)
            with owner.begin() as verbindung:
                verbindung.execute(text("UPDATE kurs SET eigener_kurs = true"))
            with pytest.raises(DBAPIError) as fehler:
                rueckweg()
            assert sqlstate(fehler.value) == "55000"
            assert len(katalog(owner, "SELECT eigener_kurs FROM kurs")) == 1
        finally:
            owner.dispose()
