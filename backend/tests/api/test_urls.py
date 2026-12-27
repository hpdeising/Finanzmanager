# SPDX-License-Identifier: AGPL-3.0-or-later
"""Keine personenbezogenen Daten in URLs (CLAUDE.md: Protokolle ohne personenbezogene Daten).

Pfad und Query stehen in den Zugriffsprotokollen von nginx und uvicorn und im Fehlerprotokoll
von Caddy. Deshalb tragen sie nur UUIDs, Stichtage, Schalter und feste Auswahlwerte, nie Namen,
Aktenzeichen, IBANs, Beträge, Dateinamen oder Suchbegriffe. Ein neuer Parameter in Pfad oder
Query kommt nur dazu, wenn er hier mit Begründung steht.
"""

import json
from typing import Any

from app.api.openapi import openapi_json

# Parameter in der Query mit ihrem Schema; alles andere gehört in den Körper oder einen Header.
QUERY: dict[str, str] = {
    "stichtag": "date",  # Datum der Auswertung, kein Personenbezug
    "auch_irrtuemliche": "boolean",
    "ereignis_id": "uuid",
    "profil_id": "uuid",
    "blatt": "integer",  # Nummer des Blatts einer Excel-Datei, nie ihr Name (E-79)
    "dateiformat": "enum",  # csv oder camt053
    "wertstellung_aus": "enum",  # buchungstag oder valuta
    "format": "enum",  # pdf oder docx
    "ablegen": "boolean",
    "im_stand_enthalten": "boolean",  # Antwort auf die Frage der Vorschau (E-76)
    "stand_uebernehmen": "boolean",
}

# Parameter im Pfad, die keine UUID sind.
PFAD: dict[str, set[str]] = {
    "nummer": {"muster ^V-0[1-6]$", "muster ^F-0[12]$"},  # Vorlage eines Schreibens, etwa V-01
}


def _art(schema: dict[str, Any], komponenten: dict[str, Any]) -> str:
    """``uuid``, ``date``, ``boolean``, ``enum`` oder ``muster …``; sonst der Typ (``string``)."""
    if "anyOf" in schema:
        arten = {_art(s, komponenten) for s in schema["anyOf"] if s.get("type") != "null"}
        (art,) = arten
        return art
    if "$ref" in schema:
        return _art(komponenten[schema["$ref"].rsplit("/", 1)[-1]], komponenten)
    if "enum" in schema:
        return "enum"
    if "pattern" in schema:
        return f"muster {schema['pattern']}"
    return schema.get("format") or schema.get("type", "?")


def _parameter(ort: str) -> set[tuple[str, str, str]]:
    dokument = json.loads(openapi_json())
    komponenten = dokument["components"]["schemas"]
    gefunden: set[tuple[str, str, str]] = set()
    for pfad, operationen in dokument["paths"].items():
        for methode, operation in operationen.items():
            for parameter in operation.get("parameters", []):
                if parameter["in"] == ort:
                    art = _art(parameter["schema"], komponenten)
                    gefunden.add((f"{methode.upper()} {pfad}", parameter["name"], art))
    return gefunden


def test_query_nur_mit_erlaubten_parametern() -> None:
    gefunden = _parameter("query")
    assert gefunden
    unerlaubt = {(route, name, art) for route, name, art in gefunden if QUERY.get(name) != art}
    assert unerlaubt == set()


def test_pfad_nur_mit_uuids() -> None:
    gefunden = _parameter("path")
    assert gefunden
    unerlaubt = {
        (route, name, art)
        for route, name, art in gefunden
        if art != "uuid" and art not in PFAD.get(name, set())
    }
    assert unerlaubt == set()


def test_dateiname_im_header() -> None:
    kopf = {(route, name) for route, name, _ in _parameter("header")}
    assert ("POST /api/verbindlichkeiten/akten/{akte_id}/dokumente", "X-Dateiname") in kopf
