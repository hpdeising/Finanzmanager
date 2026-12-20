# SPDX-License-Identifier: AGPL-3.0-or-later
"""Ende zu Ende über stdio: der Einstieg ``finanzmanager-mcp`` als eigener Prozess (M9c, E-64).

So startet ihn eine MCP-App über ``docker compose exec -T -e FINANZMANAGER_MCP_TOKEN backend
finanzmanager-mcp``: Token und Adresse der Datenbank kommen aus der Umgebung, die Befehlszeile
trägt nichts davon. Der Prozess braucht festgeschriebene Daten; der Test legt sie deshalb in
einer eigenen Datenbank an, die er am Ende löscht. Alle Namen sind erfunden.
"""

import sys
from collections.abc import Iterator
from pathlib import Path
from typing import Any, cast

import anyio
import mcp_types as types
import pytest
from mcp import Client, StdioServerParameters
from sqlalchemy import URL
from sqlalchemy.orm import Session

from app.kern.audit import handle_als
from app.kern.db.engine import URL_VARIABLE, erzeuge_engine
from app.kern.mcp.server import ABGELEHNT, TOKEN_VARIABLE
from app.kern.sicherheit.sprachmodell import widerrufe
from tests.anmeldung import ANMELDENAME
from tests.datenbank import Sitzungsdatenbank, neue_testdatenbank
from tests.kern.sicherheit.test_sprachmodell import freischalten
from tests.kern.sicherheit.test_zugang import mit_schluessel

EINSTIEG = Path(sys.executable).parent / "finanzmanager-mcp"


@pytest.fixture
def eigene_datenbank(admin_url: URL) -> Iterator[Sitzungsdatenbank]:
    with neue_testdatenbank(admin_url) as datenbank:
        yield datenbank


def _parameter(datenbank: Sitzungsdatenbank, token: str) -> StdioServerParameters:
    return StdioServerParameters(
        command=str(EINSTIEG),
        env={URL_VARIABLE: datenbank.app_url.render_as_string(False), TOKEN_VARIABLE: token},
    )


def test_einstieg_ist_installiert() -> None:
    assert EINSTIEG.is_file()


def test_aufruf_ueber_stdio_und_widerruf(eigene_datenbank: Sitzungsdatenbank) -> None:
    engine = erzeuge_engine(eigene_datenbank.app_url)
    try:
        with Session(engine) as session:
            benutzer, _, _ = mit_schluessel(session)
            token = freischalten(session, benutzer)
            session.commit()
            benutzer_id = benutzer.id

        async def ablauf() -> tuple[types.CallToolResult, types.CallToolResult]:
            async with Client(_parameter(eigene_datenbank, token)) as client:
                erster = await client.call_tool("haushalt", {})
                with Session(engine) as session:
                    handle_als(session, benutzer_id)
                    widerrufe(session, benutzer_id)
                    session.commit()
                zweiter = await client.call_tool("haushalt", {})
                return erster, zweiter

        erster, zweiter = anyio.run(ablauf)
    finally:
        engine.dispose()

    assert not erster.is_error
    antwort = cast("dict[str, Any]", erster.structured_content)
    assert antwort["daten"]["person"] == {"anmeldename": ANMELDENAME}
    assert zweiter.is_error
    [inhalt] = zweiter.content
    assert isinstance(inhalt, types.TextContent)
    assert inhalt.text == ABGELEHNT
