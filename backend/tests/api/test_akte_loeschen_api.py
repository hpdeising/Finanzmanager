# SPDX-License-Identifier: AGPL-3.0-or-later
"""Akte löschen über die Schnittstelle (Fachkonzept 4.5, E-45, Entscheidung vom 08.12.2026).

Eine Akte ohne Buchungen ist endgültig löschbar, mit Ereignissen, Dokumenten und deren Dateien
in der Ablage. Eine Akte mit Buchungen ist nicht löschbar, nur schließbar. Jeder Test läuft in
einer äußeren Transaktion, die am Ende zurückgerollt wird. Alle Namen sind erfunden.
"""

import uuid
from collections.abc import Iterator
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import Engine, text
from sqlalchemy.orm import Session, sessionmaker

from app.api import erzeuge_app
from app.kern.dokumente import Ablage
from tests.anmeldung import GUENSTIG, richte_ein
from tests.kern.dokumente.beispiele import PDF, PNG

V = "/api/verbindlichkeiten"


@pytest.fixture
def ablage(tmp_path: Path) -> Ablage:
    return Ablage(tmp_path)


@pytest.fixture
def verbindung(app_engine: Engine) -> Iterator[sessionmaker[Session]]:
    with app_engine.connect() as roh:
        transaktion = roh.begin()
        try:
            yield sessionmaker(
                bind=roh, join_transaction_mode="create_savepoint", expire_on_commit=False
            )
        finally:
            transaktion.rollback()


@pytest.fixture
def client(verbindung: sessionmaker[Session], ablage: Ablage) -> Iterator[TestClient]:
    app = erzeuge_app(verbindung, passwort_hasher=GUENSTIG, dokumente=ablage)
    with TestClient(app) as testclient:
        richte_ein(testclient)
        yield testclient


def glaeubiger(client: TestClient, name: str = "Muster Inkasso") -> str:
    antwort = client.post(f"{V}/glaeubiger", json={"name": name})
    assert antwort.status_code == 201, antwort.text
    return antwort.json()["id"]


def neue_akte(client: TestClient, glaeubiger_id: str) -> str:
    antwort = client.post(f"{V}/akten", json={"glaeubiger_id": glaeubiger_id})
    assert antwort.status_code == 201, antwort.text
    return antwort.json()["id"]


def hochladen(client: TestClient, akte: str, daten: bytes, **parameter: str) -> str:
    antwort = client.post(
        f"{V}/akten/{akte}/dokumente",
        params=parameter,
        content=daten,
        headers={"Content-Type": "application/octet-stream", "X-Dateiname": "UTF-8''Brief.pdf"},
    )
    assert antwort.status_code == 201, antwort.text
    return antwort.json()["id"]


def bestandteil(client: TestClient, akte: str) -> None:
    antwort = client.post(
        f"{V}/akten/{akte}/bestandteile",
        json={"kennung": "hauptforderung", "art": "hauptforderung", "betrag": "100.00"},
    )
    assert antwort.status_code == 201, antwort.text


def zaehle(verbindung: sessionmaker[Session], sql: str, **parameter: object) -> int:
    with verbindung() as session:
        return int(session.execute(text(sql), parameter).scalar_one())


def test_akte_ohne_buchungen_verschwindet_ganz(
    client: TestClient,
    verbindung: sessionmaker[Session],
    ablage: Ablage,
) -> None:
    akte = neue_akte(client, glaeubiger(client))
    titel = client.post(
        f"{V}/akten/{akte}/ereignisse", json={"typ": "titel_erhalten", "datum": "2026-12-01"}
    ).json()["id"]
    hochladen(client, akte, PDF, ereignis_id=titel)
    hochladen(client, akte, PNG)
    konten = zaehle(verbindung, "SELECT count(*) FROM akte_konto WHERE akte_id = :a", a=akte)
    assert konten == 1  # Zahlungskonto
    vorher = zaehle(verbindung, "SELECT count(*) FROM konto")
    # Was beim Löschen verschwindet, nennt die Oberfläche vorher.
    assert client.get(f"{V}/akten/{akte}").json()["loeschung"] == {
        "moeglich": True,
        "ereignisse": 1,
        "dokumente": 2,
        "wiedervorlagen": 0,
        "glaeubiger": True,
    }

    assert client.delete(f"{V}/akten/{akte}").status_code == 204

    assert client.get(f"{V}/akten/{akte}").status_code == 404
    assert client.get(f"{V}/akten").json() == []
    assert list(ablage.verzeichnis.iterdir()) == []
    for tabelle in ("ereignis", "ereignis_beleg", "akte_dokument", "dokument", "akte_teilungstag"):
        assert zaehle(verbindung, f"SELECT count(*) FROM {tabelle}") == 0, tabelle  # noqa: S608
    assert zaehle(verbindung, "SELECT count(*) FROM konto") == vorher - konten
    # Den Gläubiger nutzt keine andere Akte mehr; er verschwindet mit.
    assert client.get(f"{V}/glaeubiger").json() == []
    assert client.delete(f"{V}/akten/{akte}").status_code == 404


def test_glaeubiger_einer_anderen_akte_bleibt(client: TestClient) -> None:
    glaeubiger_id = glaeubiger(client)
    akte = neue_akte(client, glaeubiger_id)
    andere = neue_akte(client, glaeubiger_id)
    assert client.get(f"{V}/akten/{akte}").json()["loeschung"]["glaeubiger"] is False
    assert client.delete(f"{V}/akten/{akte}").status_code == 204
    assert [g["id"] for g in client.get(f"{V}/glaeubiger").json()] == [glaeubiger_id]
    assert client.get(f"{V}/akten/{andere}").status_code == 200


def test_akte_mit_buchungen_bleibt(
    client: TestClient,
    verbindung: sessionmaker[Session],
    ablage: Ablage,
) -> None:
    akte = neue_akte(client, glaeubiger(client))
    bestandteil(client, akte)
    hochladen(client, akte, PDF)
    buchungen = zaehle(verbindung, "SELECT count(*) FROM buchung")
    assert client.get(f"{V}/akten/{akte}").json()["loeschung"] == {
        "moeglich": False,
        "ereignisse": 0,
        "dokumente": 1,
        "wiedervorlagen": 0,
        "glaeubiger": True,
    }

    antwort = client.delete(f"{V}/akten/{akte}")

    assert antwort.status_code == 409
    assert "nur schließen" in antwort.json()["detail"]
    assert client.get(f"{V}/akten/{akte}").status_code == 200
    assert len(client.get(f"{V}/akten/{akte}/dokumente").json()) == 1
    assert len(list(ablage.verzeichnis.iterdir())) == 1
    assert zaehle(verbindung, "SELECT count(*) FROM buchung") == buchungen


def test_auch_eine_stornierte_zahlung_ist_eine_buchung(client: TestClient) -> None:
    """Storno und Ursprung bleiben im Ledger (Kap. 4.1); die Akte ist nicht mehr löschbar."""
    akte = neue_akte(client, glaeubiger(client))
    zahlung = client.post(
        f"{V}/akten/{akte}/zahlungen", json={"datum": "2026-12-01", "betrag": "50.00"}
    ).json()["id"]
    antwort = client.post(f"{V}/akten/{akte}/zahlungen/{zahlung}/storno")
    assert antwort.status_code in {200, 201, 204}, antwort.text
    assert client.get(f"{V}/akten/{akte}").json()["loeschung"]["moeglich"] is False
    assert client.delete(f"{V}/akten/{akte}").status_code == 409


def test_unbekannte_akte(client: TestClient) -> None:
    assert client.delete(f"{V}/akten/{uuid.uuid4()}").status_code == 404
