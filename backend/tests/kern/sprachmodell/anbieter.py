# SPDX-License-Identifier: AGPL-3.0-or-later
"""Nachgestellter Anbieter für Tests des Chats (Fachkonzept Kap. 12, M9d).

Ein kleiner HTTP-Server auf ``127.0.0.1`` mit erfundenen Antworten. Kein Test ruft einen echten
Anbieter auf: ``ausgang()`` löst jeden Namen auf diesen Rechner auf und erlaubt nur hier, im
Test, die Adresse des eigenen Rechners.
"""

import asyncio
import json
import ssl
import threading
from collections import deque
from collections.abc import Generator, Iterable, Sequence
from contextlib import aclosing, contextmanager
from dataclasses import dataclass, field
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from typing import Any, override

from app.kern.sprachmodell import (
    ADAPTER,
    Anbieter,
    Ausgang,
    Beitrag,
    Ereignis,
    Grenzen,
    Modell,
    Netzregel,
    PersonText,
    Schluss,
    TextStueck,
    Werkzeugangabe,
    Ziel,
)

SCHLUESSEL = "erfundener-schluessel-7Q"
WERKZEUG = Werkzeugangabe(
    name="akte", beschreibung="Liest die Akte.", schema={"type": "object", "properties": {}}
)


@dataclass
class Antwort:
    """Eine Antwort des Servers. ``haengt``: Nach den Stücken kommen nur noch Lebenszeichen, bis
    der Client geht. ``schweigt``: Danach kommt nichts mehr."""

    stuecke: Sequence[bytes | str]
    status: int = 200
    kopf: dict[str, str] = field(default_factory=lambda: {"Content-Type": "text/event-stream"})
    haengt: bool = False
    schweigt: bool = False


@dataclass(frozen=True)
class Anfrage:
    methode: str
    pfad: str
    kopf: dict[str, str]
    koerper: Any


def als_json(inhalt: object, status: int = 200) -> Antwort:
    return Antwort([json.dumps(inhalt)], status, {"Content-Type": "application/json"})


def als_strom(ereignisse: Iterable[object], *, ende: str = "", haengt: bool = False) -> Antwort:
    """``data:``-Zeilen im Format der Server-Sent Events, je Ereignis ein Stück."""
    stuecke: list[bytes | str] = [f"data: {json.dumps(e)}\n\n" for e in ereignisse]
    if ende:
        stuecke.append(ende)
    return Antwort(stuecke, haengt=haengt)


class Server:
    def __init__(self) -> None:
        self.anfragen: list[Anfrage] = []
        self.antworten: deque[Antwort] = deque()
        self.getrennt = threading.Event()
        """Der Client hat die Verbindung während einer hängenden Antwort beendet."""
        self.losgelassen = threading.Event()
        self.port = 0

    @property
    def adresse(self) -> str:
        return f"http://modell.test:{self.port}/v1"

    def antwortet(self, *antworten: Antwort) -> None:
        self.antworten.extend(antworten)


@contextmanager
def nachgestellter_anbieter(tls: ssl.SSLContext | None = None) -> Generator[Server]:
    server = Server()

    class Bedienung(BaseHTTPRequestHandler):
        protocol_version = "HTTP/1.1"

        def _bediene(self) -> None:
            laenge = int(self.headers.get("Content-Length") or 0)
            roh = self.rfile.read(laenge)
            server.anfragen.append(
                Anfrage(
                    self.command,
                    self.path,
                    {k.lower(): v for k, v in self.headers.items()},
                    json.loads(roh) if roh else None,
                )
            )
            antwort = server.antworten.popleft()
            self.send_response(antwort.status)
            for name, wert in antwort.kopf.items():
                self.send_header(name, wert)
            self.send_header("Connection", "close")
            self.end_headers()
            self.close_connection = True
            for stueck in antwort.stuecke:
                self.wfile.write(stueck.encode() if isinstance(stueck, str) else stueck)
                self.wfile.flush()
            if antwort.schweigt:
                server.losgelassen.wait(10)
            while antwort.haengt and not server.losgelassen.wait(0.02):
                try:
                    self.wfile.write(b": weiter\n\n")
                    self.wfile.flush()
                except OSError:
                    server.getrennt.set()
                    return

        do_GET = _bediene  # noqa: N815 - Namen der Standardbibliothek
        do_POST = _bediene  # noqa: N815

        @override
        def log_message(self, format: str, *args: Any) -> None:
            """Kein Protokoll auf der Konsole."""

    http = ThreadingHTTPServer(("127.0.0.1", 0), Bedienung)
    http.daemon_threads = True
    if tls is not None:
        http.socket = tls.wrap_socket(http.socket, server_side=True, do_handshake_on_connect=False)
    server.port = http.server_address[1]
    faden = threading.Thread(target=http.serve_forever, kwargs={"poll_interval": 0.02})
    faden.start()
    try:
        yield server
    finally:
        server.losgelassen.set()
        http.shutdown()
        http.server_close()
        faden.join()


async def _hierher(_name: str, _port: int) -> Sequence[str]:
    return ["127.0.0.1"]


def ausgang(grenzen: Grenzen | None = None) -> Ausgang:
    """Ausgang, der jeden Namen auf diesen Rechner auflöst; nur in Tests ist er erlaubt."""
    return Ausgang(regel=Netzregel(loopback=True, loese_auf=_hierher), grenzen=grenzen or Grenzen())


def ziel(server: Server, anbieter: Anbieter = "anderer", **angaben: Any) -> Ziel:
    werte: dict[str, Any] = {"schluessel": SCHLUESSEL, "modell": "modell-x", **angaben}
    return Ziel(anbieter=anbieter, adresse=server.adresse, **werte)


def liste(ziel_: Ziel) -> list[Modell]:
    async def lauf() -> list[Modell]:
        async with ausgang().verbinde() as leitung:
            return await ADAPTER[ziel_.anbieter].modelle(leitung, ziel_)

    return asyncio.run(lauf())


def frage(
    ziel_: Ziel,
    beitraege: Sequence[Beitrag] = (PersonText("Frage"),),
    *,
    grenzen: Grenzen | None = None,
    werkzeuge: Sequence[Werkzeugangabe] = (WERKZEUG,),
) -> tuple[str, Schluss]:
    """Ein Schritt des Modells: der ganze Text und der Schluss."""

    async def lauf() -> list[Ereignis]:
        async with ausgang(grenzen).verbinde() as leitung:
            antwort = ADAPTER[ziel_.anbieter].antworte(
                leitung, ziel_, anweisung="Anweisung", beitraege=beitraege, werkzeuge=werkzeuge
            )
            async with aclosing(antwort) as strom:
                return [e async for e in strom]

    ereignisse = asyncio.run(lauf())
    *stuecke, schluss = ereignisse
    assert isinstance(schluss, Schluss)
    assert all(isinstance(s, TextStueck) for s in stuecke)
    return "".join(s.text for s in stuecke if isinstance(s, TextStueck)), schluss
