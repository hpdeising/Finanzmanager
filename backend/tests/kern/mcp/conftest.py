# SPDX-License-Identifier: AGPL-3.0-or-later
"""Gemeinsames für die Tests des MCP-Servers (M9c): Verbindung und Aufrufe im Prozess.

Die Sitzungen der Laufzeitrolle hängen an einer Verbindung, deren äußere Transaktion am Ende
zurückgerollt wird; jeder Werkzeugaufruf ist darin eine eigene Teiltransaktion. Alle Namen sind
erfunden.
"""

import uuid
from collections.abc import Iterator
from dataclasses import dataclass
from typing import Any

import anyio
import mcp_types as types
import pytest
from mcp import Client
from sqlalchemy import Engine
from sqlalchemy.orm import Session, sessionmaker

from app.kern.mcp.server import Verbindung, baue_server
from tests.kern.sicherheit.test_sprachmodell import freischalten
from tests.kern.sicherheit.test_zugang import mit_schluessel


@dataclass(frozen=True)
class Freigeschaltet:
    benutzer_id: uuid.UUID
    haushalt_id: uuid.UUID
    token: str
    dek: bytes


@pytest.fixture
def fabrik(app_engine: Engine) -> Iterator[sessionmaker[Session]]:
    """Sitzungen der Laufzeitrolle an einer Verbindung; am Testende wird alles zurückgerollt."""
    with app_engine.connect() as verbindung:
        transaktion = verbindung.begin()
        try:
            yield sessionmaker(
                bind=verbindung, join_transaction_mode="create_savepoint", expire_on_commit=False
            )
        finally:
            transaktion.rollback()


@pytest.fixture
def zugang(fabrik: sessionmaker[Session]) -> Freigeschaltet:
    with fabrik() as session:
        benutzer, dek, _ = mit_schluessel(session)
        token = freischalten(session, benutzer)
        session.commit()
        return Freigeschaltet(benutzer.id, benutzer.haushalt_id, token, dek)


def oeffne(fabrik: sessionmaker[Session], token: str, **kwargs: Any) -> Verbindung:
    verbindung = Verbindung.oeffne(fabrik, token, **kwargs)
    assert verbindung is not None
    return verbindung


def rufe(
    verbindung: Verbindung, name: str = "haushalt", argumente: dict[str, Any] | None = None
) -> types.CallToolResult:
    async def ablauf() -> types.CallToolResult:
        async with Client(baue_server(verbindung)) as client:
            return await client.call_tool(name, argumente or {})

    return anyio.run(ablauf)


def text_von(ergebnis: types.CallToolResult) -> str:
    [inhalt] = ergebnis.content
    assert isinstance(inhalt, types.TextContent)
    return inhalt.text
