# SPDX-License-Identifier: AGPL-3.0-or-later
"""Werkzeuge des Chats: die des MCP-Servers, gebunden an eine Akte (Fachkonzept 11.1, E-66).

Der Server legt die Akte fest, nicht das Modell. Im Schema, das das Modell sieht, gibt es weder
``akte_id`` noch ``glaeubiger_id``; wo ein Werkzeug beides kennt, wählt es mit ``bezug``. Nennt
es trotzdem eine andere ID, scheitert der Aufruf wie bei einer Akte, die es nicht gibt. Ausgeführt
wird dasselbe Werkzeug mit denselben Rechten wie über MCP (``kern.mcp.ausfuehrung``).
"""

import copy
import uuid
from collections.abc import Mapping
from typing import Any, Final

from app.kern.mcp import NichtGefundenError, Werkzeug, Werkzeugregister
from app.kern.mcp.ausfuehrung import UngueltigeEingabeError
from app.kern.sprachmodell import Werkzeugangabe

ANGEBOTEN: Final = (
    "akte",
    "berechnung",
    "chronik",
    "glaeubiger",
    "wiedervorlagen",
    "schreiben_entwerfen",
    "vorschlag_zahlung",
    "vorschlag_ereignis",
    "vorschlag_wiedervorlage",
    "vorschlag_schriftverkehr",
)
# Sie zeigen mehr als diese Akte und ihren Gläubiger.
NICHT_ANGEBOTEN: Final = ("akten", "haushalt", "liquiditaet")

_AKTE: Final = "akte_id"
_GLAEUBIGER: Final = "glaeubiger_id"
_BEZUG: Final = "bezug"
# Über MCP listet das Werkzeug ohne ID alle Gläubiger; hier gibt es nur den der Akte.
_BESCHREIBUNG: Final = {
    "glaeubiger": (
        "Der Gläubiger dieser Akte mit Art, Anschrift und Kontakt, die Notiz als Inhalt Dritter."
    ),
}


def _felder(werkzeug: Werkzeug) -> tuple[bool, bool]:
    felder = werkzeug.eingabe.model_fields
    return _AKTE in felder, _GLAEUBIGER in felder


def _schema(werkzeug: Werkzeug) -> dict[str, Any]:
    schema = copy.deepcopy(werkzeug.eingabe.model_json_schema())
    eigenschaften: dict[str, Any] = schema.setdefault("properties", {})
    pflicht = [f for f in schema.pop("required", []) if f not in {_AKTE, _GLAEUBIGER}]
    for feld in (_AKTE, _GLAEUBIGER):
        eigenschaften.pop(feld, None)
    if all(_felder(werkzeug)):
        eigenschaften[_BEZUG] = {
            "type": "string",
            "enum": ["akte", "glaeubiger"],
            "description": "Diese Akte oder ihr Gläubiger.",
        }
        pflicht.append(_BEZUG)
    if pflicht:
        schema["required"] = pflicht
    return schema


def angaben(register: Werkzeugregister) -> tuple[Werkzeugangabe, ...]:
    """Die angebotenen Werkzeuge, wie das Modell sie sieht."""
    ergebnis: list[Werkzeugangabe] = []
    for name in ANGEBOTEN:
        werkzeug = register.werkzeug(name)
        if werkzeug is None:
            msg = f"Das Werkzeug {name} ist nicht angemeldet."
            raise LookupError(msg)
        ergebnis.append(
            Werkzeugangabe(
                name=name,
                beschreibung=_BESCHREIBUNG.get(name, werkzeug.beschreibung),
                schema=_schema(werkzeug),
            )
        )
    return tuple(ergebnis)


def binde(
    werkzeug: Werkzeug,
    argumente: Mapping[str, Any],
    *,
    akte_id: uuid.UUID,
    glaeubiger_id: uuid.UUID,
) -> dict[str, Any]:
    """Argumente des Modells mit der Akte des Gesprächs und ihrem Gläubiger.

    Raises:
        NichtGefundenError: wenn das Modell eine andere Akte oder einen anderen Gläubiger nennt.
        UngueltigeEingabeError: wenn der Bezug fehlt oder unbekannt ist.
    """
    gebunden = dict(argumente)
    eigene = {_AKTE: akte_id, _GLAEUBIGER: glaeubiger_id}
    genannt: list[str] = []
    for feld, kennung in eigene.items():
        wert = gebunden.pop(feld, None)
        if wert is None:
            continue
        if str(wert).lower() != str(kennung):
            raise NichtGefundenError
        genannt.append(feld)
    mit_akte, mit_glaeubiger = _felder(werkzeug)
    if not (mit_akte and mit_glaeubiger):
        gebunden[_AKTE if mit_akte else _GLAEUBIGER] = str(
            eigene[_AKTE if mit_akte else _GLAEUBIGER]
        )
        return gebunden
    bezug = gebunden.pop(_BEZUG, None)
    if bezug is None and len(genannt) == 1:
        feld = genannt[0]
    elif bezug in ("akte", "glaeubiger"):
        feld = f"{bezug}_id"
    else:
        raise UngueltigeEingabeError
    gebunden[feld] = str(eigene[feld])
    return gebunden
