# SPDX-License-Identifier: AGPL-3.0-or-later
"""Einrichtung mit erstem Benutzer, Anmeldung, Sitzung und CSRF über die Schnittstelle.

Fachkonzept 11.1 und Entscheidung vom 08.12.2026. Jeder Test läuft in einer äußeren
Transaktion, die am Ende zurückgerollt wird. Alle Namen sind erfunden.
"""

import logging
import re
from collections.abc import Iterator
from datetime import timedelta
from typing import Any, cast

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import Engine, select
from sqlalchemy.orm import Session, sessionmaker

from app.api import erzeuge_app
from app.kern.haushalt import lege_haushalt_an
from app.kern.ledger import Buchung
from app.kern.sicherheit import (
    ADRESS_HEADER,
    EINMALCODE_VARIABLE,
    HOECHSTDAUER,
    INAKTIV,
    SPERRE_NACH,
    Benutzer,
    GeraeteSperre,
    jetzt,
    lege_benutzer_an,
    lege_schluessel_an,
)
from app.kern.sicherung import Sicherungsschluessel
from app.kern.web.abhaengigkeiten import CSRF_HEADER, SITZUNG_COOKIE
from app.kern.web.anmeldung import FEHLSCHLAG
from tests.anmeldung import ANMELDENAME, EINMALCODE, GUENSTIG, PASSWORT, melde_an, richte_ein
from tests.kern.sicherheit.test_zugang import vor_m9a

V = "/api/verbindlichkeiten"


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
def eingerichtet(client: TestClient) -> TestClient:
    richte_ein(client)
    return client


def sitzungen(client: TestClient) -> sessionmaker[Session]:
    return cast("sessionmaker[Session]", cast(FastAPI, client.app).state.sitzungen)


def anmeldung(client: TestClient, passwort: str = PASSWORT) -> int:
    antwort = client.post("/api/anmeldung", json={"anmeldename": ANMELDENAME, "passwort": passwort})
    return antwort.status_code


def abgemeldet(client: TestClient) -> TestClient:
    """Cookie und CSRF-Header verwerfen, ohne die Sitzung serverseitig zu beenden."""
    client.cookies.clear()
    client.headers.pop(CSRF_HEADER, None)
    return client


# --- Einrichtung --------------------------------------------------------------------------------


def test_sitzung_vor_der_einrichtung(client: TestClient) -> None:
    assert client.get("/api/sitzung").json() == {
        "eingerichtet": False,
        "angemeldet": False,
        "anmeldename": None,
        "csrf_token": None,
        "wiederherstellung_bestaetigt": None,
        "wiederherstellungsschluessel": None,
        "sicherungsauftrag": None,
        "schluesselwechsel_laeuft": None,
        "schluessel_umgestellt": None,
    }


def test_einrichtung_meldet_den_ersten_benutzer_an(client: TestClient) -> None:
    antwort = client.post(
        "/api/haushalt",
        json={
            "bundesland": "SH",
            "anmeldename": " Erika ",
            "passwort": PASSWORT,
            "einmalcode": EINMALCODE,
        },
    )
    assert antwort.status_code == 201, antwort.text
    daten = antwort.json()
    assert (daten["eingerichtet"], daten["angemeldet"], daten["anmeldename"]) == (
        True,
        True,
        "Erika",
    )
    cookie = antwort.headers["set-cookie"]
    for teil in ("HttpOnly", "SameSite=strict", "Path=/api", f"Max-Age={12 * 3600}"):
        assert teil.lower() in cookie.lower(), teil
    assert "secure" not in cookie.lower()
    assert daten["wiederherstellung_bestaetigt"] is False
    assert len(daten["wiederherstellungsschluessel"]) == 39
    sitzung = client.get("/api/sitzung").json()
    assert sitzung == {**daten, "wiederherstellungsschluessel": None}
    assert client.get("/api/haushalt").json() == {"betriebsart": "einzel", "bundesland": "SH"}


def test_cookie_secure_hinter_https(client: TestClient, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("FINANZMANAGER_COOKIE_SECURE", "1")
    antwort = client.post(
        "/api/haushalt",
        json={
            "bundesland": "SH",
            "anmeldename": ANMELDENAME,
            "passwort": PASSWORT,
            "einmalcode": EINMALCODE,
        },
    )
    assert "secure" in antwort.headers["set-cookie"].lower()


@pytest.mark.parametrize(
    "eingabe",
    [
        {"bundesland": "SH", "anmeldename": ANMELDENAME, "passwort": "zu kurz"},
        {"bundesland": "SH", "anmeldename": "   ", "passwort": PASSWORT},
        {"bundesland": "SH", "anmeldename": ANMELDENAME},
        {"bundesland": "SH", "anmeldename": ANMELDENAME, "passwort": PASSWORT, "betriebsart": "x"},
        {"anmeldename": ANMELDENAME, "passwort": PASSWORT},
        {"bundesland": "SH", "anmeldename": ANMELDENAME, "passwort": 42},
    ],
)
def test_einrichtung_prueft_die_eingabe(client: TestClient, eingabe: dict[str, object]) -> None:
    """Keine Antwort wiederholt Passwort oder Einmalcode, auch keine Prüfung des Formats."""
    antwort = client.post("/api/haushalt", json={**eingabe, "einmalcode": EINMALCODE})
    assert antwort.status_code == 422
    assert PASSWORT not in antwort.text
    assert EINMALCODE not in antwort.text
    assert client.get("/api/sitzung").json()["eingerichtet"] is False


# --- Einmalcode der Einrichtung (Fachkonzept 11.1, 11.2) ----------------------------------------


def _einrichtung(client: TestClient, einmalcode: object) -> Any:  # Antwort des TestClient
    return client.post(
        "/api/haushalt",
        json={
            "bundesland": "SH",
            "anmeldename": ANMELDENAME,
            "passwort": PASSWORT,
            "einmalcode": einmalcode,
        },
    )


def test_einrichtung_verlangt_den_einmalcode(client: TestClient) -> None:
    antwort = client.post(
        "/api/haushalt",
        json={"bundesland": "SH", "anmeldename": ANMELDENAME, "passwort": PASSWORT},
    )
    assert antwort.status_code == 422
    assert PASSWORT not in antwort.text
    assert client.get("/api/sitzung").json()["eingerichtet"] is False


@pytest.mark.parametrize("einmalcode", ["", "KXRT-4M9P-ZW7R", "kxrt-4m9p", 123456789012])
def test_falscher_einmalcode(client: TestClient, einmalcode: object) -> None:
    antwort = _einrichtung(client, einmalcode)
    assert antwort.status_code in (403, 422), antwort.text
    if antwort.status_code == 403:
        assert antwort.json() == {"detail": "Der Einmalcode stimmt nicht."}
    assert EINMALCODE not in antwort.text
    assert EINMALCODE.replace("-", "") not in antwort.text
    assert "set-cookie" not in antwort.headers
    assert client.get("/api/sitzung").json()["eingerichtet"] is False


def test_einmalcode_wie_im_terminal_abgeschrieben(client: TestClient) -> None:
    """Kleinbuchstaben, Leerzeichen statt Bindestrichen: derselbe Code."""
    antwort = _einrichtung(client, " kxrt 4m9p zw7q ")
    assert antwort.status_code == 201, antwort.text
    assert EINMALCODE not in antwort.text


def test_einmalcode_gilt_bis_zur_einrichtung(client: TestClient) -> None:
    """Ein Fehlversuch verbraucht den Code nicht; die erfolgreiche Einrichtung schon."""
    assert _einrichtung(client, "KXRT-4M9P-ZW7R").status_code == 403
    assert _einrichtung(client, EINMALCODE).status_code == 201
    zweite = _einrichtung(client, EINMALCODE)
    assert zweite.status_code == 409
    assert EINMALCODE not in zweite.text


@pytest.mark.parametrize("wert", [None, "", "1234"])
def test_ohne_einmalcode_am_server_keine_einrichtung(
    client: TestClient, monkeypatch: pytest.MonkeyPatch, wert: str | None
) -> None:
    """Fehlt der Code in der Umgebung des Servers (oder ist er zu kurz), bleibt die
    Einrichtung gesperrt, statt jedem offenzustehen."""
    if wert is None:
        monkeypatch.delenv(EINMALCODE_VARIABLE)
    else:
        monkeypatch.setenv(EINMALCODE_VARIABLE, wert)
    antwort = _einrichtung(client, wert or EINMALCODE)
    assert antwort.status_code == 503
    assert "install.sh" in antwort.json()["detail"]
    assert client.get("/api/sitzung").json()["eingerichtet"] is False


def test_einmalcode_nicht_im_protokoll(
    client: TestClient, caplog: pytest.LogCaptureFixture
) -> None:
    caplog.set_level(logging.DEBUG)
    # Die Einträge stammen vom Testclient; für den Chat sind sie sonst abgeschaltet (E-66).
    caplog.set_level(logging.DEBUG, logger="httpx2")
    _einrichtung(client, "KXRT-4M9P-ZW7R")
    _einrichtung(client, EINMALCODE)
    assert caplog.records
    assert EINMALCODE not in caplog.text
    assert "KXRT-4M9P-ZW7R" not in caplog.text


def test_sitzung_verraet_den_einmalcode_nicht(client: TestClient) -> None:
    assert EINMALCODE not in client.get("/api/sitzung").text
    assert EINMALCODE not in client.get("/api/info").text


# --- Anmeldung ----------------------------------------------------------------------------------


def test_anmelden_und_abmelden(eingerichtet: TestClient) -> None:
    client = abgemeldet(eingerichtet)
    assert client.get(f"{V}/akten").status_code == 401
    melde_an(client, anmeldename="ERIKA")
    assert client.get(f"{V}/akten").status_code == 200
    assert client.post("/api/abmeldung").status_code == 204
    assert client.get(f"{V}/akten").status_code == 401
    assert client.get("/api/sitzung").json()["angemeldet"] is False


def test_abmeldung_beendet_die_sitzung_auch_fuer_ein_kopiertes_cookie(
    eingerichtet: TestClient,
) -> None:
    token = eingerichtet.cookies[SITZUNG_COOKIE]
    csrf = eingerichtet.headers[CSRF_HEADER]
    assert eingerichtet.post("/api/abmeldung").status_code == 204
    eingerichtet.cookies.set(SITZUNG_COOKIE, token, path="/api")
    eingerichtet.headers[CSRF_HEADER] = csrf
    assert eingerichtet.get(f"{V}/akten").status_code == 401


@pytest.mark.parametrize(
    ("anmeldename", "passwort"),
    [(ANMELDENAME, "falsches Passwort"), ("max", PASSWORT), ("", "")],
)
def test_fehlschlag_sieht_immer_gleich_aus(
    eingerichtet: TestClient, anmeldename: str, passwort: str
) -> None:
    client = abgemeldet(eingerichtet)
    antwort = client.post("/api/anmeldung", json={"anmeldename": anmeldename, "passwort": passwort})
    assert antwort.status_code == 401
    assert antwort.json() == {"detail": FEHLSCHLAG}
    assert "set-cookie" not in antwort.headers


def test_sperre_nach_fuenf_fehlversuchen(eingerichtet: TestClient) -> None:
    """Der Zähler bleibt erhalten, obwohl die Anfrage mit 401 endet (eigener Commit). Ohne
    ``X-Real-IP`` ist es der Rechner der Installation."""
    client = abgemeldet(eingerichtet)
    for _ in range(SPERRE_NACH):
        assert anmeldung(client, "falsches Passwort") == 401
    antwort = client.post("/api/anmeldung", json={"anmeldename": ANMELDENAME, "passwort": PASSWORT})
    assert (antwort.status_code, antwort.json()) == (401, {"detail": FEHLSCHLAG})
    with sitzungen(client)() as session:
        sperre = session.scalars(select(GeraeteSperre)).one()
        assert (sperre.geraet, sperre.gesperrt_bis is not None) == ("lokal", True)


def anmeldung_von(
    client: TestClient, adresse: str | None, passwort: str = PASSWORT, **kopf: str
) -> int:
    if adresse is not None:
        kopf[ADRESS_HEADER] = adresse
    antwort = client.post(
        "/api/anmeldung", json={"anmeldename": ANMELDENAME, "passwort": passwort}, headers=kopf
    )
    return antwort.status_code


def test_sperre_je_geraet(eingerichtet: TestClient) -> None:
    """Fünf Fehlversuche von einem Gerät im Heimnetz sperren nur dieses Gerät (Kap. 11.1)."""
    client = abgemeldet(eingerichtet)
    for _ in range(SPERRE_NACH):
        assert anmeldung_von(client, "192.0.2.10", "falsches Passwort") == 401
    assert anmeldung_von(client, "192.0.2.10") == 401
    assert anmeldung_von(client, "192.0.2.11") == 200
    assert anmeldung_von(client, None) == 200


def test_ipv6_je_64(eingerichtet: TestClient) -> None:
    client = abgemeldet(eingerichtet)
    for nummer in range(1, SPERRE_NACH + 1):
        assert anmeldung_von(client, f"2001:db8:1:2::{nummer}", "falsches Passwort") == 401
    assert anmeldung_von(client, "2001:db8:1:2:ffff:ffff:ffff:ffff") == 401
    assert anmeldung_von(client, "2001:db8:1:3::1") == 200


def test_nur_x_real_ip_zaehlt(eingerichtet: TestClient) -> None:
    """``X-Forwarded-For`` und ähnliche Angaben des Clients ändern das Gerät nicht."""
    client = abgemeldet(eingerichtet)
    for nummer in range(SPERRE_NACH):
        assert (
            anmeldung_von(
                client,
                None,
                "falsches Passwort",
                **{
                    "X-Forwarded-For": f"203.0.113.{nummer}",
                    "Forwarded": f"for=203.0.113.{nummer}",
                },
            )
            == 401
        )
    assert anmeldung_von(client, None, **{"X-Forwarded-For": "203.0.113.99"}) == 401
    assert anmeldung_von(client, "192.0.2.10", **{"X-Forwarded-For": "203.0.113.99"}) == 200


def test_adresse_weder_gespeichert_noch_protokolliert(
    eingerichtet: TestClient, caplog: pytest.LogCaptureFixture
) -> None:
    client = abgemeldet(eingerichtet)
    with caplog.at_level(logging.DEBUG):
        for _ in range(SPERRE_NACH):
            anmeldung_von(client, "192.0.2.10", "falsches Passwort")
    assert "192.0.2.10" not in caplog.text
    with sitzungen(client)() as session:
        kennungen = session.scalars(select(GeraeteSperre.geraet)).all()
    assert len(kennungen) == 1
    assert re.fullmatch("[0-9a-f]{64}", kennungen[0])
    assert "192.0.2.10" not in kennungen[0]


def test_erste_anmeldung_nach_dem_update_meldet_die_umstellung(client: TestClient) -> None:
    """Nur die Antwort der ersten Anmeldung nach dem Update nennt die Umstellung; die Oberfläche
    sagt dann, dass der bisherige Wiederherstellungsschlüssel nur noch ältere Sicherungen öffnet
    (E-56). Der neue ist noch nicht bestätigt (E-42)."""
    with sitzungen(client)() as session:
        vor_m9a(session)
        session.commit()

    erste = client.post("/api/anmeldung", json={"anmeldename": ANMELDENAME, "passwort": PASSWORT})

    assert erste.status_code == 200, erste.text
    daten = erste.json()
    assert daten["schluessel_umgestellt"] is True
    assert daten["wiederherstellungsschluessel"]
    assert daten["wiederherstellung_bestaetigt"] is False
    client.headers[CSRF_HEADER] = daten["csrf_token"]
    assert client.get("/api/sitzung").json()["schluessel_umgestellt"] is None
    zweite = client.post("/api/anmeldung", json={"anmeldename": ANMELDENAME, "passwort": PASSWORT})
    assert zweite.json()["schluessel_umgestellt"] is None
    assert zweite.json()["wiederherstellungsschluessel"] is None


def test_gewoehnliche_anmeldung_meldet_keine_umstellung(eingerichtet: TestClient) -> None:
    client = abgemeldet(eingerichtet)
    antwort = client.post("/api/anmeldung", json={"anmeldename": ANMELDENAME, "passwort": PASSWORT})
    assert antwort.json()["schluessel_umgestellt"] is None


# --- Sitzung und CSRF ---------------------------------------------------------------------------


def test_ohne_csrf_token_keine_aenderung(eingerichtet: TestClient) -> None:
    csrf = eingerichtet.headers.pop(CSRF_HEADER)
    neu = {"name": "Muster Inkasso"}
    assert eingerichtet.post(f"{V}/glaeubiger", json=neu).status_code == 403
    eingerichtet.headers[CSRF_HEADER] = "0" * 64
    assert eingerichtet.post(f"{V}/glaeubiger", json=neu).status_code == 403
    assert eingerichtet.post("/api/abmeldung").status_code == 403
    eingerichtet.headers[CSRF_HEADER] = csrf
    assert eingerichtet.post(f"{V}/glaeubiger", json=neu).status_code == 201


def test_lesen_ohne_csrf_token(eingerichtet: TestClient) -> None:
    eingerichtet.headers.pop(CSRF_HEADER)
    assert eingerichtet.get(f"{V}/akten").status_code == 200
    assert eingerichtet.get("/api/haushalt").status_code == 200


def test_csrf_token_gilt_nur_fuer_seine_sitzung(eingerichtet: TestClient) -> None:
    altes = eingerichtet.headers[CSRF_HEADER]
    melde_an(eingerichtet)
    assert eingerichtet.headers[CSRF_HEADER] != altes
    eingerichtet.headers[CSRF_HEADER] = altes
    assert eingerichtet.post(f"{V}/glaeubiger", json={"name": "X"}).status_code == 403


@pytest.mark.parametrize(
    "spaeter",
    [INAKTIV, HOECHSTDAUER],
    ids=["inaktiv", "hoechstdauer"],
)
def test_sitzung_laeuft_ab(
    eingerichtet: TestClient, monkeypatch: pytest.MonkeyPatch, spaeter: timedelta
) -> None:
    zeitpunkt = jetzt() + spaeter
    monkeypatch.setattr("app.kern.web.abhaengigkeiten.jetzt", lambda: zeitpunkt)
    monkeypatch.setattr("app.kern.web.anmeldung.jetzt", lambda: zeitpunkt)
    assert eingerichtet.get(f"{V}/akten").status_code == 401
    assert eingerichtet.get("/api/sitzung").json()["angemeldet"] is False


def test_oeffentliche_routen(client: TestClient) -> None:
    for pfad in ("/api/info", "/api/lizenzen", "/api/sitzung"):
        assert client.get(pfad).status_code == 200, pfad


# --- erfasst_von --------------------------------------------------------------------------------


def test_buchung_nennt_den_erfassenden_benutzer(eingerichtet: TestClient) -> None:
    """``buchung.erfasst_von`` (Fachkonzept 4.4) kommt aus der Sitzung, nicht vom Client."""
    glaeubiger = eingerichtet.post(f"{V}/glaeubiger", json={"name": "Muster Inkasso"}).json()["id"]
    akte_id = eingerichtet.post(
        f"{V}/akten", json={"glaeubiger_id": glaeubiger, "aktenzeichen_glaeubiger": "AZ-7"}
    ).json()["id"]
    bestandteil = eingerichtet.post(
        f"{V}/akten/{akte_id}/bestandteile",
        json={
            "kennung": "hauptforderung",
            "art": "hauptforderung",
            "betrag": "1000.00",
            "entstanden_am": "2024-01-15",
            "faellig_am": "2024-01-31",
            "zinsregeln": [],
        },
    )
    assert bestandteil.status_code == 201, bestandteil.text
    zahlung = eingerichtet.post(
        f"{V}/akten/{akte_id}/zahlungen", json={"datum": "2025-02-03", "betrag": "150.00"}
    )
    assert zahlung.status_code == 201, zahlung.text
    with sitzungen(eingerichtet)() as session:
        benutzer_id = session.scalars(select(Benutzer.id)).one()
        erfasser = set(session.scalars(select(Buchung.erfasst_von)).all())
    assert erfasser == {benutzer_id}


def test_einrichtung_und_anmeldung_legen_den_sicherungsschluessel_an(
    eingerichtet: TestClient,
) -> None:
    """Der Sicherungsschlüssel entsteht, solange der DEK in der Hand ist (E-44); einmal."""
    with sitzungen(eingerichtet)() as session:
        erstes = session.scalars(select(Sicherungsschluessel.oeffentlich)).one()
    assert anmeldung(abgemeldet(eingerichtet)) == 200
    with sitzungen(eingerichtet)() as session:
        assert session.scalars(select(Sicherungsschluessel.oeffentlich)).all() == [erstes]


def test_anmeldung_legt_fehlenden_sicherungsschluessel_an(client: TestClient) -> None:
    """Haushalte aus der Zeit vor Migration 0010 bekommen ihn bei der nächsten Anmeldung."""
    with sitzungen(client)() as session:
        haushalt = lege_haushalt_an(session, betriebsart="einzel", bundesland="SH")
        benutzer = lege_benutzer_an(
            session,
            haushalt_id=haushalt.id,
            anmeldename=ANMELDENAME,
            passwort=PASSWORT,
            hasher=GUENSTIG,
        )
        lege_schluessel_an(
            session, benutzer=benutzer, passwort=PASSWORT, hasher=GUENSTIG, zeitpunkt=jetzt()
        )
        session.commit()
        assert session.scalars(select(Sicherungsschluessel)).all() == []
    assert anmeldung(client) == 200
    with sitzungen(client)() as session:
        assert len(session.scalars(select(Sicherungsschluessel)).all()) == 1
