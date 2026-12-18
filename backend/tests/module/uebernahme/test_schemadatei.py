# SPDX-License-Identifier: AGPL-3.0-or-later
"""``docs/import/schema.json`` entspricht den Modellen, und das Beispiel ist danach gültig (E-63).

Das Schema erzeugt ``python -m app.kern.uebernahme.schemadatei`` aus denselben Modellen, mit denen
das Programm Pakete prüft. Ein Test vergleicht es mit der eingecheckten Datei. Ein zweiter prüft
``beispiel.json`` gegen das Schema mit einem kleinen Prüfer für genau die Schlüsselwörter, die
das Schema benutzt; ein unbekanntes Schlüsselwort lässt den Test scheitern, statt es zu
übergehen. So braucht der Test keine neue Abhängigkeit.
"""

import json
import re
from datetime import date
from typing import Any, cast

import pytest

from app.kern.uebernahme.schemadatei import schema_json
from tests.module.uebernahme.pakete import IMPORT, beispiel_json

SCHEMA = IMPORT / "schema.json"
# Nur Anmerkungen; sie prüfen nichts.
ANMERKUNGEN = {"$id", "$schema", "$defs", "title", "description", "default", "examples"}
TYPEN: dict[str, tuple[type, ...]] = {
    "object": (dict,),
    "array": (list,),
    "string": (str,),
    "boolean": (bool,),
    "null": (type(None),),
}


class UngueltigError(Exception):
    """Der Wert passt nicht zum Schema."""


def _ist_typ(wert: object, typ: str) -> bool:
    if typ == "integer":
        return isinstance(wert, int) and not isinstance(wert, bool)
    if typ in ("object", "array", "string", "null"):
        return isinstance(wert, TYPEN[typ])
    if typ == "boolean":
        return isinstance(wert, bool)
    raise AssertionError(f"Typ {typ} kennt der Prüfer nicht.")


def pruefe(wert: object, teil: dict[str, Any], wurzel: dict[str, Any], ort: str = "") -> None:
    """``wert`` gegen ``teil`` prüfen; wirft ``UngueltigError`` mit der Stelle."""
    for schluessel in teil:
        if schluessel in ANMERKUNGEN:
            continue
        if schluessel not in {
            "$ref",
            "additionalProperties",
            "anyOf",
            "const",
            "enum",
            "format",
            "items",
            "maxLength",
            "minItems",
            "minLength",
            "pattern",
            "properties",
            "required",
            "type",
        }:
            raise AssertionError(f"Schlüsselwort {schluessel} kennt der Prüfer nicht ({ort}).")
    if "$ref" in teil:
        name = cast("str", teil["$ref"]).removeprefix("#/$defs/")
        pruefe(wert, wurzel["$defs"][name], wurzel, ort)
    if "anyOf" in teil:
        for zweig in teil["anyOf"]:
            try:
                pruefe(wert, zweig, wurzel, ort)
                break
            except UngueltigError:
                continue
        else:
            raise UngueltigError(f"{ort}: passt zu keiner Möglichkeit")
    if "type" in teil and not _ist_typ(wert, teil["type"]):
        raise UngueltigError(f"{ort}: {teil['type']} erwartet")
    if "const" in teil and wert != teil["const"]:
        raise UngueltigError(f"{ort}: {teil['const']!r} erwartet")
    if "enum" in teil and wert not in teil["enum"]:
        raise UngueltigError(f"{ort}: Wert nicht erlaubt")
    if isinstance(wert, str):
        if "pattern" in teil and re.search(teil["pattern"], wert) is None:
            raise UngueltigError(f"{ort}: Muster")
        if "minLength" in teil and len(wert) < teil["minLength"]:
            raise UngueltigError(f"{ort}: zu kurz")
        if "maxLength" in teil and len(wert) > teil["maxLength"]:
            raise UngueltigError(f"{ort}: zu lang")
        if teil.get("format") == "date":
            try:
                date.fromisoformat(wert)
            except ValueError:
                raise UngueltigError(f"{ort}: Datum") from None
            if not re.fullmatch(r"[0-9]{4}-[0-9]{2}-[0-9]{2}", wert):
                raise UngueltigError(f"{ort}: Datum")
        elif "format" in teil:
            raise AssertionError(f"Format {teil['format']} kennt der Prüfer nicht ({ort}).")
    if isinstance(wert, list):
        liste = cast("list[object]", wert)
        if "minItems" in teil and len(liste) < teil["minItems"]:
            raise UngueltigError(f"{ort}: zu wenige Einträge")
        if "items" in teil:
            for nummer, eintrag in enumerate(liste):
                pruefe(eintrag, teil["items"], wurzel, f"{ort}/{nummer}")
    if isinstance(wert, dict):
        objekt = cast("dict[str, object]", wert)
        eigenschaften: dict[str, Any] = teil.get("properties", {})
        for name in teil.get("required", []):
            if name not in objekt:
                raise UngueltigError(f"{ort}/{name}: fehlt")
        for name, eintrag in objekt.items():
            if name in eigenschaften:
                pruefe(eintrag, eigenschaften[name], wurzel, f"{ort}/{name}")
            elif teil.get("additionalProperties") is False:
                raise UngueltigError(f"{ort}/{name}: unbekanntes Feld")
            elif isinstance(teil.get("additionalProperties"), dict):
                pruefe(eintrag, teil["additionalProperties"], wurzel, f"{ort}/{name}")


def gueltig(wert: object) -> None:
    schema = cast("dict[str, Any]", json.loads(SCHEMA.read_text("utf-8")))
    pruefe(wert, schema, schema)


def test_eingecheckte_schemadatei_entspricht_den_modellen() -> None:
    assert SCHEMA.read_text("utf-8") == schema_json(), (
        "docs/import/schema.json ist veraltet. Neu erzeugen aus backend/ mit: "
        "uv run python -m app.kern.uebernahme.schemadatei > ../docs/import/schema.json"
    )


def test_beispiel_ist_gueltig() -> None:
    gueltig(beispiel_json())


@pytest.mark.parametrize(
    ("stelle", "wert"),
    [
        ("betrag", "200.001"),
        ("betrag", 200),
        ("datum", "01.04.2022"),
        ("unbekannt", "x"),
    ],
)
def test_pruefer_lehnt_ab(stelle: str, wert: object) -> None:
    """Gegenprobe des Prüfers selbst: Er erkennt, was das Programm ablehnt."""
    paket = beispiel_json()
    paket["akten"][0]["zahlungen"][0][stelle] = wert
    with pytest.raises(UngueltigError):
        gueltig(paket)
