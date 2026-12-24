# SPDX-License-Identifier: AGPL-3.0-or-later
"""Adapter für die Messages API von Anthropic (Fachkonzept 11.1, E-66).

Nach der Dokumentation des Anbieters (platform.claude.com/docs, abgerufen am 24.12.2026):
``GET /v1/models`` meldet je Modell die Stufen des Denkaufwands (``capabilities.effort``) und die
Höchstlänge einer Antwort (``max_tokens``); ``POST /v1/messages`` verlangt ``max_tokens``. Der
Denkaufwand steht in ``output_config.effort``. In einer Werkzeugschleife gehen die Blöcke des
Modells samt Denkblöcken und Signaturen unverändert zurück.
"""

from collections.abc import AsyncGenerator, Sequence
from contextlib import aclosing
from typing import Any, Final
from urllib.parse import quote

from app.kern.sprachmodell.deutung import deute, deute_im_strom
from app.kern.sprachmodell.fehler import AnbieterError, Fehlerart
from app.kern.sprachmodell.gespraech import (
    Beitrag,
    Ereignis,
    Ergebnisse,
    Grund,
    Modell,
    ModellText,
    PersonText,
    Schluss,
    Schritt,
    TextStueck,
    Werkzeugangabe,
    Werkzeugaufruf,
    Ziel,
)
from app.kern.sprachmodell.netz import Leitung
from app.kern.sprachmodell.strom import (
    Objekt,
    als_liste,
    als_objekt,
    als_text,
    als_zahl,
    ereignisse,
    lies_argumente,
    lies_ganz,
    lies_json,
)

VERSION: Final = "2026-10-21"
# Produkteinstellung: Ohne Angabe des Anbieters und als Obergrenze; Denken zählt mit.
ANTWORT_OHNE_ANGABE: Final = 16_000
ANTWORT_HOECHSTENS: Final = 64_000
SEITEN_HOECHSTENS: Final = 10

_GRUENDE: Final = {
    "end_turn": Grund.FERTIG,
    "stop_sequence": Grund.FERTIG,
    "tool_use": Grund.WERKZEUGE,
    "max_tokens": Grund.LAENGE,
    "model_context_window_exceeded": Grund.LAENGE,
    "refusal": Grund.VERWEIGERT,
}


def _kopf(ziel: Ziel) -> dict[str, str]:
    return {"x-api-key": ziel.schluessel or "", "anthropic-version": VERSION}


def _modell(eintrag: Objekt) -> Modell:
    faehigkeiten = als_objekt(eintrag.get("capabilities"))
    stufen: tuple[str, ...] | None = None
    if isinstance(faehigkeiten.get("effort"), dict):
        denkaufwand = als_objekt(faehigkeiten["effort"])
        stufen = ()
        if denkaufwand.get("supported") is True:
            stufen = tuple(
                name
                for name, wert in denkaufwand.items()
                if als_objekt(wert).get("supported") is True
            )
    kennung = als_text(eintrag.get("id"))
    return Modell(
        kennung=kennung,
        name=als_text(eintrag.get("display_name")) or kennung,
        stufen=stufen,
        antwort_hoechstens=als_zahl(eintrag.get("max_tokens")) or None,
    )


def _nachricht(beitrag: Beitrag) -> Objekt:
    match beitrag:
        case PersonText(text=text, anlage=anlage):
            if anlage is None:
                return {"role": "user", "content": text}
            quelle = {"type": "base64", "media_type": anlage.medientyp, "data": anlage.base64}
            art = "document" if anlage.medientyp == "application/pdf" else "image"
            inhalt = [{"type": art, "source": quelle}, {"type": "text", "text": text}]
            return {"role": "user", "content": inhalt}
        case ModellText(text=text):
            return {"role": "assistant", "content": text}
        case Schritt(teile=teile):
            return {"role": "assistant", "content": list(teile)}
        case Ergebnisse(ergebnisse=ergebnisse):
            return {
                "role": "user",
                "content": [
                    {
                        "type": "tool_result",
                        "tool_use_id": e.kennung,
                        "content": e.text,
                        "is_error": e.fehler,
                    }
                    for e in ergebnisse
                ],
            }


class _Sammler:
    """Setzt die Blöcke einer Antwort aus ihren Stücken zusammen."""

    def __init__(self) -> None:
        self.bloecke: dict[int, Objekt] = {}
        self.eingaben: dict[int, str] = {}
        self.grund: Grund | None = None
        self.eingabe_token: int | None = None
        self.ausgabe_token: int | None = None

    def beginne(self, daten: Objekt) -> str:
        block = dict(als_objekt(daten.get("content_block")))
        self.bloecke[als_zahl(daten.get("index"))] = block
        return als_text(block.get("text")) if block.get("type") == "text" else ""

    def ergaenze(self, daten: Objekt) -> str:
        """Ein Stück eines Blocks; liefert den Text, den die Person sieht."""
        index = als_zahl(daten.get("index"))
        block = self.bloecke.setdefault(index, {})
        stueck = als_objekt(daten.get("delta"))
        match stueck.get("type"):
            case "text_delta":
                text = als_text(stueck.get("text"))
                block["text"] = als_text(block.get("text")) + text
                return text
            case "input_json_delta":
                self.eingaben[index] = self.eingaben.get(index, "") + als_text(
                    stueck.get("partial_json")
                )
            case "thinking_delta":
                block["thinking"] = als_text(block.get("thinking")) + als_text(
                    stueck.get("thinking")
                )
            case "signature_delta":
                block["signature"] = als_text(block.get("signature")) + als_text(
                    stueck.get("signature")
                )
            case _:
                pass  # Neue Arten sind laut Dokumentation zu übergehen.
        return ""

    def zaehle(self, verbrauch: Objekt) -> None:
        eingabe = sum(
            als_zahl(verbrauch.get(name))
            for name in (
                "input_tokens",
                "cache_creation_input_tokens",
                "cache_read_input_tokens",
            )
        )
        if eingabe:
            self.eingabe_token = eingabe
        if "output_tokens" in verbrauch:
            self.ausgabe_token = als_zahl(verbrauch["output_tokens"])

    def schluss(self) -> Schluss:
        if self.grund is None:
            raise AnbieterError(Fehlerart.ANTWORT)
        teile: list[Objekt] = []
        aufrufe: list[Werkzeugaufruf] = []
        for index, block in sorted(self.bloecke.items()):
            if block.get("type") == "text" and not block.get("text"):
                continue  # Leere Textblöcke nimmt die Schnittstelle nicht zurück.
            if block.get("type") == "tool_use":
                argumente = lies_argumente(self.eingaben.get(index, ""), block.get("input"))
                block["input"] = argumente or {}
                aufrufe.append(
                    Werkzeugaufruf(
                        kennung=als_text(block.get("id")),
                        name=als_text(block.get("name")),
                        argumente=argumente,
                    )
                )
            teile.append(block)
        return Schluss(
            grund=self.grund,
            schritt=Schritt(tuple(teile)),
            aufrufe=tuple(aufrufe) if self.grund is Grund.WERKZEUGE else (),
            eingabe_token=self.eingabe_token,
            ausgabe_token=self.ausgabe_token,
        )


class Anthropic:
    async def modelle(self, leitung: Leitung, ziel: Ziel) -> list[Modell]:
        gefunden: list[Modell] = []
        weiter = ""
        for _ in range(SEITEN_HOECHSTENS):
            url = f"{ziel.adresse}/models?limit=1000{weiter}"
            async with leitung.sende("GET", url, kopf=_kopf(ziel)) as (status, stuecke):
                if status != 200:
                    raise deute(status, await lies_ganz(stuecke))
                seite = await lies_json(stuecke)
            gefunden += [_modell(als_objekt(e)) for e in als_liste(seite.get("data"))]
            letztes = als_text(seite.get("last_id"))
            if seite.get("has_more") is not True or not letztes:
                break
            weiter = f"&after_id={quote(letztes, safe='')}"
        return [m for m in gefunden if m.kennung]

    async def antworte(
        self,
        leitung: Leitung,
        ziel: Ziel,
        *,
        anweisung: str,
        beitraege: Sequence[Beitrag],
        werkzeuge: Sequence[Werkzeugangabe] = (),
    ) -> AsyncGenerator[Ereignis]:
        koerper: dict[str, Any] = {
            "model": ziel.modell,
            "max_tokens": min(ziel.antwort_hoechstens or ANTWORT_OHNE_ANGABE, ANTWORT_HOECHSTENS),
            "system": anweisung,
            "messages": [_nachricht(b) for b in beitraege],
            "stream": True,
        }
        if ziel.denkaufwand:
            koerper["output_config"] = {"effort": ziel.denkaufwand}
        if werkzeuge:
            koerper["tools"] = [
                {"name": w.name, "description": w.beschreibung, "input_schema": dict(w.schema)}
                for w in werkzeuge
            ]
        sammler = _Sammler()
        url = f"{ziel.adresse}/messages"
        async with leitung.sende("POST", url, kopf=_kopf(ziel), koerper=koerper) as (
            status,
            stuecke,
        ):
            if status != 200:
                raise deute(status, await lies_ganz(stuecke))
            async with aclosing(ereignisse(stuecke)) as strom:
                async for name, daten in strom:
                    text = ""
                    match als_text(daten.get("type")) or name:
                        case "message_start":
                            nachricht = als_objekt(daten.get("message"))
                            sammler.zaehle(als_objekt(nachricht.get("usage")))
                        case "content_block_start":
                            text = sammler.beginne(daten)
                        case "content_block_delta":
                            text = sammler.ergaenze(daten)
                        case "message_delta":
                            sammler.zaehle(als_objekt(daten.get("usage")))
                            grund = als_text(als_objekt(daten.get("delta")).get("stop_reason"))
                            sammler.grund = _GRUENDE.get(grund, sammler.grund)
                        case "error":
                            raise deute_im_strom(daten.get("error"))
                        case "message_stop":
                            break
                        case _:
                            pass  # „ping“ und künftige Ereignisse
                    if text:
                        yield TextStueck(text)
        yield sammler.schluss()
