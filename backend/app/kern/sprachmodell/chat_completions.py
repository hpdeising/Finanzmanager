# SPDX-License-Identifier: AGPL-3.0-or-later
"""Adapter für Chat Completions im Format von OpenAI (Fachkonzept 11.1, E-66).

Für Google, Mistral und „Anderer Anbieter oder eigener Rechner“, etwa Ollama. Unterschiede nach
der Dokumentation der Anbieter (abgerufen am 24.12.2026):

- Google (aistudio.google.com/docs, „OpenAI compatibility“, „Thought signatures“): Ein
  Werkzeugaufruf trägt eine Signatur in einem Zusatzfeld; fehlt sie im nächsten Schritt, lehnt
  der Anbieter ab. Die Modellliste setzt ``models/`` vor den Namen.
- Mistral (docs.mistral.ai): Der Text kann eine Liste aus Denk- und Textteilen sein. Unbekannte
  Felder lehnt der Anbieter ab, deshalb hier kein ``stream_options``; den Verbrauch meldet er
  ohne.
- Mistral nimmt ein PDF als ``document_url``; Google dokumentiert in diesem Format nur Bilder.
- Ollama (docs.ollama.com): ``stream_options`` und ``reasoning_effort`` wie bei OpenAI.

Alle Felder einer Antwort, die dieser Adapter nicht kennt, gehen in der Werkzeugschleife
unverändert zurück; so bleiben Signaturen und Denktexte erhalten, wie jeder Anbieter sie nennt.
"""

import json
from collections.abc import AsyncGenerator, Sequence
from contextlib import aclosing
from typing import Any, Final

from app.kern.sprachmodell.deutung import deute, deute_im_strom
from app.kern.sprachmodell.fehler import AnbieterError, Fehlerart
from app.kern.sprachmodell.gespraech import (
    PDF_ANBIETER,
    Anlage,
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

_BEKANNT: Final = frozenset(
    {"role", "content", "tool_calls", "refusal", "function_call", "audio", "annotations"}
)
_LAENGE: Final = frozenset({"length", "model_length"})


def _kopf(ziel: Ziel) -> dict[str, str]:
    return {"Authorization": f"Bearer {ziel.schluessel}"} if ziel.schluessel else {}


def _anlage(anlage: Anlage, ziel: Ziel) -> Objekt:
    """Bild als ``image_url``; ein PDF nimmt in diesem Format nur Mistral (``document_url``).

    Raises:
        AnbieterError: bei einem PDF an einen anderen Anbieter; gesendet wird dann nichts.
    """
    if anlage.medientyp != "application/pdf":
        return {"type": "image_url", "image_url": {"url": anlage.data_url}}
    if ziel.anbieter not in PDF_ANBIETER:
        raise AnbieterError(Fehlerart.PDF)
    return {"type": "document_url", "document_url": anlage.data_url}


def _nachrichten(beitrag: Beitrag, ziel: Ziel) -> list[Objekt]:
    match beitrag:
        case PersonText(text=text, anlage=anlage):
            if anlage is None:
                return [{"role": "user", "content": text}]
            return [
                {
                    "role": "user",
                    "content": [_anlage(anlage, ziel), {"type": "text", "text": text}],
                }
            ]
        case ModellText(text=text):
            return [{"role": "assistant", "content": text}]
        case Schritt(teile=teile):
            return list(teile)
        case Ergebnisse(ergebnisse=ergebnisse):
            return [
                {
                    "role": "tool",
                    "tool_call_id": e.kennung,
                    "content": e.text,
                    **({"name": e.name} if ziel.anbieter == "mistral" else {}),
                }
                for e in ergebnisse
            ]


def _verbinde(alt: object, neu: object) -> object:
    """Fortsetzung eines unbekannten Felds: Text wird angehängt, Objekte Feld für Feld."""
    if isinstance(alt, str) and isinstance(neu, str):
        return alt + neu
    links, rechts = als_objekt(alt), als_objekt(neu)
    if links and rechts:
        return {**links, **{k: _verbinde(links.get(k), w) for k, w in rechts.items()}}
    if als_liste(alt) and als_liste(neu):
        return [*als_liste(alt), *als_liste(neu)]
    return alt if neu is None else neu


class _Sammler:
    """Setzt die Nachricht des Modells aus ihren Stücken zusammen."""

    def __init__(self) -> None:
        self.text = ""
        self.teile: list[Objekt] = []  # nur, wenn der Text als Liste kommt (Mistral)
        self.zusatz: Objekt = {}
        self.aufrufe: list[Objekt] = []
        self._stelle: dict[int, int] = {}  # Index des Anbieters → Stelle in ``aufrufe``
        self.verweigert = False
        self.ende: str | None = None
        self.verbrauch: Objekt = {}

    def ergaenze(self, stueck: Objekt) -> str:
        """Ein Stück der Nachricht; liefert den Text, den die Person sieht."""
        text = als_text(stueck.get("refusal"))
        self.verweigert = self.verweigert or bool(text)
        inhalt = stueck.get("content")
        if isinstance(inhalt, str):
            text += inhalt
            if self.teile and inhalt:
                self._haenge_an({"type": "text", "text": inhalt})
        else:
            for teil in map(als_objekt, als_liste(inhalt)):
                self._haenge_an(teil)
                if teil.get("type") == "text":
                    text += als_text(teil.get("text"))
        self.text += text
        for name, wert in stueck.items():
            if name not in _BEKANNT and wert is not None:
                self.zusatz[name] = _verbinde(self.zusatz.get(name), wert)
        for aufruf in als_liste(stueck.get("tool_calls")):
            self._nimm_aufruf(als_objekt(aufruf))
        return text

    def _haenge_an(self, teil: Objekt) -> None:
        if not self.teile and self.text:
            self.teile.append({"type": "text", "text": self.text})
        letzter = self.teile[-1] if self.teile else {}
        if teil.get("type") == "text" and letzter.get("type") == "text":
            letzter["text"] = als_text(letzter.get("text")) + als_text(teil.get("text"))
        elif teil.get("type") == "thinking" and letzter.get("type") == "thinking":
            letzter["thinking"] = _denkteile(
                [*als_liste(letzter.get("thinking")), *als_liste(teil.get("thinking"))]
            )
            letzter.update({k: w for k, w in teil.items() if k not in {"type", "thinking"}})
        elif teil:
            self.teile.append(dict(teil))

    def _nimm_aufruf(self, stueck: Objekt) -> None:
        index = als_zahl(stueck.get("index"))
        kennung = als_text(stueck.get("id"))
        stelle = self._stelle.get(index)
        neu = stelle is None or (
            # Manche Anbieter geben mehreren vollständigen Aufrufen denselben Index.
            kennung != "" and als_text(self.aufrufe[stelle].get("id")) not in {"", kennung}
        )
        if neu:
            stelle = len(self.aufrufe)
            self.aufrufe.append({"type": "function", "function": {"name": "", "arguments": ""}})
            self._stelle[index] = stelle
        assert stelle is not None  # noqa: S101 - oben gesetzt
        ziel = self.aufrufe[stelle]
        for name, wert in stueck.items():
            if name in {"index", "type"} or wert is None:
                continue
            if name == "id":
                ziel["id"] = kennung or ziel.get("id", "")
            elif name == "function":
                self._ergaenze_funktion(als_objekt(ziel["function"]), als_objekt(wert))
            else:  # etwa die Signatur von Google
                ziel[name] = _verbinde(ziel.get(name), wert)

    @staticmethod
    def _ergaenze_funktion(ziel: Objekt, stueck: Objekt) -> None:
        for name, wert in stueck.items():
            if name == "arguments":
                text = wert if isinstance(wert, str) else json.dumps(wert, ensure_ascii=False)
                ziel["arguments"] = als_text(ziel.get("arguments")) + (text if wert else "")
            elif wert is not None:
                ziel[name] = _verbinde(ziel.get(name), wert)

    def schluss(self) -> Schluss:
        if self.ende is None:
            raise AnbieterError(Fehlerart.ANTWORT)
        aufrufe: list[Werkzeugaufruf] = []
        for nummer, aufruf in enumerate(self.aufrufe, start=1):
            aufruf["id"] = als_text(aufruf.get("id")) or f"aufruf{nummer}"
            funktion = als_objekt(aufruf["function"])
            aufrufe.append(
                Werkzeugaufruf(
                    kennung=aufruf["id"],
                    name=als_text(funktion.get("name")),
                    argumente=lies_argumente(als_text(funktion.get("arguments"))),
                )
            )
            # Ein leerer oder kaputter Text ist kein JSON; zurück geht dann ein leeres Objekt.
            if not als_text(funktion.get("arguments")).strip() or aufrufe[-1].argumente is None:
                funktion["arguments"] = "{}"
        if self.ende in _LAENGE:
            grund = Grund.LAENGE
        elif self.ende == "content_filter" or self.verweigert:
            grund = Grund.VERWEIGERT
        else:  # Manche Anbieter melden auch bei Werkzeugaufrufen „stop“.
            grund = Grund.WERKZEUGE if aufrufe else Grund.FERTIG
        nachricht: Objekt = {**self.zusatz, "role": "assistant", "content": self.teile or self.text}
        if self.aufrufe:
            nachricht["tool_calls"] = self.aufrufe
        return Schluss(
            grund=grund,
            schritt=Schritt((nachricht,)),
            aufrufe=tuple(aufrufe) if grund is Grund.WERKZEUGE else (),
            eingabe_token=_token(self.verbrauch, "prompt_tokens"),
            ausgabe_token=_token(self.verbrauch, "completion_tokens"),
        )


def _denkteile(teile: list[Any]) -> list[Objekt]:
    """Aufeinanderfolgende Textstücke eines Denkteils zu einem verbinden."""
    verbunden: list[Objekt] = []
    for teil in map(als_objekt, teile):
        if verbunden and teil.get("type") == "text" and verbunden[-1].get("type") == "text":
            text = als_text(verbunden[-1].get("text")) + als_text(teil.get("text"))
            verbunden[-1] = {**verbunden[-1], "text": text}
        else:
            verbunden.append(dict(teil))
    return verbunden


def _token(verbrauch: Objekt, name: str) -> int | None:
    return als_zahl(verbrauch[name]) if name in verbrauch else None


def _modell(eintrag: Objekt, ziel: Ziel) -> Modell | None:
    kennung = als_text(eintrag.get("id"))
    if ziel.anbieter == "google":
        kennung = kennung.removeprefix("models/")
    stufen: tuple[str, ...] | None = None
    if ziel.anbieter == "mistral":
        faehigkeiten = als_objekt(eintrag.get("capabilities"))
        if (
            faehigkeiten.get("completion_chat") is False
            or faehigkeiten.get("function_calling") is False
        ):
            return None  # Der Chat braucht Gespräch und Werkzeuge.
        if faehigkeiten.get("reasoning") is False:
            stufen = ()
    return Modell(kennung=kennung, name=kennung, stufen=stufen) if kennung else None


class ChatCompletions:
    async def modelle(self, leitung: Leitung, ziel: Ziel) -> list[Modell]:
        url = f"{ziel.adresse}/models"
        async with leitung.sende("GET", url, kopf=_kopf(ziel)) as (status, stuecke):
            if status != 200:
                raise deute(status, await lies_ganz(stuecke))
            seite = await lies_json(stuecke)
        gefunden = [_modell(als_objekt(e), ziel) for e in als_liste(seite.get("data"))]
        je_kennung = {m.kennung: m for m in gefunden if m is not None}
        return [je_kennung[k] for k in sorted(je_kennung)]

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
            "messages": [
                {"role": "system", "content": anweisung},
                *(n for b in beitraege for n in _nachrichten(b, ziel)),
            ],
            "stream": True,
        }
        if ziel.anbieter != "mistral":
            koerper["stream_options"] = {"include_usage": True}
        if ziel.denkaufwand:
            koerper["reasoning_effort"] = ziel.denkaufwand
        if werkzeuge:
            koerper["tools"] = [
                {
                    "type": "function",
                    "function": {
                        "name": w.name,
                        "description": w.beschreibung,
                        "parameters": dict(w.schema),
                    },
                }
                for w in werkzeuge
            ]
        sammler = _Sammler()
        url = f"{ziel.adresse}/chat/completions"
        async with leitung.sende("POST", url, kopf=_kopf(ziel), koerper=koerper) as (
            status,
            stuecke,
        ):
            if status != 200:
                raise deute(status, await lies_ganz(stuecke))
            async with aclosing(ereignisse(stuecke)) as strom:
                async for _, daten in strom:
                    if daten.get("error"):
                        raise deute_im_strom(daten["error"])
                    if verbrauch := als_objekt(daten.get("usage")):
                        sammler.verbrauch = verbrauch
                    for wahl in map(als_objekt, als_liste(daten.get("choices"))):
                        if text := sammler.ergaenze(als_objekt(wahl.get("delta"))):
                            yield TextStueck(text)
                        ende = als_text(wahl.get("finish_reason"))
                        if ende == "error":
                            raise AnbieterError(Fehlerart.UEBERLASTET)
                        sammler.ende = ende or sammler.ende
        yield sammler.schluss()
