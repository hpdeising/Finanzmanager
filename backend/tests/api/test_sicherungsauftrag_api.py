# SPDX-License-Identifier: AGPL-3.0-or-later
"""Aufträge an den Sicherungsdienst über die Schnittstelle (Fachkonzept 11.1, E-44).

Auslöser sind Passwortänderung, Zurücksetzen mit dem Wiederherstellungsschlüssel und ein neu
bestätigter Wiederherstellungsschlüssel. Erledigt werden die Aufträge vom Dienst; hier geht es
nur um Anlegen und Lesen. Jeder Test läuft in einer äußeren Transaktion, die am Ende
zurückgerollt wird. Alle Namen sind erfunden.
"""

import uuid
from collections.abc import Iterator
from typing import Any, cast

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import Engine, select
from sqlalchemy.orm import Session, sessionmaker

from app.api import erzeuge_app
from app.kern.sicherung.modelle import Sicherungsauftrag
from app.kern.web.abhaengigkeiten import CSRF_HEADER
from tests.anmeldung import ANMELDENAME, EINMALCODE, GUENSTIG, PASSWORT

Z = "/api/zugang"
NEU = "Bratkartoffeln-mit-Ei"
FALSCH = "AAAA-AAAA-AAAA-AAAA-AAAA-AAAA-AAAA-AAAA"


@pytest.fixture
def client(app_engine: Engine) -> Iterator[TestClient]:
    with app_engine.connect() as verbindung:
        transaktion = verbindung.begin()
        fabrik = sessionmaker(
            bind=verbindung, join_transaction_mode="create_savepoint", expire_on_commit=False
        )
        try:
            with TestClient(erzeuge_app(fabrik, passwort_hasher=GUENSTIG)) as testclient:
                yield testclient
        finally:
            transaktion.rollback()


@pytest.fixture
def schluessel(client: TestClient) -> str:
    """Wiederherstellungsschlüssel der Einrichtung."""
    antwort = client.post(
        "/api/haushalt",
        json={
            "bundesland": "SH",
            "anmeldename": ANMELDENAME,
            "passwort": PASSWORT,
            "einmalcode": EINMALCODE,
        },
    )
    assert antwort.status_code == 201, antwort.text
    daten = antwort.json()
    assert daten["sicherungsauftrag"] is None
    client.headers[CSRF_HEADER] = daten["csrf_token"]
    return daten["wiederherstellungsschluessel"]


def auftraege(client: TestClient) -> dict[uuid.UUID, tuple[str, str]]:
    """Anlass und Status je Auftrag. Alle Aufträge eines Tests entstehen in derselben äußeren
    Transaktion und tragen daher dasselbe ``angelegt_am``."""
    fabrik = cast("sessionmaker[Session]", cast(FastAPI, client.app).state.sitzungen)
    with fabrik() as session:
        zeilen = session.execute(
            select(Sicherungsauftrag.id, Sicherungsauftrag.anlass, Sicherungsauftrag.status)
        ).all()
        return {z.id: (z.anlass, z.status) for z in zeilen}


def bestaetige(client: TestClient, eingabe: str) -> Any:
    return client.post(
        f"{Z}/wiederherstellungsschluessel/bestaetigung",
        json={"wiederherstellungsschluessel": eingabe},
    )


def stand(client: TestClient, auftrag_id: object) -> Any:
    return client.get(f"/api/sicherungsauftraege/{auftrag_id}")


def test_erste_bestaetigung_beauftragt_eine_sicherung(client: TestClient, schluessel: str) -> None:
    assert bestaetige(client, FALSCH).status_code == 422
    assert auftraege(client) == {}

    antwort = bestaetige(client, schluessel)

    assert antwort.status_code == 200, antwort.text
    auftrag_id = antwort.json()["sicherungsauftrag"]
    assert auftraege(client) == {
        uuid.UUID(auftrag_id): ("wiederherstellungsschluessel_bestaetigt", "offen")
    }
    # Wer denselben Schlüssel noch einmal bestätigt, ändert nichts an der Sicherung.
    noch_einmal = bestaetige(client, schluessel)
    assert noch_einmal.status_code == 200
    assert noch_einmal.json() == {"sicherungsauftrag": None}
    assert len(auftraege(client)) == 1


def test_neuer_schluessel_beauftragt_erst_mit_der_bestaetigung(
    client: TestClient, schluessel: str
) -> None:
    bestaetige(client, schluessel)
    antwort = client.post(f"{Z}/wiederherstellungsschluessel", json={"passwort": PASSWORT})
    assert antwort.status_code == 201
    assert len(auftraege(client)) == 1

    bestaetigt = bestaetige(client, antwort.json()["wiederherstellungsschluessel"])

    assert bestaetigt.status_code == 200
    neu = uuid.UUID(bestaetigt.json()["sicherungsauftrag"])
    assert len(auftraege(client)) == 2
    assert auftraege(client)[neu] == ("wiederherstellungsschluessel_bestaetigt", "offen")


def test_passwortaenderung_beauftragt_eine_sicherung(client: TestClient, schluessel: str) -> None:
    bestaetige(client, schluessel)
    pfad = f"{Z}/passwort"
    falsch = client.post(pfad, json={"passwort": "falsches Passwort", "neues_passwort": NEU})
    assert falsch.status_code == 403
    kurz = client.post(pfad, json={"passwort": PASSWORT, "neues_passwort": "kurz"})
    assert kurz.status_code == 422
    assert len(auftraege(client)) == 1

    antwort = client.post(pfad, json={"passwort": PASSWORT, "neues_passwort": NEU})

    assert antwort.status_code == 200, antwort.text
    auftrag_id = antwort.json()["sicherungsauftrag"]
    assert len(auftraege(client)) == 2
    assert auftraege(client)[uuid.UUID(auftrag_id)] == ("passwort_geaendert", "offen")
    client.headers[CSRF_HEADER] = antwort.json()["csrf_token"]
    assert stand(client, auftrag_id).json() == {
        "id": auftrag_id,
        "status": "offen",
        "datei": None,
        "fehler": None,
    }


def test_zuruecksetzen_beauftragt_eine_sicherung(client: TestClient, schluessel: str) -> None:
    client.cookies.clear()
    client.headers.pop(CSRF_HEADER, None)
    eingabe = {"anmeldename": ANMELDENAME, "neues_passwort": NEU}
    falsch = client.post(
        "/api/passwort-vergessen", json={**eingabe, "wiederherstellungsschluessel": FALSCH}
    )
    assert falsch.status_code == 401
    assert auftraege(client) == {}

    antwort = client.post(
        "/api/passwort-vergessen", json={**eingabe, "wiederherstellungsschluessel": schluessel}
    )

    assert antwort.status_code == 200, antwort.text
    auftrag_id = antwort.json()["sicherungsauftrag"]
    assert auftraege(client) == {uuid.UUID(auftrag_id): ("passwort_zurueckgesetzt", "offen")}
    assert stand(client, auftrag_id).json()["status"] == "offen"


def test_anmeldung_beauftragt_nichts(client: TestClient, schluessel: str) -> None:
    bestaetige(client, schluessel)
    antwort = client.post("/api/anmeldung", json={"anmeldename": ANMELDENAME, "passwort": PASSWORT})
    assert antwort.status_code == 200
    assert antwort.json()["sicherungsauftrag"] is None
    assert client.get("/api/sitzung").json()["sicherungsauftrag"] is None
    assert len(auftraege(client)) == 1


def test_stand_nur_angemeldet_und_nur_eigene(client: TestClient, schluessel: str) -> None:
    auftrag_id = bestaetige(client, schluessel).json()["sicherungsauftrag"]
    assert stand(client, uuid.uuid4()).status_code == 404
    client.cookies.clear()
    assert stand(client, auftrag_id).status_code == 401
