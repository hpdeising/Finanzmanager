# SPDX-License-Identifier: AGPL-3.0-or-later
"""MCP-Server des Finanzmanagers: Einstieg ``finanzmanager-mcp`` (Fachkonzept 11.1, E-64; M9c).

Technische Festlegungen im Rahmen von E-64 (Review vom 19.12.2026), Sicherheitsprüfung S1–S5:

- Transport nur stdio, im laufenden Backend-Container, etwa
  ``docker compose exec -T -e FINANZMANAGER_MCP_TOKEN backend finanzmanager-mcp``; kein HTTP,
  kein Port, kein eigener Dienst (S1).
- Das Zugangstoken kommt nur aus der Umgebung (``FINANZMANAGER_MCP_TOKEN``), nie aus der
  Befehlszeile. Der Prozess entfernt es nach dem Lesen aus seiner Umgebung und hält nur seinen
  SHA-256. Ohne Token, mit falschem, widerrufenem oder dem einer entfernten Person endet er mit
  derselben Meldung (S2).
- Der Prozess verbindet sich als Laufzeitrolle (E-19). Den DEK hält er nur im Speicher, mit der
  Schlüsselversion. Vor jedem Werkzeugaufruf prüft er, ob der Zugang noch besteht und die
  Version noch gilt; sonst endet die Verbindung wie eine Sitzung mit veralteter Version (S2).
- Jeder Werkzeugaufruf ist eine Transaktion: Lesen und je gelesener Entität ein Eintrag
  ``lesen`` mit Zugang ``sprachmodell`` im Audit-Log, je angelegtem Vorschlag ein Eintrag
  ``anlegen`` (S3).
- Der Zugang handelt für die Person, höchstens mit der Stufe „lesen“ und ohne Rechte eines
  Verwalters (E-54). Kein Werkzeug ändert eine fachliche Tabelle (S4); Änderungen legt es nur
  als Vorschlag an, den die Person in der Oberfläche übernimmt (S5).
- Die Stammdaten lädt der Prozess beim Start wie die Web-API; eine kaputte Datei verhindert den
  Start (Kap. 7).
- Protokolle gehen nach stderr (stdout trägt das Protokoll MCP). Ein Werkzeugaufruf erscheint
  nur mit Name, Dauer und Ergebnis; keine Argumente, keine Inhalte, kein Token.
"""

import json
import logging
import os
import sys
import time
import uuid
from collections.abc import Mapping
from dataclasses import dataclass
from importlib.metadata import PackageNotFoundError, version
from typing import Any, Final

import anyio
import anyio.to_thread
import mcp_types as types
from mcp.server.lowlevel import Server
from mcp.server.stdio import stdio_server
from sqlalchemy import select
from sqlalchemy.orm import Session, sessionmaker

from app.kern.audit import handle_als
from app.kern.db.engine import erzeuge_engine, sitzungsfabrik
from app.kern.mcp import (
    REGISTER,
    Aufruf,
    EingabeAbgelehntError,
    NichtGefundenError,
    Werkzeugregister,
)
from app.kern.mcp.ausfuehrung import (
    ABGRENZUNG,
    FEHLGESCHLAGEN,
    KENNZEICHNUNG,
    NICHT_GEFUNDEN,
    UNBEKANNT,
    UNGUELTIG,
    UnbekanntesWerkzeugError,
    UngueltigeEingabeError,
    antwort_aus,
    fuehre_aus,
)
from app.kern.module import lade_module
from app.kern.sicherheit.modelle import Benutzer, SprachmodellZugang
from app.kern.sicherheit.person import sprachmodell_der_person
from app.kern.sicherheit.schluessel import normalisiere_zugangstoken, zugangstoken_hash
from app.kern.sicherheit.schluesselbund import aktuelle_schluesselversion, schluesselbund
from app.kern.sicherheit.sprachmodell import oeffne_zugang
from app.kern.stammdaten import (
    lade_auskunfteien,
    lade_basiszinsreihe,
    lade_feiertagskalender,
    lade_vollstreckungsgerichte,
)
from app.kern.web.abhaengigkeiten import Stammdaten

__all__ = [
    "ABGELEHNT",
    "ABGRENZUNG",
    "FEHLGESCHLAGEN",
    "KENNZEICHNUNG",
    "NICHT_GEFUNDEN",
    "UNBEKANNT",
    "UNGUELTIG",
    "Verbindung",
    "antwort_aus",
    "baue_server",
    "main",
]

TOKEN_VARIABLE: Final = "FINANZMANAGER_MCP_TOKEN"  # noqa: S105 - Name, kein Token
PROTOKOLL: Final = logging.getLogger("finanzmanager.mcp")

ABGELEHNT: Final = (
    "Kein gültiger Zugang. Bitte den Zugang eines Sprachmodells auf der Seite „Zugang“"
    " freischalten und das neue Token in der MCP-App eintragen."
)


class ZugangAbgelehntError(Exception):
    """Der Zugang besteht nicht (mehr) oder gilt nach einem Schlüsselwechsel nicht mehr."""


def _ergebnis(antwort: Mapping[str, Any]) -> types.CallToolResult:
    return types.CallToolResult(
        content=[types.TextContent(text=json.dumps(antwort, ensure_ascii=False))],
        structured_content=dict(antwort),
    )


def _fehler(meldung: str) -> types.CallToolResult:
    return types.CallToolResult(content=[types.TextContent(text=meldung)], is_error=True)


def lade_stammdaten() -> Stammdaten:
    """Stammdaten wie beim Start der Web-API (Kap. 7); eine kaputte Datei ist ein Fehler."""
    return Stammdaten(
        basiszinsreihe=lade_basiszinsreihe(),
        feiertage=lade_feiertagskalender(),
        vollstreckungsgerichte=lade_vollstreckungsgerichte(),
        auskunfteien=lade_auskunfteien(),
    )


def _hash(zugangstoken: str) -> str | None:
    kanonisch = normalisiere_zugangstoken(zugangstoken)
    return None if kanonisch is None else zugangstoken_hash(kanonisch)


@dataclass
class Verbindung:
    """Eine geöffnete Verbindung: für wen, mit welchem DEK und welcher Schlüsselversion.

    Das Token selbst hält sie nicht, nur seinen SHA-256 für die Prüfung vor jedem Aufruf.
    Einmal beendet, bleibt sie beendet, auch wenn der Zugang danach neu freigeschaltet wird;
    ein neues Freischalten erzeugt ohnehin ein neues Token.
    """

    fabrik: sessionmaker[Session]
    register: Werkzeugregister
    benutzer_id: uuid.UUID
    haushalt_id: uuid.UUID
    dek: bytes
    schluesselversion: int
    token_hash: str
    stammdaten: Stammdaten
    beendet: bool = False

    @classmethod
    def oeffne(
        cls,
        fabrik: sessionmaker[Session],
        zugangstoken: str,
        *,
        register: Werkzeugregister = REGISTER,
        stammdaten: Stammdaten | None = None,
    ) -> "Verbindung | None":
        """Verbindung zum Token öffnen; ``None`` bei jedem Fehlschlag, ohne Grund.

        Ohne ``stammdaten`` lädt sie die Stammdaten selbst.
        """
        token_hash = _hash(zugangstoken)
        if token_hash is None:
            return None
        with fabrik() as session:
            zugang = oeffne_zugang(session, zugangstoken)
            if zugang is None or zugang.schluesselversion != aktuelle_schluesselversion(
                session, zugang.haushalt_id
            ):
                return None
        return cls(
            fabrik=fabrik,
            register=register,
            benutzer_id=zugang.benutzer_id,
            haushalt_id=zugang.haushalt_id,
            dek=zugang.dek,
            schluesselversion=zugang.schluesselversion,
            token_hash=token_hash,
            stammdaten=stammdaten or lade_stammdaten(),
        )

    def _gilt_noch(self, session: Session) -> bool:
        """Zugang mit diesem Token besteht, Person aktiv, Schlüsselversion aktuell."""
        besteht = session.scalar(
            select(SprachmodellZugang.benutzer_id)
            .join(Benutzer, Benutzer.id == SprachmodellZugang.benutzer_id)
            .where(
                SprachmodellZugang.benutzer_id == self.benutzer_id,
                SprachmodellZugang.token_hash == self.token_hash,
                Benutzer.deaktiviert_am.is_(None),
            )
        )
        return besteht is not None and self.schluesselversion == aktuelle_schluesselversion(
            session, self.haushalt_id
        )

    def rufe_auf(self, name: str, argumente: Mapping[str, Any] | None) -> types.CallToolResult:
        """Ein Werkzeug in einer Transaktion aufrufen; protokolliert Name, Dauer und Ergebnis."""
        beginn = time.monotonic()
        ergebnis = "fehler"
        try:
            antwort = self._fuehre_aus(name, argumente or {})
            ergebnis = "ok"
            return _ergebnis(antwort)
        except ZugangAbgelehntError:
            ergebnis = "abgelehnt"
            return _fehler(ABGELEHNT)
        except UnbekanntesWerkzeugError:
            ergebnis = "unbekannt"
            return _fehler(UNBEKANNT)
        except UngueltigeEingabeError:
            ergebnis = "ungueltig"
            return _fehler(UNGUELTIG)
        except NichtGefundenError:
            ergebnis = "nicht_gefunden"
            return _fehler(NICHT_GEFUNDEN)
        except EingabeAbgelehntError as fehler:
            ergebnis = "eingabe_abgelehnt"
            return _fehler(str(fehler))
        except Exception:  # kein Inhalt nach außen oder ins Protokoll
            return _fehler(FEHLGESCHLAGEN)
        finally:
            dauer = round((time.monotonic() - beginn) * 1000)
            bekannt = self.register.werkzeug(name) is not None
            PROTOKOLL.info(
                "werkzeug=%s dauer_ms=%d ergebnis=%s",
                name if bekannt else "(unbekannt)",
                dauer,
                ergebnis,
            )

    def _fuehre_aus(self, name: str, argumente: Mapping[str, Any]) -> dict[str, Any]:
        with self.fabrik() as session, session.begin():
            if self.beendet or not self._gilt_noch(session):
                self.beendet = True
                raise ZugangAbgelehntError
            handle_als(session, self.benutzer_id)
            aufruf = Aufruf(
                person=sprachmodell_der_person(session, self.benutzer_id),
                schluesselbund=schluesselbund(session, self.haushalt_id, self.dek),
                stammdaten=self.stammdaten,
            )
            return fuehre_aus(session, self.register, aufruf, name, argumente).antwort


def _werkzeugliste(register: Werkzeugregister) -> list[types.Tool]:
    return [
        types.Tool(
            name=w.name,
            description=w.beschreibung,
            input_schema=w.eingabe.model_json_schema(),
            annotations=types.ToolAnnotations(
                read_only_hint=not w.legt_vorschlag_an,
                destructive_hint=False,
                idempotent_hint=not w.legt_vorschlag_an,
                open_world_hint=False,
            ),
        )
        for w in register.werkzeuge()
    ]


def _version() -> str:
    try:
        return version("finanzmanager")
    except PackageNotFoundError:
        return "unbekannt"


def baue_server(verbindung: Verbindung) -> Server[Any]:
    """MCP-Server für eine geöffnete Verbindung: Werkzeuge auflisten und aufrufen."""

    async def liste(
        _ctx: object, _params: types.PaginatedRequestParams | None
    ) -> types.ListToolsResult:
        return types.ListToolsResult(tools=_werkzeugliste(verbindung.register))

    async def rufe(_ctx: object, params: types.CallToolRequestParams) -> types.CallToolResult:
        return await anyio.to_thread.run_sync(verbindung.rufe_auf, params.name, params.arguments)

    return Server(
        "finanzmanager",
        version=_version(),
        instructions=ABGRENZUNG,
        on_list_tools=liste,
        on_call_tool=rufe,
    )


def richte_protokolle_ein() -> None:
    """Protokolle nach stderr; das SDK nur mit Warnungen, damit es keine Nachrichten zitiert."""
    logging.basicConfig(
        stream=sys.stderr,
        level=logging.INFO,
        format="%(asctime)s %(levelname)s %(name)s %(message)s",
    )
    for name in ("mcp", "mcp_types", "sqlalchemy"):
        logging.getLogger(name).setLevel(logging.WARNING)


async def _bediene(server: Server[Any]) -> None:
    async with stdio_server() as (lesen, schreiben):
        await server.run(lesen, schreiben, server.create_initialization_options())


def main() -> int:
    """Einstieg ``finanzmanager-mcp``: Token aus der Umgebung, Verbindung öffnen, stdio bedienen."""
    richte_protokolle_ein()
    zugangstoken = os.environ.pop(TOKEN_VARIABLE, "")
    lade_module()
    stammdaten = lade_stammdaten()
    fabrik = sitzungsfabrik(erzeuge_engine())
    verbindung = (
        Verbindung.oeffne(fabrik, zugangstoken, stammdaten=stammdaten) if zugangstoken else None
    )
    del zugangstoken
    if verbindung is None:
        PROTOKOLL.info("verbindung=abgelehnt")
        print(ABGELEHNT, file=sys.stderr)  # noqa: T201 - Meldung an die MCP-App
        return 1
    PROTOKOLL.info("verbindung=geoeffnet")
    anyio.run(_bediene, baue_server(verbindung))
    PROTOKOLL.info("verbindung=beendet")
    return 0


if __name__ == "__main__":
    sys.exit(main())
