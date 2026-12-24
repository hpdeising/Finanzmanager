# SPDX-License-Identifier: AGPL-3.0-or-later
"""Bausteine des Chats ohne Datenbank: Anweisung, Werkzeuge, Gesprächsverlauf (E-66)."""

import json
import uuid
from datetime import UTC, date, datetime
from typing import Any

import pytest

from app.kern.mcp import REGISTER, NichtGefundenError
from app.kern.mcp.ausfuehrung import UngueltigeEingabeError
from app.kern.module import lade_module
from app.kern.sprachmodell import ModellText, PersonText
from app.module.verbindlichkeiten.chat import anweisung
from app.module.verbindlichkeiten.chat.verlauf import Inhalt, Nachricht, als_beitraege
from app.module.verbindlichkeiten.chat.werkzeuge import (
    ANGEBOTEN,
    NICHT_ANGEBOTEN,
    angaben,
    binde,
)

AKTE = uuid.uuid4()
GLAEUBIGER = uuid.uuid4()


@pytest.fixture(autouse=True)
def _module() -> None:  # pyright: ignore[reportUnusedFunction]
    lade_module()


def test_anweisung_ergaenzt_nur_das_datum() -> None:
    text = anweisung(date(2026, 12, 24))
    assert text.endswith("\n\nHeute ist der 24.12.2026.")
    for teil in ("Berechne Beträge, Zinsen und Fristen nie selbst", "ungeprüft", "inhalte_dritter"):
        assert teil in text


def test_jedes_werkzeug_ist_entschieden() -> None:
    """Ein neues Werkzeug des MCP-Servers erscheint nicht von selbst im Chat: Es muss in einer
    der beiden Listen stehen."""
    namen = {w.name for w in REGISTER.werkzeuge()}
    assert namen == {*ANGEBOTEN, *NICHT_ANGEBOTEN}


def test_kein_angebotenes_werkzeug_nennt_eine_id_der_akte() -> None:
    for angabe in angaben(REGISTER):
        schema = json.dumps(angabe.schema)
        assert "akte_id" not in schema, angabe.name
        assert "glaeubiger_id" not in schema, angabe.name
        werkzeug = REGISTER.werkzeug(angabe.name)
        assert werkzeug is not None
        beide = {"akte_id", "glaeubiger_id"} <= set(werkzeug.eingabe.model_fields)
        assert ("bezug" in angabe.schema["properties"]) is beide
        assert ("bezug" in angabe.schema.get("required", [])) is beide


def _binde(name: str, argumente: dict[str, Any]) -> dict[str, Any]:
    werkzeug = REGISTER.werkzeug(name)
    assert werkzeug is not None
    return binde(werkzeug, argumente, akte_id=AKTE, glaeubiger_id=GLAEUBIGER)


def test_der_server_setzt_akte_und_glaeubiger() -> None:
    assert _binde("akte", {"stichtag": "2026-12-24"}) == {
        "stichtag": "2026-12-24",
        "akte_id": str(AKTE),
    }
    assert _binde("glaeubiger", {}) == {"glaeubiger_id": str(GLAEUBIGER)}
    assert _binde("chronik", {"bezug": "akte"}) == {"akte_id": str(AKTE)}
    assert _binde("chronik", {"bezug": "glaeubiger"}) == {"glaeubiger_id": str(GLAEUBIGER)}
    # Die eigene ID aus einem Ergebnis darf das Modell nennen.
    assert _binde("akte", {"akte_id": str(AKTE)}) == {"akte_id": str(AKTE)}
    assert _binde("chronik", {"akte_id": str(AKTE)}) == {"akte_id": str(AKTE)}


@pytest.mark.parametrize(
    ("name", "argumente"),
    [
        ("akte", {"akte_id": str(uuid.uuid4())}),
        ("akte", {"akte_id": str(GLAEUBIGER)}),
        ("akte", {"akte_id": ["liste"]}),
        ("glaeubiger", {"glaeubiger_id": str(uuid.uuid4())}),
        ("chronik", {"bezug": "akte", "akte_id": str(uuid.uuid4())}),
        ("chronik", {"bezug": "akte", "glaeubiger_id": str(uuid.uuid4())}),
    ],
)
def test_andere_ids_gibt_es_nicht(name: str, argumente: dict[str, Any]) -> None:
    with pytest.raises(NichtGefundenError):
        _binde(name, argumente)


@pytest.mark.parametrize("argumente", [{}, {"bezug": "haushalt"}, {"bezug": ["akte"]}])
def test_ohne_bezug_keine_abfrage(argumente: dict[str, Any]) -> None:
    with pytest.raises(UngueltigeEingabeError):
        _binde("chronik", argumente)


def _nachricht(rolle: Any, text: str | None) -> Nachricht:
    return Nachricht(
        id=uuid.uuid4(),
        rolle=rolle,
        stand="vollstaendig",
        angelegt_am=datetime.now(UTC),
        inhalt=None if text is None else Inhalt(text),
    )


def test_bisheriges_gespraech_wechselt_zwischen_person_und_modell() -> None:
    bisher = [
        _nachricht("modell", "Rest eines nicht lesbaren Anfangs"),
        _nachricht("person", "Eins"),
        _nachricht("modell", ""),
        _nachricht("person", None),
        _nachricht("person", "Zwei"),
        _nachricht("modell", "Antwort"),
        _nachricht("person", "Drei"),
    ]
    assert als_beitraege(bisher) == [
        PersonText("Eins\n\nZwei"),
        ModellText("Antwort"),
        PersonText("Drei"),
    ]
