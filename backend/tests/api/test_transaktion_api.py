# SPDX-License-Identifier: AGPL-3.0-or-later
"""Eine Anfrage antwortet erst, wenn ihre Transaktion festgeschrieben ist.

Sonst sieht ein schneller Client nach einer Antwort 201 die Änderung noch nicht, etwa die neue
Sitzung nach der Einrichtung, und eine gescheiterte Festschreibung käme als Erfolg an.
Alle Namen sind erfunden.
"""

from collections.abc import Iterator
from typing import ClassVar

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import Engine
from sqlalchemy.orm import Session, sessionmaker

from app.api import erzeuge_app
from tests.anmeldung import GUENSTIG, richte_ein

V = "/api/verbindlichkeiten"


class ScheiterndeSitzung(Session):
    """Session, deren Commit auf Wunsch scheitert."""

    scheitert: ClassVar[bool] = False

    def commit(self) -> None:
        if ScheiterndeSitzung.scheitert:
            raise RuntimeError("Commit gescheitert")
        super().commit()


@pytest.fixture
def client(app_engine: Engine) -> Iterator[TestClient]:
    with app_engine.connect() as verbindung:
        transaktion = verbindung.begin()
        fabrik: sessionmaker[Session] = sessionmaker(
            bind=verbindung,
            class_=ScheiterndeSitzung,
            join_transaction_mode="create_savepoint",
            expire_on_commit=False,
        )
        app = erzeuge_app(fabrik, passwort_hasher=GUENSTIG)
        try:
            with TestClient(app, raise_server_exceptions=False) as testclient:
                yield testclient
        finally:
            ScheiterndeSitzung.scheitert = False
            transaktion.rollback()


def test_gescheiterter_commit_ist_kein_erfolg(client: TestClient) -> None:
    richte_ein(client)
    ScheiterndeSitzung.scheitert = True
    antwort = client.post(f"{V}/glaeubiger", json={"name": "Muster Inkasso"})
    assert antwort.status_code == 500
    ScheiterndeSitzung.scheitert = False
    assert client.get(f"{V}/glaeubiger").json() == []


def test_nach_der_antwort_ist_die_aenderung_sichtbar(client: TestClient) -> None:
    richte_ein(client)
    angelegt = client.post(f"{V}/glaeubiger", json={"name": "Muster Inkasso"})
    assert angelegt.status_code == 201, angelegt.text
    assert [g["id"] for g in client.get(f"{V}/glaeubiger").json()] == [angelegt.json()["id"]]
