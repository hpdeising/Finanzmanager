# SPDX-License-Identifier: AGPL-3.0-or-later
"""Server-Sent Events der Anbieter lesen (Fachkonzept 11.1, E-66).

Alle drei Schnittstellen senden ihre Antwort als ``text/event-stream``. Gebraucht werden nur
Name und Daten eines Ereignisses; Kommentare, ``id`` und ``retry`` fallen weg. Die Größe
begrenzt die Leitung (``netz.Leitung``).
"""

import codecs
import json
from collections.abc import AsyncGenerator, AsyncIterator
from typing import Any, cast

from app.kern.sprachmodell.fehler import AnbieterError, Fehlerart

Objekt = dict[str, Any]


def als_objekt(wert: object) -> Objekt:
    """``wert`` als JSON-Objekt; alles andere wird leer, damit fremde Daten nichts sprengen."""
    return cast("Objekt", wert) if isinstance(wert, dict) else {}


def als_liste(wert: object) -> list[Any]:
    return cast("list[Any]", wert) if isinstance(wert, list) else []


def als_text(wert: object) -> str:
    return wert if isinstance(wert, str) else ""


def als_zahl(wert: object) -> int:
    """Ganze Zahl ab null, etwa verbrauchte Token; sonst null."""
    return wert if isinstance(wert, int) and not isinstance(wert, bool) and wert >= 0 else 0


async def _zeilen(stuecke: AsyncIterator[bytes]) -> AsyncGenerator[str]:
    """Zeilen ohne Ende; getrennt durch LF, CR LF oder CR. Die letzte darf unvollständig sein."""
    entschluesseler = codecs.getincrementaldecoder("utf-8")(errors="replace")
    rest = ""
    async for stueck in stuecke:
        rest += entschluesseler.decode(stueck)
        halten = rest.endswith("\r")  # das LF kann im nächsten Stück stehen
        text = (rest[:-1] if halten else rest).replace("\r\n", "\n").replace("\r", "\n")
        *fertig, rest = text.split("\n")
        if halten:
            rest += "\r"
        for zeile in fertig:
            yield zeile
    if rest.rstrip("\r"):
        yield rest.rstrip("\r")


async def ereignisse(stuecke: AsyncIterator[bytes]) -> AsyncGenerator[tuple[str, Objekt]]:
    """Ereignisse mit Name und JSON-Daten, bis zum Ende oder ``[DONE]``.

    Raises:
        AnbieterError: wenn die Daten kein JSON sind.
    """
    name = ""
    daten: list[str] = []
    async for zeile in _zeilen(stuecke):
        if zeile:
            feld, _, wert = zeile.partition(":")
            wert = wert.removeprefix(" ")
            if feld == "event":
                name = wert
            elif feld == "data":
                daten.append(wert)
            continue
        if daten:
            text = "\n".join(daten)
            if text.strip() == "[DONE]":
                return
            yield name, _json(text)
        name, daten = "", []
    if daten and "\n".join(daten).strip() != "[DONE]":  # letztes Ereignis ohne Leerzeile
        yield name, _json("\n".join(daten))


def _json(text: str) -> Objekt:
    try:
        return als_objekt(json.loads(text))
    except ValueError:
        raise AnbieterError(Fehlerart.ANTWORT) from None


async def lies_ganz(stuecke: AsyncIterator[bytes]) -> bytes:
    return b"".join([s async for s in stuecke])


async def lies_json(stuecke: AsyncIterator[bytes]) -> Objekt:
    """Eine Antwort ohne Datenstrom, etwa die Liste der Modelle."""
    try:
        return als_objekt(json.loads(await lies_ganz(stuecke)))
    except ValueError:
        raise AnbieterError(Fehlerart.KEIN_DIENST) from None


def lies_argumente(text: str, ohne_text: object = None) -> Objekt | None:
    """Argumente eines Werkzeugaufrufs; ``None``, wenn das Modell kein JSON-Objekt geliefert hat.

    Werkzeuge ohne Argumente melden manche Anbieter ohne Text; dann gilt ``ohne_text``.
    """
    if not text.strip():
        return als_objekt(ohne_text)
    try:
        wert = json.loads(text)
    except (ValueError, RecursionError):
        return None
    return cast("Objekt", wert) if isinstance(wert, dict) else None
