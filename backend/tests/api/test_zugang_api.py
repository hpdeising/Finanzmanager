# SPDX-License-Identifier: AGPL-3.0-or-later
"""Wiederherstellungsschlüssel, Passwort ändern und vergessen über die Schnittstelle (E-42).

Jeder Test läuft in einer äußeren Transaktion, die am Ende zurückgerollt wird. Alle Namen sind
erfunden.
"""

from collections.abc import Iterator
from typing import Any, cast

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import Engine, select
from sqlalchemy.orm import Session, sessionmaker

from app.api import erzeuge_app
from app.kern.haushalt import lege_haushalt_an
from app.kern.sicherheit import ADRESS_HEADER, SPERRE_NACH, GeraeteSperre, lege_benutzer_an
from app.kern.web.abhaengigkeiten import CSRF_HEADER, SITZUNG_COOKIE
from app.kern.web.anmeldung import FEHLSCHLAG_WIEDERHERSTELLUNG
from tests.anmeldung import ANMELDENAME, EINMALCODE, GUENSTIG, PASSWORT, melde_an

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


def richte_ein(client: TestClient) -> dict[str, Any]:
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
    client.headers[CSRF_HEADER] = daten["csrf_token"]
    return daten


@pytest.fixture
def schluessel(client: TestClient) -> str:
    """Wiederherstellungsschlüssel der Einrichtung."""
    return richte_ein(client)["wiederherstellungsschluessel"]


def bestaetige(client: TestClient, schluessel: str) -> int:
    antwort = client.post(
        f"{Z}/wiederherstellungsschluessel/bestaetigung",
        json={"wiederherstellungsschluessel": schluessel},
    )
    return antwort.status_code


def bestaetigt(client: TestClient) -> bool | None:
    return client.get("/api/sitzung").json()["wiederherstellung_bestaetigt"]


def vergessen(
    client: TestClient,
    schluessel: str,
    neues_passwort: str = NEU,
    kopf: dict[str, str] | None = None,
) -> Any:
    client.cookies.clear()
    client.headers.pop(CSRF_HEADER, None)
    return client.post(
        "/api/passwort-vergessen",
        json={
            "anmeldename": ANMELDENAME,
            "wiederherstellungsschluessel": schluessel,
            "neues_passwort": neues_passwort,
        },
        headers=kopf,
    )


def nur_cookie(client: TestClient, token: str) -> None:
    """Genau dieses Sitzungscookie senden, wie ein kopiertes Cookie."""
    client.cookies.clear()
    client.cookies.set(SITZUNG_COOKIE, token, path="/api")


def anmeldung(client: TestClient, passwort: str) -> int:
    antwort = client.post("/api/anmeldung", json={"anmeldename": ANMELDENAME, "passwort": passwort})
    return antwort.status_code


# --- Wiederherstellungsschlüssel ----------------------------------------------------------------


def test_einrichtung_gibt_den_schluessel_genau_einmal(client: TestClient) -> None:
    daten = richte_ein(client)
    assert daten["wiederherstellung_bestaetigt"] is False
    assert len(daten["wiederherstellungsschluessel"]) == 39
    assert client.get("/api/sitzung").json()["wiederherstellungsschluessel"] is None


def test_bestaetigung(client: TestClient, schluessel: str) -> None:
    assert bestaetige(client, FALSCH) == 422
    assert bestaetigt(client) is False
    assert bestaetige(client, schluessel.lower()) == 200
    assert bestaetigt(client) is True


def test_neuer_schluessel_nur_mit_passwort(client: TestClient, schluessel: str) -> None:
    bestaetige(client, schluessel)
    pfad = f"{Z}/wiederherstellungsschluessel"
    assert client.post(pfad, json={"passwort": "falsches Passwort"}).status_code == 403
    antwort = client.post(pfad, json={"passwort": PASSWORT})
    assert antwort.status_code == 201
    neu = antwort.json()["wiederherstellungsschluessel"]
    assert neu != schluessel
    assert bestaetigt(client) is False
    assert bestaetige(client, schluessel) == 422
    assert bestaetige(client, neu) == 200


def test_aenderungen_brauchen_das_csrf_token(client: TestClient, schluessel: str) -> None:
    client.headers.pop(CSRF_HEADER)
    assert bestaetige(client, schluessel) == 403
    pfad = f"{Z}/wiederherstellungsschluessel"
    assert client.post(pfad, json={"passwort": PASSWORT}).status_code == 403
    antwort = client.post(f"{Z}/passwort", json={"passwort": PASSWORT, "neues_passwort": NEU})
    assert antwort.status_code == 403


def test_benutzer_ohne_schluessel_bekommt_ihn_bei_der_anmeldung(client: TestClient) -> None:
    """Installationen aus M8-1 haben noch keinen DEK (Entscheidung vom 08.12.2026)."""
    fabrik = cast("sessionmaker[Session]", cast(FastAPI, client.app).state.sitzungen)
    with fabrik() as session:
        haushalt = lege_haushalt_an(session, betriebsart="einzel", bundesland="SH")
        lege_benutzer_an(
            session,
            haushalt_id=haushalt.id,
            anmeldename=ANMELDENAME,
            passwort=PASSWORT,
            hasher=GUENSTIG,
        )
        session.commit()
    antwort = client.post("/api/anmeldung", json={"anmeldename": ANMELDENAME, "passwort": PASSWORT})
    daten = antwort.json()
    assert daten["wiederherstellungsschluessel"] is not None
    assert daten["wiederherstellung_bestaetigt"] is False
    melde_an(client)
    assert client.get("/api/sitzung").json()["wiederherstellungsschluessel"] is None


# --- Passwort ändern ----------------------------------------------------------------------------


def test_passwort_aendern(client: TestClient, schluessel: str) -> None:
    alt_token = client.cookies[SITZUNG_COOKIE]
    pfad = f"{Z}/passwort"
    falsch = client.post(pfad, json={"passwort": "falsches Passwort", "neues_passwort": NEU})
    assert falsch.status_code == 403
    kurz = client.post(pfad, json={"passwort": PASSWORT, "neues_passwort": "kurz"})
    assert kurz.status_code == 422
    antwort = client.post(pfad, json={"passwort": PASSWORT, "neues_passwort": NEU})
    assert antwort.status_code == 200, antwort.text
    client.headers[CSRF_HEADER] = antwort.json()["csrf_token"]
    assert client.cookies[SITZUNG_COOKIE] != alt_token
    assert client.get("/api/haushalt").status_code == 200
    # Die alte Sitzung ist beendet, auch mit kopiertem Cookie.
    neu_token = client.cookies[SITZUNG_COOKIE]
    nur_cookie(client, alt_token)
    assert client.get("/api/haushalt").status_code == 401
    nur_cookie(client, neu_token)
    assert anmeldung(client, PASSWORT) == 401
    assert anmeldung(client, NEU) == 200
    # Der Wiederherstellungsschlüssel öffnet weiter denselben DEK.
    assert vergessen(client, schluessel, "Spiegelei-und-Spinat").status_code == 200


# --- Passwort vergessen -------------------------------------------------------------------------


def test_passwort_vergessen(client: TestClient, schluessel: str) -> None:
    alt_token = client.cookies[SITZUNG_COOKIE]
    antwort = vergessen(client, schluessel)
    assert antwort.status_code == 200, antwort.text
    daten = antwort.json()
    assert (daten["angemeldet"], daten["wiederherstellung_bestaetigt"]) == (True, True)
    client.headers[CSRF_HEADER] = daten["csrf_token"]
    assert client.get("/api/haushalt").status_code == 200
    neu_token = client.cookies[SITZUNG_COOKIE]
    nur_cookie(client, alt_token)
    assert client.get("/api/haushalt").status_code == 401, "alle Sitzungen enden"
    nur_cookie(client, neu_token)
    assert anmeldung(client, PASSWORT) == 401
    assert anmeldung(client, NEU) == 200


@pytest.mark.parametrize("eingabe", [FALSCH, "", "kein Schlüssel"])
def test_falscher_schluessel(client: TestClient, schluessel: str, eingabe: str) -> None:
    antwort = vergessen(client, eingabe)
    assert antwort.status_code == 401
    assert antwort.json() == {"detail": FEHLSCHLAG_WIEDERHERSTELLUNG}
    assert "set-cookie" not in antwort.headers
    assert schluessel not in antwort.text


def test_sperre_gilt_auch_fuer_passwort_vergessen(client: TestClient, schluessel: str) -> None:
    for _ in range(SPERRE_NACH):
        assert vergessen(client, FALSCH).status_code == 401
    assert vergessen(client, schluessel).status_code == 401
    assert anmeldung(client, PASSWORT) == 401
    fabrik = cast("sessionmaker[Session]", cast(FastAPI, client.app).state.sitzungen)
    with fabrik() as session:
        assert session.scalars(select(GeraeteSperre.gesperrt_bis)).one() is not None


def test_sperre_von_passwort_vergessen_je_geraet(client: TestClient, schluessel: str) -> None:
    """E-42 mit der Sperre je Gerät: Ein anderes Gerät setzt das Passwort trotzdem zurück."""
    tablet = {ADRESS_HEADER: "192.0.2.10"}
    for _ in range(SPERRE_NACH):
        assert vergessen(client, FALSCH, kopf=tablet).status_code == 401
    antwort = vergessen(client, schluessel, kopf=tablet)
    assert (antwort.status_code, antwort.json()) == (401, {"detail": FEHLSCHLAG_WIEDERHERSTELLUNG})
    assert vergessen(client, schluessel, kopf={ADRESS_HEADER: "192.0.2.11"}).status_code == 200


def test_kurzes_neues_passwort(client: TestClient, schluessel: str) -> None:
    antwort = vergessen(client, schluessel, "kurz")
    assert antwort.status_code == 422
    assert anmeldung(client, PASSWORT) == 200
