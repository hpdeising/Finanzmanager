# SPDX-License-Identifier: AGPL-3.0-or-later
"""Die JSON-Schnittstelle gegen PostgreSQL (M5): Kern und Modul Verbindlichkeiten.

Jeder Test läuft in einer äußeren Transaktion, die am Ende zurückgerollt wird; die Commits
der Anwendung werden zu Savepoints. Alle Namen sind erfunden.
"""

import tomllib
from collections.abc import Iterator
from pathlib import Path
from typing import Any, cast

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import Engine
from sqlalchemy.orm import Session, sessionmaker

from app.api import erzeuge_app
from app.kern.haushalt import lege_haushalt_an
from app.kern.sicherheit import lege_benutzer_an
from app.kern.web.router import QUELLCODE_STANDARD, QUELLCODE_VARIABLE
from tests.anmeldung import ANMELDENAME, EINMALCODE, GUENSTIG, PASSWORT, melde_an, richte_ein

V = "/api/verbindlichkeiten"
PYPROJECT = Path(__file__).resolve().parents[2] / "pyproject.toml"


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


def akte_mit_hauptforderung(client: TestClient) -> str:
    glaeubiger = client.post(f"{V}/glaeubiger", json={"name": "Muster Inkasso"}).json()["id"]
    akte = client.post(
        f"{V}/akten", json={"glaeubiger_id": glaeubiger, "aktenzeichen_glaeubiger": "AZ-7"}
    )
    assert akte.status_code == 201, akte.text
    akte_id = akte.json()["id"]
    bestandteil = client.post(
        f"{V}/akten/{akte_id}/bestandteile",
        json={
            "kennung": "hauptforderung",
            "art": "hauptforderung",
            "betrag": "1000.00",
            "entstanden_am": "2024-01-15",
            "faellig_am": "2024-01-31",
            "zinsregeln": [{"typ": "gesetzlich_288_1", "ab": "2024-02-01"}],
        },
    )
    assert bestandteil.status_code == 201, bestandteil.text
    return akte_id


def detail(client: TestClient, akte_id: str, stichtag: str = "2025-06-30") -> dict[str, Any]:
    antwort = client.get(f"{V}/akten/{akte_id}", params={"stichtag": stichtag})
    assert antwort.status_code == 200, antwort.text
    return antwort.json()


# --- Kern ---------------------------------------------------------------------------------------


def test_info_mit_link_auf_den_quellcode(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    """AGPL-3.0 § 13: Die Oberfläche verlinkt auf den Quellcode der laufenden Version."""
    monkeypatch.delenv(QUELLCODE_VARIABLE, raising=False)
    info = client.get("/api/info").json()
    assert info["lizenz"] == "AGPL-3.0-or-later"
    assert info["quellcode"] == QUELLCODE_STANDARD
    monkeypatch.setenv(QUELLCODE_VARIABLE, "https://example.org/finanzmanager")
    assert client.get("/api/info").json()["quellcode"] == "https://example.org/finanzmanager"


def test_info_meldet_die_fassung_aus_pyproject(client: TestClient) -> None:
    """Die Oberfläche zeigt die Fassung, die ``backend/pyproject.toml`` festlegt."""
    with PYPROJECT.open("rb") as datei:
        fassung = tomllib.load(datei)["project"]["version"]
    assert client.get("/api/info").json()["version"] == fassung


def test_ohne_anmeldung_keine_akten(client: TestClient) -> None:
    assert client.get("/api/haushalt").status_code == 401
    assert client.get(f"{V}/akten").status_code == 401


def test_haushalt_nur_einmal(eingerichtet: TestClient) -> None:
    """Einrichtung mit Betriebsart ``einzel`` (Entscheidung vom 08.12.2026)."""
    assert eingerichtet.get("/api/haushalt").json() == {"betriebsart": "einzel", "bundesland": "SH"}
    zweite = eingerichtet.post(
        "/api/haushalt",
        json={
            "bundesland": "HH",
            "anmeldename": "max",
            "passwort": PASSWORT,
            "einmalcode": EINMALCODE,
        },
    )
    assert zweite.status_code == 409


def test_unbekanntes_bundesland(client: TestClient) -> None:
    antwort = client.post(
        "/api/haushalt",
        json={
            "bundesland": "XY",
            "anmeldename": ANMELDENAME,
            "passwort": PASSWORT,
            "einmalcode": EINMALCODE,
        },
    )
    assert antwort.status_code == 422


@pytest.mark.parametrize("betriebsart", ["einzel", "haushalt_gemeinsam", "haushalt_getrennt"])
def test_einrichtung_nimmt_keine_betriebsart_an(client: TestClient, betriebsart: str) -> None:
    """Die Einrichtung legt den Haushalt immer mit ``einzel`` an; die Betriebsart wählt der
    Verwalter erst beim Einladen der zweiten Person (Fachkonzept 11.2, E-53)."""
    antwort = client.post(
        "/api/haushalt",
        json={
            "bundesland": "SH",
            "anmeldename": ANMELDENAME,
            "passwort": PASSWORT,
            "einmalcode": EINMALCODE,
            "betriebsart": betriebsart,
        },
    )
    assert antwort.status_code == 422
    assert client.get("/api/sitzung").json()["eingerichtet"] is False


# --- Akten --------------------------------------------------------------------------------------


def test_akte_mit_berechnung_fristen_verjaehrung_und_status(eingerichtet: TestClient) -> None:
    akte_id = akte_mit_hauptforderung(eingerichtet)
    zahlung = eingerichtet.post(
        f"{V}/akten/{akte_id}/zahlungen", json={"datum": "2025-02-03", "betrag": "150.00"}
    )
    assert zahlung.status_code == 201, zahlung.text
    mahnbescheid = eingerichtet.post(
        f"{V}/akten/{akte_id}/ereignisse",
        json={"typ": "zustellung_mahnbescheid", "datum": "2025-03-03"},
    )
    assert mahnbescheid.status_code == 201, mahnbescheid.text

    akte = detail(eingerichtet, akte_id)

    assert akte["glaeubiger_name"] == "Muster Inkasso"
    assert [(z["stelle"], z["aktenzeichen"], z["vertreter"]) for z in akte["aktenzeichen"]] == [
        ("glaeubiger", "AZ-7", None)
    ]
    assert akte["vertreter"] is None
    assert akte["parameter"]["anrechnung"] == "bgb_367"
    assert akte["bestandteile"][0]["betrag"] == "1000.00"
    berechnung = akte["berechnung"]
    for feld in ("hauptforderung", "zinsen", "kosten", "restschuld", "ueberzahlung"):
        assert isinstance(berechnung[feld], str), feld
    assert berechnung["abschnitte"]
    assert [f["name"] for f in akte["fristen"]] == ["Widerspruch gegen Mahnbescheid"]
    assert akte["fristen"][0]["ende"] == "2025-03-17"
    assert akte["verjaehrung"]
    assert akte["verjaehrung_pflichthinweis"].startswith("Verjährung tritt nicht von selbst ein")
    assert akte["status"]["status"] == "mahnverfahren"
    typen = [(e["typ"], e["betrag"]) for e in akte["ereignisse"]]
    assert typen == [("zahlung", "150.00"), ("zustellung_mahnbescheid", None)]


def test_aktenliste_mit_status_und_restschuld(eingerichtet: TestClient) -> None:
    akte_id = akte_mit_hauptforderung(eingerichtet)
    eingerichtet.post(
        f"{V}/akten/{akte_id}/zahlungen", json={"datum": "2024-01-20", "betrag": "1000.00"}
    )
    (zeile,) = eingerichtet.get(f"{V}/akten", params={"stichtag": "2024-01-31"}).json()
    assert zeile["id"] == akte_id
    assert zeile["glaeubiger_name"] == "Muster Inkasso"
    assert zeile["restschuld"] == "0.00"
    assert zeile["status"] == "nachwirkung"


def test_storno_einer_zahlung(eingerichtet: TestClient) -> None:
    akte_id = akte_mit_hauptforderung(eingerichtet)
    zahlung_id = eingerichtet.post(
        f"{V}/akten/{akte_id}/zahlungen", json={"datum": "2024-01-20", "betrag": "1000.00"}
    ).json()["id"]
    pfad = f"{V}/akten/{akte_id}/zahlungen/{zahlung_id}/storno"
    assert eingerichtet.post(pfad).status_code == 204
    assert eingerichtet.post(pfad).status_code == 409
    akte = detail(eingerichtet, akte_id, "2024-01-31")
    assert akte["ereignisse"][0]["storniert"] is True
    assert akte["status"]["status"] == "offen"


def test_ereignis_loeschen_aber_keine_zahlung(eingerichtet: TestClient) -> None:
    akte_id = akte_mit_hauptforderung(eingerichtet)
    ereignis_id = eingerichtet.post(
        f"{V}/akten/{akte_id}/ereignisse", json={"typ": "anerkenntnis", "datum": "2025-01-02"}
    ).json()["id"]
    zahlung_id = eingerichtet.post(
        f"{V}/akten/{akte_id}/zahlungen", json={"datum": "2025-02-03", "betrag": "10.00"}
    ).json()["id"]
    assert eingerichtet.delete(f"{V}/akten/{akte_id}/ereignisse/{ereignis_id}").status_code == 204
    assert eingerichtet.delete(f"{V}/akten/{akte_id}/ereignisse/{zahlung_id}").status_code == 422


def test_rate_im_ratenplan(eingerichtet: TestClient) -> None:
    """Optionaler Betrag ``rate`` bei ``ratenplan_vereinbart``, als Text (29.11.2026)."""
    akte_id = akte_mit_hauptforderung(eingerichtet)
    antwort = eingerichtet.post(
        f"{V}/akten/{akte_id}/ereignisse",
        json={"typ": "ratenplan_vereinbart", "datum": "2025-01-02", "rate": "50.00"},
    )
    assert antwort.status_code == 201, antwort.text
    (ereignis,) = detail(eingerichtet, akte_id)["ereignisse"]
    assert (ereignis["typ"], ereignis["rate"]) == ("ratenplan_vereinbart", "50.00")
    als_zahl = eingerichtet.post(
        f"{V}/akten/{akte_id}/ereignisse",
        json={"typ": "ratenplan_vereinbart", "datum": "2025-01-02", "rate": 50.0},
    )
    assert als_zahl.status_code == 422
    falscher_typ = eingerichtet.post(
        f"{V}/akten/{akte_id}/ereignisse",
        json={"typ": "anerkenntnis", "datum": "2025-01-02", "rate": "50.00"},
    )
    assert falscher_typ.status_code == 422


def test_angaben_zur_eintragungsanordnung(eingerichtet: TestClient) -> None:
    """Optional DR-Aktenzeichen und Gerichtsvollzieher (Kap. 4.5, 9; 08.12.2026).

    Leere Eingaben und Leerzeichen am Rand fallen weg; bei anderen Ereignissen gibt es beides
    nicht.
    """
    akte_id = akte_mit_hauptforderung(eingerichtet)
    antwort = eingerichtet.post(
        f"{V}/akten/{akte_id}/ereignisse",
        json={
            "typ": "eintragungsanordnung",
            "datum": "2025-03-01",
            "bekanntgabe_am": "2025-03-04",
            "dr_aktenzeichen": " DR II 123/26 ",
            "gerichtsvollzieher": "",
        },
    )
    assert antwort.status_code == 201, antwort.text
    (ereignis,) = detail(eingerichtet, akte_id)["ereignisse"]
    assert ereignis["dr_aktenzeichen"] == "DR II 123/26"
    assert ereignis["gerichtsvollzieher"] is None
    assert ereignis["bekanntgabe_am"] == "2025-03-04"
    falscher_typ = eingerichtet.post(
        f"{V}/akten/{akte_id}/ereignisse",
        json={"typ": "anerkenntnis", "datum": "2025-01-02", "gerichtsvollzieher": "G. Beispiel"},
    )
    assert falscher_typ.status_code == 422
    zeilenumbruch = eingerichtet.post(
        f"{V}/akten/{akte_id}/ereignisse",
        json={"typ": "eintragungsanordnung", "datum": "2025-03-01", "dr_aktenzeichen": "DR\nII"},
    )
    assert zeilenumbruch.status_code == 422


def test_zahlung_nicht_ueber_ereignisse(eingerichtet: TestClient) -> None:
    akte_id = akte_mit_hauptforderung(eingerichtet)
    antwort = eingerichtet.post(
        f"{V}/akten/{akte_id}/ereignisse", json={"typ": "zahlung", "datum": "2025-02-03"}
    )
    assert antwort.status_code == 422


@pytest.mark.parametrize("betrag", [150, 150.5, "15O.00", "1e3x"])
def test_betraege_nur_als_text(eingerichtet: TestClient, betrag: object) -> None:
    """CLAUDE.md, Geld: Beträge in JSON als String, nie als Zahl."""
    akte_id = akte_mit_hauptforderung(eingerichtet)
    antwort = eingerichtet.post(
        f"{V}/akten/{akte_id}/zahlungen", json={"datum": "2025-02-03", "betrag": betrag}
    )
    assert antwort.status_code == 422


def test_unbekannte_akte(eingerichtet: TestClient) -> None:
    pfad = f"{V}/akten/00000000-0000-0000-0000-000000000000"
    assert eingerichtet.get(pfad).status_code == 404
    antwort = eingerichtet.post(f"{pfad}/zahlungen", json={"datum": "2025-02-03", "betrag": "1.00"})
    assert antwort.status_code == 404


def test_doppelte_kennung(eingerichtet: TestClient) -> None:
    akte_id = akte_mit_hauptforderung(eingerichtet)
    antwort = eingerichtet.post(
        f"{V}/akten/{akte_id}/bestandteile",
        json={
            "kennung": "hauptforderung",
            "art": "hauptforderung",
            "betrag": "1.00",
            "entstanden_am": "2024-01-15",
        },
    )
    assert antwort.status_code == 422


def test_unbekannte_felder_werden_abgelehnt(eingerichtet: TestClient) -> None:
    antwort = eingerichtet.post(f"{V}/glaeubiger", json={"name": "Beispiel AG", "status": "x"})
    assert antwort.status_code == 422


def test_ohne_bundesland_keine_fristen(client: TestClient) -> None:
    """Ohne Bundesland keine Feiertage: Fristen und Verjährung fehlen mit Hinweis."""
    app = cast(FastAPI, client.app)
    fabrik = cast("sessionmaker[Session]", app.state.sitzungen)
    with fabrik() as session:
        haushalt = lege_haushalt_an(session, betriebsart="einzel")
        lege_benutzer_an(
            session,
            haushalt_id=haushalt.id,
            anmeldename=ANMELDENAME,
            passwort=PASSWORT,
            hasher=GUENSTIG,
        )
        session.commit()
    melde_an(client)
    akte_id = akte_mit_hauptforderung(client)
    akte = detail(client, akte_id)
    assert akte["fristen"] is None
    assert akte["verjaehrung"] is None
    assert any("Bundesland" in h for h in akte["hinweise"])
    assert akte["berechnung"] is not None


# --- OpenAPI ------------------------------------------------------------------------------------


def test_openapi_beschreibt_betraege_als_text(client: TestClient) -> None:
    """Die Oberfläche erzeugt ihre Typen aus der OpenAPI-Beschreibung (CLAUDE.md, Stack)."""
    schema = client.get("/openapi.json").json()
    zahlung = schema["components"]["schemas"]["ZahlungEingabe"]["properties"]["betrag"]
    assert zahlung["type"] == "string"
    berechnung = schema["components"]["schemas"]["Berechnung"]["properties"]
    assert all(berechnung[f]["type"] == "string" for f in ("restschuld", "zinsen"))


# --- Lizenzen -----------------------------------------------------------------------------------


def test_lizenzen_des_servers(client: TestClient) -> None:
    """Fachkonzept 11.3: Laufzeit-Abhängigkeiten mit Lizenz und Text, ohne Entwicklungswerkzeuge."""
    eintraege = {e["name"].lower(): e for e in client.get("/api/lizenzen").json()}
    for paket in ("fastapi", "sqlalchemy", "pydantic", "psycopg", "alembic", "uvicorn"):
        assert paket in eintraege, paket
        assert eintraege[paket]["lizenz"] != "keine Angabe"
        assert eintraege[paket]["text"], paket
    for werkzeug in ("pytest", "ruff", "pyright", "hypothesis"):
        assert werkzeug not in eintraege, werkzeug
    # httpx2 war nur für Tests da; seit M9c braucht das MCP-SDK es zur Laufzeit.
    assert eintraege["httpx2"]["text"]


def test_bestandteil_ohne_entstehungstag(eingerichtet: TestClient) -> None:
    """Entscheidung vom 21.11.2026: ohne entstanden_am gegen Eröffnung, am Eröffnungstag."""
    akte_id = akte_mit_hauptforderung(eingerichtet)
    antwort = eingerichtet.post(
        f"{V}/akten/{akte_id}/bestandteile",
        json={"kennung": "kosten", "art": "kosten_vorgerichtlich", "betrag": "12.00"},
    )
    assert antwort.status_code == 201, antwort.text
    kosten = [b for b in detail(eingerichtet, akte_id)["bestandteile"] if b["kennung"] == "kosten"]
    assert kosten[0]["entstanden_am"] is None
