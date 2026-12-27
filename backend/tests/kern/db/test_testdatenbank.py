# SPDX-License-Identifier: AGPL-3.0-or-later
"""Testdatenbanken eines Testlaufs nebeneinander.

Die Rollen gelten für den ganzen Cluster. Legt ein Test eine weitere Datenbank an, muss die
Anmeldung an allen früher angelegten weiter gelingen, egal in welcher Reihenfolge die Tests
laufen.
"""

from sqlalchemy import URL, text

from app.kern.db import erzeuge_engine
from tests.datenbank import neue_testdatenbank


def test_weitere_testdatenbank_sperrt_die_fruehere_nicht_aus(admin_url: URL) -> None:
    """Die erste Verbindung zur früheren Datenbank kommt erst nach dem Anlegen der zweiten."""
    with (
        neue_testdatenbank(admin_url, migrieren=False) as fruehere,
        neue_testdatenbank(admin_url, migrieren=False) as weitere,
    ):
        for datenbank in (fruehere, weitere):
            for url in (datenbank.app_url, datenbank.owner_url):
                engine = erzeuge_engine(url)
                try:
                    with engine.connect() as verbindung:
                        name = verbindung.execute(text("SELECT current_database()")).scalar_one()
                finally:
                    engine.dispose()
                assert name == datenbank.name
