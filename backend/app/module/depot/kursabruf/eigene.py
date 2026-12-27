# SPDX-License-Identifier: AGPL-3.0-or-later
"""Kursquelle „Eigene Adresse“ (Fachkonzept 11.1, E-73).

Die Person gibt eine URL mit Platzhaltern an und sagt, wo Tag, Kurs und Währung in der
JSON-Antwort stehen. Eine Fundstelle ist ein Pfad aus Feldnamen und Nummern, getrennt durch
Punkte; ``*`` steht für jeden Eintrag einer Liste:

- ``datum`` in ``{"datum": "2025-03-03", …}``
- ``kurse.*.tag`` in ``{"kurse": [{"tag": "2025-03-03"}, …]}``
- ``*.tag`` in ``[{"tag": "2025-03-03"}, …]``
"""

import re
from datetime import date
from typing import Any, Final, cast, override
from urllib.parse import quote

from app.kern.sprachmodell import Leitung, pruefe_adresse
from app.module.depot.kursabruf.fehler import Abrufart, KursabrufError
from app.module.depot.kursabruf.quelle import (
    Kursquelle,
    Papier,
    Quellenzugang,
    Tageskurs,
    Treffer,
    als_dezimalzahl,
    als_kurztext,
    als_tag,
    hole_json,
)

PLATZHALTER: Final = ("isin", "kennung", "schluessel")
HOECHSTLAENGE_VORLAGE: Final = 1000
HOECHSTLAENGE_FUNDSTELLE: Final = 200
_KLAMMER: Final = re.compile(r"\{([^{}]*)\}")
_SERVER: Final = re.compile(r"[a-z]+://[^/?#{}\\]+(?=[/?])", re.IGNORECASE)


def pruefe_vorlage(eingabe: str) -> str:
    """Adresse mit Platzhaltern, geprüft; ob das Ziel erlaubt ist, entscheidet die Verbindung.

    Raises:
        ValueError: mit einer Meldung für die Oberfläche; sie nennt die Eingabe nicht.
    """
    vorlage = eingabe.strip()
    if len(vorlage) > HOECHSTLAENGE_VORLAGE or not vorlage.isprintable() or " " in vorlage:
        msg = f"Bitte eine Adresse ohne Leerzeichen mit höchstens {HOECHSTLAENGE_VORLAGE} Zeichen."
        raise ValueError(msg)
    namen = _KLAMMER.findall(vorlage)
    if any(n not in PLATZHALTER for n in namen) or re.search(r"[{}]", _KLAMMER.sub("", vorlage)):
        msg = "Als Platzhalter gibt es nur {isin}, {kennung} und {schluessel}."
        raise ValueError(msg)
    if not {"isin", "kennung"} & set(namen):
        msg = "In der Adresse fehlt {isin} oder {kennung}."
        raise ValueError(msg)
    server = _SERVER.match(vorlage)
    if server is None:
        msg = (
            "Die Adresse beginnt mit https:// oder http:// und dem Namen des Servers. Platzhalter"
            " stehen erst dahinter."
        )
        raise ValueError(msg)
    if "#" in vorlage:
        msg = "Die Adresse darf kein # enthalten."
        raise ValueError(msg)
    pruefe_adresse(server.group())
    return vorlage


def pruefe_fundstelle(eingabe: str, was: str) -> str:
    """Raises:
    ValueError: mit einer Meldung für die Oberfläche.
    """
    pfad = eingabe.strip()
    teile = pfad.split(".")
    if not pfad or len(pfad) > HOECHSTLAENGE_FUNDSTELLE or not pfad.isprintable():
        msg = f"{was}: Bitte angeben, wo die Angabe in der Antwort steht."
        raise ValueError(msg)
    if any(not teil.strip() for teil in teile) or teile.count("*") > 1:
        msg = f"{was}: Trenne Felder mit einem Punkt; * darf nur einmal vorkommen."
        raise ValueError(msg)
    return pfad


def werte_an(antwort: object, pfad: str) -> list[object]:
    """Alle Werte an der Fundstelle; ohne ``*`` ist es genau einer.

    Raises:
        KursabrufError: wenn ein Feld fehlt.
    """
    stellen: list[object] = [antwort]
    for teil in pfad.split("."):
        weiter: list[object] = []
        for stelle in stellen:
            if isinstance(stelle, list):
                liste = cast("list[Any]", stelle)
                if teil == "*":
                    weiter.extend(liste)
                    continue
                if teil.isascii() and teil.isdigit() and int(teil) < len(liste):
                    weiter.append(liste[int(teil)])
                    continue
            elif isinstance(stelle, dict) and teil in stelle:
                weiter.append(cast("dict[str, Any]", stelle)[teil])
                continue
            raise KursabrufError(Abrufart.ANTWORT)
        stellen = weiter
    return stellen


class EigeneAdresse(Kursquelle):
    @property
    @override
    def kann_suchen(self) -> bool:
        return False

    @override
    def braucht_kennung(self, zugang: Quellenzugang) -> bool:
        return "{kennung}" in zugang.adresse

    @override
    async def suche(self, leitung: Leitung, zugang: Quellenzugang, begriff: str) -> list[Treffer]:
        return []

    @override
    async def beschreibe(
        self, leitung: Leitung, zugang: Quellenzugang, papier: Papier
    ) -> Treffer | None:
        return None

    @override
    async def kurse(
        self, leitung: Leitung, zugang: Quellenzugang, papier: Papier, von: date, bis: date
    ) -> list[Tageskurs]:
        url, kopf = _anfrage(zugang, papier)
        return deute(await hole_json(leitung, url, kopf), zugang)


def _anfrage(zugang: Quellenzugang, papier: Papier) -> tuple[str, dict[str, str]]:
    """URL und Kopfzeilen; jeder Wert ist kodiert und kann die Adresse nicht verändern."""
    werte = {
        "isin": papier.isin,
        "kennung": papier.kennung or "",
        "schluessel": zugang.schluessel or "",
    }
    url = _KLAMMER.sub(lambda m: quote(werte[m.group(1)], safe=""), zugang.adresse)
    im_kopf = zugang.schluessel is not None and "{schluessel}" not in zugang.adresse
    return url, {"Authorization": f"Bearer {zugang.schluessel}"} if im_kopf else {}


def deute(antwort: object, zugang: Quellenzugang) -> list[Tageskurs]:
    """Tageskurse aus der Antwort; jeder Tag höchstens einmal.

    Raises:
        KursabrufError: wenn eine Angabe fehlt, sich nicht zuordnen lässt oder doppelt ist.
    """
    stellen = zugang.fundstellen
    assert stellen is not None  # noqa: S101 - CHECK der Datenbank
    tage = [als_tag(w) for w in werte_an(antwort, stellen.tag)]
    kurse = [als_dezimalzahl(w) for w in werte_an(antwort, stellen.kurs)]
    waehrungen = [als_kurztext(w, 10) or "" for w in werte_an(antwort, stellen.waehrung)]
    if len(waehrungen) == 1:
        waehrungen *= len(tage)
    if not len(tage) == len(kurse) == len(waehrungen) or len(set(tage)) != len(tage):
        raise KursabrufError(Abrufart.ANTWORT)
    return [Tageskurs(*werte) for werte in zip(tage, kurse, waehrungen, strict=True)]
