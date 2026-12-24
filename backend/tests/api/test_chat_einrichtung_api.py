# SPDX-License-Identifier: AGPL-3.0-or-later
"""Einrichtung des Chats auf der Seite „Zugang“ über die Schnittstelle (E-66, M9d).

Der Anbieter ist ein nachgestellter Server auf diesem Rechner (``tests/kern/sprachmodell``); kein
Test ruft einen echten auf. Alle Namen, Schlüssel und Modelle sind erfunden.
"""

import json
import logging
import uuid
from collections.abc import Iterator, Sequence
from ipaddress import ip_network
from pathlib import Path
from typing import Any, cast

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import select, text

from app.kern.audit import handle_als
from app.kern.sicherheit import ChatEinrichtung
from app.kern.sicherheit.schluesselbund import schluesselbund_des_benutzers
from app.kern.sprachmodell import Ausgang, Netzregel
from app.kern.sprachmodell.einrichtung import SchluesselNichtLesbarError, ziel_der_person
from app.kern.web.abhaengigkeiten import CSRF_HEADER
from app.kern.web.chat import PRUEFANWEISUNG, PRUEFSATZ
from tests.anmeldung import ANMELDENAME, PASSWORT
from tests.api.test_schluesselwechsel_api import (
    PASSWOERTER,
    Umgebung,
    als,
    benutzer_id,
    dek_des_clients,
    entferne,
    umgebung,
    zu_dritt,
)
from tests.api.test_zugang_api import NEU, richte_ein, vergessen
from tests.kern.sprachmodell.anbieter import (
    Server,
    als_json,
    als_strom,
    ausgang,
    nachgestellter_anbieter,
)

__all__ = ["umgebung"]

Z = "/api/zugang/chat"
SCHLUESSEL = "erfundener-schluessel-9Z"
FERTIG = {"choices": [{"delta": {"content": "bereit"}, "finish_reason": "stop"}]}


@pytest.fixture
def server(umgebung: Umgebung) -> Iterator[Server]:
    with nachgestellter_anbieter() as server:
        cast("FastAPI", umgebung.client.app).state.ausgang = ausgang()
        yield server


@pytest.fixture
def client(umgebung: Umgebung) -> TestClient:
    richte_ein(umgebung.client)
    return umgebung.client


def schalte_ein(client: TestClient, **angaben: Any) -> Any:
    eingabe = {"passwort": PASSWORT, "anbieter": "openai", "schluessel": SCHLUESSEL, **angaben}
    return client.put(Z, json=eingabe)


def mit_server(client: TestClient, server: Server, modell: str | None = "modell-x") -> None:
    antwort = schalte_ein(client, anbieter="anderer", adresse=server.adresse)
    assert antwort.status_code == 200, antwort.text
    if modell is not None:
        assert client.put(f"{Z}/modell", json={"modell": modell}).status_code == 200


def eingerichtet(client: TestClient) -> bool:
    return client.get(Z).json()["eingerichtet"]


# --- Einschalten --------------------------------------------------------------------------------


def test_standardmaessig_aus_mit_den_adressen_der_anbieter(client: TestClient) -> None:
    stand = client.get(Z).json()
    assert stand["eingerichtet"] is False
    assert stand["anbieter"] is None
    # Alphabetisch, ohne Vorauswahl; die Oberfläche zeigt vor dem Einschalten, wohin Daten gehen.
    assert [a["anbieter"] for a in stand["feste_adressen"]] == [
        "anthropic",
        "google",
        "mistral",
        "openai",
    ]
    assert all(a["adresse"].startswith("https://") for a in stand["feste_adressen"])


def test_einschalten_und_entfernen(client: TestClient) -> None:
    antwort = schalte_ein(client)
    assert antwort.status_code == 200, antwort.text
    stand = client.get(Z).json()
    assert stand == antwort.json()
    assert (stand["eingerichtet"], stand["anbieter"]) == (True, "openai")
    assert (stand["schluessel_gespeichert"], stand["modell"]) == (True, None)
    assert client.delete(Z).status_code == 204
    assert eingerichtet(client) is False
    assert client.delete(Z).status_code == 204


def test_nur_mit_dem_passwort(client: TestClient) -> None:
    antwort = schalte_ein(client, passwort="falsch-falsch")
    assert antwort.status_code == 403
    assert eingerichtet(client) is False
    assert client.put(Z, json={"anbieter": "openai", "schluessel": "x"}).status_code == 422


def test_braucht_sitzung_und_csrf_token(client: TestClient) -> None:
    csrf = client.headers.pop(CSRF_HEADER)
    assert schalte_ein(client).status_code == 403
    assert client.post(f"{Z}/modelle").status_code == 403
    client.headers[CSRF_HEADER] = csrf
    client.cookies.clear()
    assert client.get(Z).status_code == 401


@pytest.mark.parametrize(
    "angaben",
    [
        {"anbieter": "sonstwer"},
        {"schluessel": None},
        {"schluessel": "   "},
        {"schluessel": "mit leerzeichen"},
        {"schluessel": "schlüssel"},
        {"schluessel": "x" * 4001},
        {"adresse": "https://ki.example"},  # nur bei „Anderer Anbieter“
        {"anbieter": "anderer"},
        {"anbieter": "anderer", "adresse": "ki.example"},
        {"anbieter": "anderer", "adresse": "https://a:b@ki.example"},
    ],
)
def test_ungueltige_angaben(client: TestClient, angaben: dict[str, Any]) -> None:
    antwort = schalte_ein(client, **angaben)
    assert antwort.status_code == 422, antwort.text
    schluessel = angaben.get("schluessel")
    if schluessel and schluessel.strip():
        assert schluessel not in antwort.text
    assert eingerichtet(client) is False


def test_modell_bleibt_nur_beim_selben_anbieter(client: TestClient) -> None:
    schalte_ein(client)
    wahl = {"modell": "modell-x", "denkaufwand": "high", "antwort_hoechstens": 5000}
    assert client.put(f"{Z}/modell", json=wahl).status_code == 200
    assert schalte_ein(client, schluessel="neuer-schluessel").json()["modell"] == "modell-x"
    stand = schalte_ein(client, anbieter="mistral").json()
    assert (stand["modell"], stand["denkaufwand"]) == (None, None)


@pytest.mark.parametrize("wahl", [{"modell": ""}, {"modell": "a b"}, {"modell": "x", "x": 1}])
def test_ungueltige_wahl(client: TestClient, wahl: dict[str, Any]) -> None:
    schalte_ein(client)
    assert client.put(f"{Z}/modell", json=wahl).status_code == 422


def test_ohne_einrichtung_keine_verbindung(client: TestClient, server: Server) -> None:
    """S2: Ohne Einrichtung und ohne Handlung geht nichts hinaus."""
    assert client.post(f"{Z}/modelle").status_code == 409
    assert client.post(f"{Z}/pruefung").status_code == 409
    assert client.put(f"{Z}/modell", json={"modell": "x"}).status_code == 409
    mit_server(client, server, modell=None)
    client.get(Z)
    assert client.post(f"{Z}/pruefung").status_code == 409  # noch kein Modell
    assert server.anfragen == []


# --- Nur für sich selbst ------------------------------------------------------------------------


def test_jede_person_nur_fuer_sich(umgebung: Umgebung) -> None:
    """Auch die Verwalterin sieht und ändert nur ihre eigene Einrichtung."""
    client = umgebung.client
    zu_dritt(umgebung)
    als(client, "jonas")
    schalte_ein(client, passwort=PASSWOERTER["jonas"], anbieter="mistral")
    assert eingerichtet(client) is True
    als(client, ANMELDENAME)
    assert eingerichtet(client) is False
    assert client.delete(Z).status_code == 204
    als(client, "jonas")
    assert eingerichtet(client) is True


# --- Modelle und „Verbindung prüfen“ ------------------------------------------------------------


def test_modelle_mit_stufen_aus_den_stammdaten(client: TestClient, server: Server) -> None:
    """Meldet die Schnittstelle keine Stufen, gelten die Stammdaten; unbekannt bleibt offen."""
    mit_server(client, server, modell=None)
    server.antwortet(als_json({"data": [{"id": "modell-b"}, {"id": "modell-a"}]}))
    antwort = client.post(f"{Z}/modelle")
    assert antwort.status_code == 200, antwort.text
    leer = {"stufen": None, "standard": None, "antwort_hoechstens": None}
    assert antwort.json() == [
        {"kennung": "modell-a", "name": "modell-a", **leer},
        {"kennung": "modell-b", "name": "modell-b", **leer},
    ]


def test_pruefung_sendet_einen_festen_satz(client: TestClient, server: Server) -> None:
    mit_server(client, server)
    server.antwortet(als_strom([FERTIG]))
    assert client.post(f"{Z}/pruefung").status_code == 204
    (anfrage,) = server.anfragen
    assert anfrage.kopf["authorization"] == f"Bearer {SCHLUESSEL}"
    assert anfrage.koerper["messages"] == [
        {"role": "system", "content": PRUEFANWEISUNG},
        {"role": "user", "content": PRUEFSATZ},
    ]
    assert "tools" not in anfrage.koerper


def test_fehler_in_eigenen_worten(client: TestClient, server: Server) -> None:
    mit_server(client, server)
    server.antwortet(als_json({"error": {"message": f"falsch: {SCHLUESSEL}"}}, 401))
    antwort = client.post(f"{Z}/pruefung")
    assert antwort.status_code == 502
    assert "nimmt den API-Schlüssel nicht an" in antwort.json()["detail"]
    assert SCHLUESSEL not in antwort.text


def test_adresse_auf_einen_dienst_der_installation(client: TestClient) -> None:
    async def loese_auf(_name: str, _port: int) -> Sequence[str]:
        return ["172.18.0.2"]

    netze = frozenset({ip_network("172.18.0.0/16")})
    cast("FastAPI", client.app).state.ausgang = Ausgang(
        regel=Netzregel(loese_auf=loese_auf, netze=lambda: netze)
    )
    for name in ("db:5432", "gotenberg:3000", "frontend"):
        schalte_ein(client, anbieter="anderer", adresse=f"http://{name}")
        antwort = client.post(f"{Z}/modelle")
        assert antwort.status_code == 422
        assert "gesperrt" in antwort.json()["detail"]


# --- Der Schlüssel bleibt geheim und verschwindet -------------------------------------------------


def test_schluessel_steht_in_keiner_antwort_und_keinem_protokoll(
    client: TestClient, server: Server, umgebung: Umgebung, caplog: pytest.LogCaptureFixture
) -> None:
    server.antwortet(
        als_json({"data": [{"id": "modell-x"}]}),
        als_strom([FERTIG]),
        als_json({"error": {"message": SCHLUESSEL}}, 500),
    )
    with caplog.at_level(logging.DEBUG):
        antworten = [
            schalte_ein(client, anbieter="anderer", adresse=server.adresse),
            client.post(f"{Z}/modelle"),
            client.put(f"{Z}/modell", json={"modell": "modell-x"}),
            client.post(f"{Z}/pruefung"),
            client.post(f"{Z}/pruefung"),
            client.get(Z),
        ]
    assert [a.status_code for a in antworten] == [200, 200, 200, 204, 502, 200]
    # Auch nicht gekürzt: weder Anfang noch Ende.
    for teil in (SCHLUESSEL, SCHLUESSEL[:8], SCHLUESSEL[-6:]):
        assert all(teil not in a.text for a in antworten)
        assert teil not in caplog.text
    meldungen = [r.getMessage() for r in caplog.records if r.name == "app.kern.web.chat"]
    assert [m.rsplit(" ", 1)[-1] for m in meldungen] == ["ok", "ok", "ueberlastet"]
    assert "modell.test" not in caplog.text
    assert "modell-x" not in " ".join(meldungen)
    with umgebung.fabrik() as session:
        zeile = session.execute(text("SELECT CAST(c AS text) FROM chat_einrichtung c")).scalar_one()
        assert SCHLUESSEL.encode().hex() not in zeile
        assert SCHLUESSEL not in zeile


def test_schluessel_oeffnet_sich_nur_unter_seiner_person(umgebung: Umgebung) -> None:
    """Benutzer und Zweck stehen in den Zusatzdaten: Kopiert unter eine andere Person, bleibt der
    Schlüssel zu, obwohl beide denselben DEK haben."""
    client = umgebung.client
    zu_dritt(umgebung)
    schalte_ein(client)
    als(client, "jonas")
    assert schalte_ein(client, passwort=PASSWOERTER["jonas"]).status_code == 200
    als(client, ANMELDENAME)
    erika, jonas = (uuid.UUID(benutzer_id(client, name)) for name in (ANMELDENAME, "jonas"))
    dek = dek_des_clients(umgebung)
    with umgebung.fabrik() as session:
        handle_als(session, erika)
        bund = schluesselbund_des_benutzers(session, erika, dek)
        ziel = ziel_der_person(session, erika, bund)
        assert ziel is not None
        assert (ziel.schluessel, ziel.adresse) == (SCHLUESSEL, "https://api.openai.com/v1")
        assert SCHLUESSEL not in repr(ziel)
        session.get_one(ChatEinrichtung, jonas).schluessel = session.get_one(
            ChatEinrichtung, erika
        ).schluessel
        session.flush()
        with pytest.raises(SchluesselNichtLesbarError):
            ziel_der_person(session, jonas, bund)


def test_audit_log_nennt_felder_nie_werte(client: TestClient, umgebung: Umgebung) -> None:
    schalte_ein(client)
    client.put(f"{Z}/modell", json={"modell": "modell-x", "denkaufwand": "high"})
    client.delete(Z)
    with umgebung.fabrik() as session:
        session.execute(text("SET CONSTRAINTS ALL IMMEDIATE"))
        eintraege = session.execute(
            text(
                "SELECT aktion, zugang, felder FROM audit_log"
                " WHERE entitaet_typ = 'chat_einrichtung' ORDER BY id"
            )
        ).all()
    assert [tuple(e) for e in eintraege] == [
        ("anlegen", "anmeldung", None),
        ("aendern", "anmeldung", ["denkaufwand", "modell"]),
        ("loeschen", "anmeldung", None),
    ]


def test_passwort_vergessen_loescht_die_einrichtung(umgebung: Umgebung) -> None:
    client = umgebung.client
    schluessel = richte_ein(client)["wiederherstellungsschluessel"]
    schalte_ein(client)
    antwort = vergessen(client, schluessel)
    assert antwort.status_code == 200, antwort.text
    client.headers[CSRF_HEADER] = antwort.json()["csrf_token"]
    assert eingerichtet(client) is False


def test_passwort_aendern_laesst_die_einrichtung(client: TestClient) -> None:
    schalte_ein(client)
    antwort = client.post(
        "/api/zugang/passwort", json={"passwort": PASSWORT, "neues_passwort": NEU}
    )
    assert antwort.status_code == 200, antwort.text
    client.headers[CSRF_HEADER] = antwort.json()["csrf_token"]
    assert eingerichtet(client) is True


def test_schluesselwechsel_erfasst_den_api_schluessel(umgebung: Umgebung) -> None:
    """Entfernt jemand Jonas, verschwindet seine Einrichtung; Erikas Schlüssel kommt mit dem
    neuen DEK und bleibt lesbar."""
    client = umgebung.client
    zu_dritt(umgebung)
    schalte_ein(client)
    vorher = dek_des_clients(umgebung)
    assert entferne(client, "jonas").status_code == 200
    assert client.post("/api/schluesselwechsel/abschnitt").json()["laeuft"] is False
    dek = dek_des_clients(umgebung)
    assert dek != vorher
    with umgebung.fabrik() as session:
        zeile = session.scalars(select(ChatEinrichtung)).one()
        assert zeile.schluesselversion == 2
        bund = schluesselbund_des_benutzers(session, zeile.benutzer_id, dek)
        ziel = ziel_der_person(session, zeile.benutzer_id, bund)
        assert ziel is not None
        assert ziel.schluessel == SCHLUESSEL


def test_schnittstelle_bietet_keinen_schluessel_an() -> None:
    """In der OpenAPI-Beschreibung steht der Schlüssel nur in der Eingabe."""
    wurzel = Path(__file__).resolve().parents[3]
    schemas = json.loads((wurzel / "frontend" / "openapi.json").read_text(encoding="utf-8"))[
        "components"
    ]["schemas"]
    mit_schluessel = {n for n, s in schemas.items() if "schluessel" in s.get("properties", {})}
    assert "ChatEinrichtungEingabe" in mit_schluessel
    assert "ChatEinrichtungAusgabe" not in mit_schluessel
