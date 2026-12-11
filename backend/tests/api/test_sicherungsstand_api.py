# SPDX-License-Identifier: AGPL-3.0-or-later
"""Stand der Sicherung über die Schnittstelle (Fachkonzept 11.1, E-19).

Schreiben darf nur die Eigentümerrolle (Dienst ``sicherung`` und ``sichern``); die Anwendung
liest. Die Fälle mit vermerktem Stand prüft ``tests/kern/sicherung/test_stand.py`` gegen eine
eigene Datenbank. Jeder Test läuft in einer äußeren Transaktion, die am Ende zurückgerollt
wird. Alle Namen sind erfunden.
"""

from collections.abc import Iterator

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import Engine
from sqlalchemy.orm import sessionmaker

from app.api import erzeuge_app
from tests.anmeldung import GUENSTIG, richte_ein

PFAD = "/api/sicherungsstand"


@pytest.fixture
def testclient(app_engine: Engine) -> Iterator[TestClient]:
    with app_engine.connect() as verbindung:
        transaktion = verbindung.begin()
        fabrik = sessionmaker(
            bind=verbindung, join_transaction_mode="create_savepoint", expire_on_commit=False
        )
        try:
            with TestClient(erzeuge_app(fabrik, passwort_hasher=GUENSTIG)) as client:
                yield client
        finally:
            transaktion.rollback()


def test_nur_mit_anmeldung(testclient: TestClient) -> None:
    richte_ein(testclient)
    testclient.cookies.clear()
    assert testclient.get(PFAD).status_code == 401


def test_nach_der_einrichtung_noch_keine_sicherung(testclient: TestClient) -> None:
    richte_ein(testclient)
    antwort = testclient.get(PFAD)
    assert antwort.status_code == 200, antwort.text
    assert antwort.json() == {
        "letzte_sicherung": None,
        "letzter_versuch": None,
        "ergebnis": None,
        "warnung": "keine",
    }
