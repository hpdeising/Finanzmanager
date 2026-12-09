# SPDX-License-Identifier: AGPL-3.0-or-later
"""Schnittstelle des gemerkten Absenders (Fachkonzept Kap. 9, E-47).

Jeder Test läuft in einer äußeren Transaktion, die am Ende zurückgerollt wird. Alle Namen und
Anschriften sind erfunden.
"""

from collections.abc import Iterator
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import Engine, select
from sqlalchemy.orm import Session, sessionmaker

from app.api import erzeuge_app
from app.kern.dokumente import Ablage
from app.module.verbindlichkeiten.db import Absender
from tests.anmeldung import GUENSTIG, PASSWORT, melde_an, richte_ein

PFAD = "/api/verbindlichkeiten/absender"
ABSENDER = {
    "name": "Erika Beispiel",
    "zeilen": ["Testweg 1"],
    "plz": "12345",
    "ort": "Beispielstadt",
}


@pytest.fixture
def umgebung(
    app_engine: Engine, tmp_path: Path
) -> Iterator[tuple[TestClient, sessionmaker[Session]]]:
    with app_engine.connect() as verbindung:
        transaktion = verbindung.begin()
        fabrik = sessionmaker(
            bind=verbindung, join_transaction_mode="create_savepoint", expire_on_commit=False
        )
        app = erzeuge_app(fabrik, passwort_hasher=GUENSTIG, dokumente=Ablage(tmp_path))
        with TestClient(app) as client:
            richte_ein(client)
            yield client, fabrik
        transaktion.rollback()


@pytest.fixture
def client(umgebung: tuple[TestClient, sessionmaker[Session]]) -> TestClient:
    return umgebung[0]


def test_nichts_gemerkt(client: TestClient) -> None:
    antwort = client.get(PFAD)
    assert antwort.status_code == 200, antwort.text
    assert antwort.json() == {"absender": None}
    assert antwort.headers["Cache-Control"] == "no-store"


def test_merken_lesen_vergessen(client: TestClient) -> None:
    assert client.put(PFAD, json=ABSENDER).status_code == 204
    assert client.get(PFAD).json() == {"absender": ABSENDER}
    assert client.delete(PFAD).status_code == 204
    assert client.get(PFAD).json() == {"absender": None}


def test_vergessen_ohne_gemerkten(client: TestClient) -> None:
    assert client.delete(PFAD).status_code == 204


def test_ersetzen(client: TestClient) -> None:
    client.put(PFAD, json=ABSENDER)
    neu = {**ABSENDER, "zeilen": ["Neuer Weg 2", "Hinterhaus"]}
    assert client.put(PFAD, json=neu).status_code == 204
    assert client.get(PFAD).json() == {"absender": neu}


def test_in_der_datenbank_nur_verschluesselt(
    umgebung: tuple[TestClient, sessionmaker[Session]],
) -> None:
    client, fabrik = umgebung
    client.put(PFAD, json=ABSENDER)
    with fabrik() as session:
        inhalt = session.scalars(select(Absender.inhalt)).one()
    assert b"Erika" not in inhalt
    assert b"Testweg" not in inhalt


def test_bleibt_nach_neuer_anmeldung(client: TestClient) -> None:
    """Der DEK ist derselbe; der Absender lässt sich in jeder neuen Sitzung lesen."""
    client.put(PFAD, json=ABSENDER)
    assert client.post("/api/abmeldung").status_code == 204
    melde_an(client)
    assert client.get(PFAD).json() == {"absender": ABSENDER}


def test_bleibt_nach_neuem_passwort(client: TestClient) -> None:
    client.put(PFAD, json=ABSENDER)
    antwort = client.post(
        "/api/zugang/passwort",
        json={"passwort": PASSWORT, "neues_passwort": "Bratkartoffel-17"},
    )
    assert antwort.status_code == 200, antwort.text
    melde_an(client, passwort="Bratkartoffel-17")
    assert client.get(PFAD).json() == {"absender": ABSENDER}


def test_ungueltig(client: TestClient) -> None:
    assert client.put(PFAD, json={**ABSENDER, "zeilen": ["a"] * 5}).status_code == 422
    assert client.put(PFAD, json={"zeilen": []}).status_code == 422


def test_nur_angemeldet(client: TestClient) -> None:
    client.post("/api/abmeldung")
    assert client.get(PFAD).status_code == 401
    assert client.put(PFAD, json=ABSENDER).status_code == 401
    assert client.delete(PFAD).status_code == 401
