# SPDX-License-Identifier: AGPL-3.0-or-later
"""Die Web-API bindet die Router der Module nur über ihre Anmeldung beim Kern ein.

Die Module kommen über ``lade_module()``; ``app.api`` importiert kein Modul (CLAUDE.md,
Modulgrenzen). Alle bisherigen Pfade bleiben erreichbar, in derselben Reihenfolge und nur mit
Anmeldung (Fachkonzept 11.1). Die Tests brauchen keine Datenbank.
"""

import json
import re
import uuid
from pathlib import Path

import pytest
from fastapi.routing import APIRoute
from fastapi.testclient import TestClient
from sqlalchemy.orm import sessionmaker

from app.api import erzeuge_app
from app.kern.web.routerregister import REGISTER

DATEI = Path(__file__).resolve().parents[3] / "frontend" / "openapi.json"
METHODEN = {"get", "post", "put", "patch", "delete"}
PFADE = (
    "/api/verbindlichkeiten/",
    "/api/liquiditaet/",
    "/api/konten/",
    "/api/forderungen/",
    "/api/depot/",
)


@pytest.fixture
def client() -> TestClient:
    return TestClient(erzeuge_app(sitzungen=sessionmaker()))


def _pfade_der_module() -> set[tuple[str, str]]:
    """Methode und Pfad jeder Route, die ein Modul beim Kern angemeldet hat."""
    pfade: set[tuple[str, str]] = set()
    for eintrag in REGISTER.router():
        for route in eintrag.router.routes:
            assert isinstance(route, APIRoute)
            assert route.methods
            pfade |= {(methode.lower(), route.path) for methode in route.methods}
    return pfade


def test_module_melden_ihre_router_in_der_bisherigen_reihenfolge_an(client: TestClient) -> None:
    """Erst die Router von Verbindlichkeiten, dann der von Liquidität, wie bisher.

    Die Vorschläge (M9c), der Chat (M9d) und das Auslesen (M9e) kommen als fünfter bis siebter
    Router von Verbindlichkeiten dazu.
    """
    assert client.app is not None
    assert [r.kennung for r in REGISTER.router()] == [
        "verbindlichkeiten.akten",
        "verbindlichkeiten.dashboard",
        "verbindlichkeiten.dokumente",
        "verbindlichkeiten.schreiben",
        "verbindlichkeiten.vorschlaege",
        "verbindlichkeiten.chat",
        "verbindlichkeiten.auslesen",
        "liquiditaet.staende",
        "liquiditaet.vorschau",
        "konten.konten",
        "konten.wechselkurse",
        "konten.auszuege",
        "konten.gegenseiten",
        "forderungen.forderungen",
        "depot.depots",
        "depot.kursabruf",
        "depot.auszuege",
        "depot.dashboard",
    ]


def test_alle_bisherigen_pfade_sind_erreichbar(client: TestClient) -> None:
    """Jeder Pfad der Module aus ``frontend/openapi.json`` (Stand vor der Umstellung) ist
    angemeldet und antwortet ohne Sitzung mit 401, nicht mit 404 oder 405. Die übrigen Pfade
    prüft ``test_openapi.py``: Die Beschreibung bleibt byte-gleich."""
    dokument = json.loads(DATEI.read_text(encoding="utf-8"))
    erwartet = {
        (methode, pfad)
        for pfad, eintrag in dokument["paths"].items()
        for methode in eintrag
        if methode in METHODEN and pfad.startswith(PFADE)
    }
    assert any(pfad.startswith("/api/liquiditaet/") for _, pfad in erwartet)
    assert erwartet == _pfade_der_module()
    for methode, pfad in sorted(erwartet):
        antwort = client.request(methode, re.sub(r"\{[^}]+\}", str(uuid.uuid4()), pfad))
        assert antwort.status_code == 401, (methode, pfad, antwort.status_code)


def test_jede_route_eines_moduls_verlangt_eine_anmeldung(client: TestClient) -> None:
    """Ohne Sitzung antwortet jede angemeldete Route der Module mit 401, keine mit 404: Die API
    bindet jeden Router eines Moduls nur mit Anmeldung ein (Fachkonzept 11.1)."""
    pfade = _pfade_der_module()
    assert len(pfade) > 0
    for methode, pfad in sorted(pfade):
        antwort = client.request(methode, re.sub(r"\{[^}]+\}", str(uuid.uuid4()), pfad))
        assert antwort.status_code == 401, (methode, pfad, antwort.status_code)
