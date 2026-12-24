# SPDX-License-Identifier: AGPL-3.0-or-later
"""Adapter für die Responses API von OpenAI (Fachkonzept 11.1, E-66).

Eigener Adapter, weil neuere Modelle dort Werkzeuge mit Denkaufwand nur über diese Schnittstelle
unterstützen (developers.openai.com/api/docs, „Migrate to the Responses API“ und „Reasoning
models“, abgerufen am 24.12.2026). ``store`` ist immer ``false``: Der Anbieter legt die Antwort
nicht zum späteren Abruf ab. Dafür schickt der Chat in einer Werkzeugschleife alle Teile der
Antwort unverändert zurück, auch die verschlüsselten Begründungen (``encrypted_content``).
"""

from collections.abc import AsyncGenerator, Sequence
from contextlib import aclosing
from typing import Any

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


def _kopf(ziel: Ziel) -> dict[str, str]:
    return {"Authorization": f"Bearer {ziel.schluessel or ''}"}


def _eingabe(beitrag: Beitrag) -> list[Objekt]:
    match beitrag:
        case PersonText(text=text, anlage=anlage):
            if anlage is None:
                return [{"role": "user", "content": text}]
            datei: Objekt = {"type": "input_image", "image_url": anlage.data_url}
            if anlage.medientyp == "application/pdf":
                datei = {
                    "type": "input_file",
                    "filename": "dokument.pdf",
                    "file_data": anlage.data_url,
                }
            return [{"role": "user", "content": [datei, {"type": "input_text", "text": text}]}]
        case ModellText(text=text):
            return [{"role": "assistant", "content": text}]
        case Schritt(teile=teile):
            return list(teile)
        case Ergebnisse(ergebnisse=ergebnisse):
            return [
                {"type": "function_call_output", "call_id": e.kennung, "output": e.text}
                for e in ergebnisse
            ]


def _schluss(antwort: Objekt, teile: dict[int, Objekt], *, verweigert: bool) -> Schluss:
    """Ergebnis aus ``response.completed`` oder ``response.incomplete``."""
    stuecke = [teil for _, teil in sorted(teile.items())]
    if not stuecke:
        stuecke = [als_objekt(t) for t in als_liste(antwort.get("output"))]
    aufrufe = tuple(
        Werkzeugaufruf(
            kennung=als_text(t.get("call_id")),
            name=als_text(t.get("name")),
            argumente=lies_argumente(als_text(t.get("arguments"))),
        )
        for t in stuecke
        if t.get("type") == "function_call"
    )
    if antwort.get("status") == "incomplete":
        warum = als_objekt(antwort.get("incomplete_details")).get("reason")
        grund = Grund.VERWEIGERT if warum == "content_filter" else Grund.LAENGE
        aufrufe = ()
    elif aufrufe:
        grund = Grund.WERKZEUGE
    else:
        grund = Grund.VERWEIGERT if verweigert else Grund.FERTIG
    verbrauch = als_objekt(antwort.get("usage"))
    return Schluss(
        grund=grund,
        schritt=Schritt(tuple(stuecke)),
        aufrufe=aufrufe,
        eingabe_token=als_zahl(verbrauch["input_tokens"]) if "input_tokens" in verbrauch else None,
        ausgabe_token=(
            als_zahl(verbrauch["output_tokens"]) if "output_tokens" in verbrauch else None
        ),
    )


class OpenAI:
    async def modelle(self, leitung: Leitung, ziel: Ziel) -> list[Modell]:
        """Alle Modelle des Kontos. Die Liste nennt weder Stufen noch, ob ein Modell für ein
        Gespräch taugt; aussortiert wird deshalb nichts."""
        url = f"{ziel.adresse}/models"
        async with leitung.sende("GET", url, kopf=_kopf(ziel)) as (status, stuecke):
            if status != 200:
                raise deute(status, await lies_ganz(stuecke))
            seite = await lies_json(stuecke)
        kennungen = {als_text(als_objekt(e).get("id")) for e in als_liste(seite.get("data"))}
        return [Modell(kennung=k, name=k) for k in sorted(kennungen - {""})]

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
            "instructions": anweisung,
            "input": [teil for b in beitraege for teil in _eingabe(b)],
            "stream": True,
            "store": False,
        }
        if ziel.denkaufwand:
            koerper["reasoning"] = {"effort": ziel.denkaufwand}
        if werkzeuge:
            koerper["tools"] = [
                {
                    "type": "function",
                    "name": w.name,
                    "description": w.beschreibung,
                    "parameters": dict(w.schema),
                    "strict": False,
                }
                for w in werkzeuge
            ]
        teile: dict[int, Objekt] = {}
        verweigert = False
        url = f"{ziel.adresse}/responses"
        async with leitung.sende("POST", url, kopf=_kopf(ziel), koerper=koerper) as (
            status,
            stuecke,
        ):
            if status != 200:
                raise deute(status, await lies_ganz(stuecke))
            async with aclosing(ereignisse(stuecke)) as strom:
                async for name, daten in strom:
                    match als_text(daten.get("type")) or name:
                        case "response.output_text.delta" | "response.refusal.delta" as art:
                            verweigert = verweigert or art == "response.refusal.delta"
                            if text := als_text(daten.get("delta")):
                                yield TextStueck(text)
                        case "response.output_item.done":
                            index = als_zahl(daten.get("output_index"))
                            teile[index] = als_objekt(daten.get("item"))
                        case "response.completed" | "response.incomplete":
                            antwort = als_objekt(daten.get("response"))
                            yield _schluss(antwort, teile, verweigert=verweigert)
                            return
                        case "response.failed":
                            antwort = als_objekt(daten.get("response"))
                            raise deute_im_strom(antwort.get("error"))
                        case "error":
                            raise deute_im_strom(daten)
                        case _:
                            pass  # Fortschritt ohne Inhalt für den Chat
        raise AnbieterError(Fehlerart.ANTWORT)
