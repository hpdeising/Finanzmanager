# SPDX-License-Identifier: AGPL-3.0-or-later
"""Schnittstelle der Zuordnung importierter Zahlungen (Fachkonzept Kap. 8, Schritte 4 bis 6).

Jeder Test läuft in einer äußeren Transaktion, die am Ende zurückgerollt wird. Alle Namen,
IBANs und Beträge sind erfunden.
"""

from collections.abc import Iterator
from typing import Any

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import Engine
from sqlalchemy.orm import sessionmaker

from app.api import erzeuge_app
from tests.kern.import_.test_camt053 import auszug, eintrag

V = "/api/verbindlichkeiten"
IBAN = "DE02120300000000202051"


@pytest.fixture
def client(app_engine: Engine) -> Iterator[TestClient]:
    with app_engine.connect() as verbindung:
        transaktion = verbindung.begin()
        fabrik = sessionmaker(
            bind=verbindung, join_transaction_mode="create_savepoint", expire_on_commit=False
        )
        try:
            with TestClient(erzeuge_app(fabrik)) as testclient:
                antwort = testclient.post("/api/haushalt", json={"bundesland": "SH"})
                assert antwort.status_code == 201, antwort.text
                yield testclient
        finally:
            transaktion.rollback()


def akte(client: TestClient, aktenzeichen: str) -> str:
    glaeubiger = client.post(f"{V}/glaeubiger", json={"name": "Muster Inkasso", "iban": IBAN})
    assert glaeubiger.status_code == 201, glaeubiger.text
    antwort = client.post(
        f"{V}/akten",
        json={"glaeubiger_id": glaeubiger.json()["id"], "aktenzeichen_glaeubiger": aktenzeichen},
    )
    assert antwort.status_code == 201, antwort.text
    return antwort.json()["id"]


def lauf(client: TestClient, *eintraege: str) -> dict[str, Any]:
    antwort = client.post(
        "/api/import/laeufe",
        content=auszug(*eintraege),
        headers={"content-type": "application/octet-stream"},
        params={"dateiformat": "camt053"},
    )
    assert antwort.status_code == 201, antwort.text
    return antwort.json()


def bestaetige(client: TestClient, zeile_id: str, **body: Any) -> Any:
    return client.post(f"{V}/import/zeilen/{zeile_id}/bestaetigung", json=body)


def test_vorschlag_und_bestaetigung(client: TestClient) -> None:
    akte_id = akte(client, "AZ4711")
    neu = lauf(client, eintrag())  # Verwendungszweck „AZ 4711 Rate 2“
    zeile_id = neu["zeilen"][0]["id"]
    vorschlaege = client.get(f"{V}/import/laeufe/{neu['id']}/vorschlaege")
    assert vorschlaege.status_code == 200, vorschlaege.text
    assert vorschlaege.json() == [
        {
            "zeile_id": zeile_id,
            "vorgeschlagene_akte_id": akte_id,
            "treffer": [{"akte_id": akte_id, "gruende": ["gegen_iban", "aktenzeichen"]}],
        }
    ]
    antwort = bestaetige(client, zeile_id, zuordnungen=[{"akte_id": akte_id, "betrag": "150.00"}])
    assert antwort.status_code == 201, antwort.text
    assert len(antwort.json()["ereignisse"]) == 1
    detail = client.get(f"{V}/akten/{akte_id}", params={"stichtag": "2025-06-30"}).json()
    assert [(e["typ"], e["datum"], e["betrag"]) for e in detail["ereignisse"]] == [
        ("zahlung", "2025-02-03", "150.00")
    ]
    zeile = client.get(f"/api/import/laeufe/{neu['id']}").json()["zeilen"][0]
    assert zeile["status"] == "gebucht"
    assert client.get(f"{V}/import/laeufe/{neu['id']}/vorschlaege").json() == []


def test_betrag_als_text(client: TestClient) -> None:
    akte_id = akte(client, "AZ-4711")
    zeile_id = lauf(client, eintrag())["zeilen"][0]["id"]
    antwort = bestaetige(client, zeile_id, zuordnungen=[{"akte_id": akte_id, "betrag": 150.0}])
    assert antwort.status_code == 422


def test_aufteilung_geht_nicht_auf(client: TestClient) -> None:
    akte_id = akte(client, "AZ-4711")
    zeile_id = lauf(client, eintrag())["zeilen"][0]["id"]
    antwort = bestaetige(client, zeile_id, zuordnungen=[{"akte_id": akte_id, "betrag": "140.00"}])
    assert antwort.status_code == 422


def test_duplikat_braucht_bestaetigung(client: TestClient) -> None:
    akte_id = akte(client, "AZ-4711")
    neu = lauf(client, eintrag(), eintrag())
    erste, zweite = (z["id"] for z in neu["zeilen"])
    zuordnung = [{"akte_id": akte_id, "betrag": "150.00"}]
    assert bestaetige(client, erste, zuordnungen=zuordnung).status_code == 201
    assert bestaetige(client, zweite, zuordnungen=zuordnung).status_code == 409
    antwort = bestaetige(client, zweite, zuordnungen=zuordnung, duplikat_bestaetigt=True)
    assert antwort.status_code == 201, antwort.text


def test_unbekannt(client: TestClient) -> None:
    akte_id = akte(client, "AZ-4711")
    unbekannt = "00000000-0000-0000-0000-000000000000"
    assert client.get(f"{V}/import/laeufe/{unbekannt}/vorschlaege").status_code == 404
    zuordnung = [{"akte_id": akte_id, "betrag": "150.00"}]
    assert bestaetige(client, unbekannt, zuordnungen=zuordnung).status_code == 404
    zeile_id = lauf(client, eintrag())["zeilen"][0]["id"]
    fremd = [{"akte_id": unbekannt, "betrag": "150.00"}]
    assert bestaetige(client, zeile_id, zuordnungen=fremd).status_code == 404


def test_abgeschlossener_lauf(client: TestClient) -> None:
    akte_id = akte(client, "AZ-4711")
    neu = lauf(client, eintrag())
    client.post(f"/api/import/laeufe/{neu['id']}/abschluss")
    zuordnung = [{"akte_id": akte_id, "betrag": "150.00"}]
    # Die offene Zeile ist mit dem Abschluss verworfen.
    assert bestaetige(client, neu["zeilen"][0]["id"], zuordnungen=zuordnung).status_code == 404
