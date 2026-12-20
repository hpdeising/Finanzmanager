# SPDX-License-Identifier: AGPL-3.0-or-later
"""Sicherheitsprüfung S1: Der MCP-Server ist nur lokal erreichbar (Kap. 11.1; M9c, E-64).

Kein neuer Port, kein neuer Dienst: Compose veröffentlicht nur die Oberfläche an 127.0.0.1 und
im Heimnetz-Betrieb den Dienst ``https``. Der Server läuft nur auf Abruf über ``docker compose
exec`` im Backend-Container und spricht nur stdio. Das Zugangstoken steht nirgends in Compose,
``.env.example`` oder im Image; es kommt beim Aufruf aus der Umgebung der MCP-App.
"""

import ast
from pathlib import Path
from typing import Any, Final

import yaml

from app.kern.mcp import server as mcp_server

WURZEL: Final = Path(__file__).resolve().parents[4]
COMPOSE: Final = WURZEL / "docker-compose.yml"


def _dienste() -> dict[str, dict[str, Any]]:
    inhalt = yaml.safe_load(COMPOSE.read_text(encoding="utf-8"))
    return inhalt["services"]


def test_compose_veroeffentlicht_nichts_neues() -> None:
    veroeffentlicht = {
        name: dienst["ports"] for name, dienst in _dienste().items() if "ports" in dienst
    }
    assert veroeffentlicht == {
        "frontend": ["127.0.0.1:${FINANZMANAGER_PORT:-8080}:80"],
        "https": ["${FINANZMANAGER_HTTPS_PORT:-443}:443"],
    }
    assert "ports" not in _dienste()["backend"]


def test_kein_dienst_fuer_den_mcp_server() -> None:
    for name, dienst in _dienste().items():
        assert "mcp" not in name
        for schluessel in ("command", "entrypoint"):
            assert "mcp" not in str(dienst.get(schluessel, "")), name


def test_token_steht_nicht_in_compose_und_vorlagen() -> None:
    for datei in (COMPOSE, WURZEL / ".env.example", WURZEL / "backend" / "Dockerfile"):
        assert mcp_server.TOKEN_VARIABLE not in datei.read_text(encoding="utf-8"), datei.name


def test_server_kennt_nur_stdio() -> None:
    """Kein HTTP, auch nicht auf 127.0.0.1: Der Server importiert keinen anderen Transport."""
    baum = ast.parse(Path(mcp_server.__file__).read_text(encoding="utf-8"))
    module: set[str] = set()
    for knoten in ast.walk(baum):
        if isinstance(knoten, ast.Import):
            module.update(alias.name for alias in knoten.names)
        elif isinstance(knoten, ast.ImportFrom) and knoten.module is not None:
            module.add(knoten.module)
    assert "mcp.server.stdio" in module
    teile = {teil for modul in module for teil in modul.split(".")}
    verboten = {"streamable_http", "sse", "uvicorn", "starlette", "socket", "http", "httpx"}
    assert teile.isdisjoint(verboten), sorted(teile & verboten)
