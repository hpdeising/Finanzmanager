# SPDX-License-Identifier: AGPL-3.0-or-later
"""Adapter für die Responses API von OpenAI (Fachkonzept 11.1, E-66). Antworten erfunden."""

from typing import Any

import pytest

from app.kern.sprachmodell import (
    AnbieterError,
    Ergebnisse,
    Fehlerart,
    Grund,
    ModellText,
    PersonText,
    Werkzeugergebnis,
)
from tests.kern.sprachmodell.anbieter import (
    SCHLUESSEL,
    Server,
    als_json,
    als_strom,
    frage,
    liste,
    ziel,
)

BEGRUENDUNG: dict[str, Any] = {
    "type": "reasoning",
    "id": "rs_1",
    "summary": [],
    "encrypted_content": "gAAA==",
}
AUFRUF = {
    "type": "function_call",
    "id": "fc_1",
    "call_id": "call_1",
    "name": "akte",
    "arguments": '{"stichtag": "2026-12-24"}',
}


def _fertig(status: str = "completed", **angaben: Any) -> dict[str, Any]:
    antwort = {"status": status, "usage": {"input_tokens": 21, "output_tokens": 4}, **angaben}
    return {"type": f"response.{status}", "response": antwort}


def _teil(index: int, teil: dict[str, Any]) -> dict[str, Any]:
    return {"type": "response.output_item.done", "output_index": index, "item": teil}


def _text(text: str) -> dict[str, Any]:
    return {"type": "response.output_text.delta", "delta": text}


def test_text_ohne_ablage_beim_anbieter(server: Server) -> None:
    server.antwortet(
        als_strom([{"type": "response.created"}, _text("Guten "), _text("Tag."), _fertig()])
    )
    text, schluss = frage(ziel(server, "openai", denkaufwand="low"))
    assert (text, schluss.grund) == ("Guten Tag.", Grund.FERTIG)
    assert (schluss.eingabe_token, schluss.ausgabe_token) == (21, 4)
    (anfrage,) = server.anfragen
    assert anfrage.pfad == "/v1/responses"
    assert anfrage.kopf["authorization"] == f"Bearer {SCHLUESSEL}"
    assert anfrage.koerper == {
        "model": "modell-x",
        "instructions": "Anweisung",
        "input": [{"role": "user", "content": "Frage"}],
        "stream": True,
        "store": False,
        "reasoning": {"effort": "low"},
        "tools": [
            {
                "type": "function",
                "name": "akte",
                "description": "Liest die Akte.",
                "parameters": {"type": "object", "properties": {}},
                "strict": False,
            }
        ],
    }


def test_werkzeugaufruf_und_unveraenderte_rueckgabe(server: Server) -> None:
    """Alle Teile gehen zurück, auch die verschlüsselte Begründung (``store`` ist ``false``)."""
    server.antwortet(
        als_strom([_teil(0, BEGRUENDUNG), _teil(1, AUFRUF), _fertig()]),
        als_strom([_text("Fertig."), _fertig()]),
    )
    ziel_ = ziel(server, "openai")
    _, schluss = frage(ziel_)
    assert schluss.grund is Grund.WERKZEUGE
    (aufruf,) = schluss.aufrufe
    assert (aufruf.kennung, aufruf.name) == ("call_1", "akte")
    assert aufruf.argumente == {"stichtag": "2026-12-24"}
    ergebnis = Ergebnisse((Werkzeugergebnis("call_1", "akte", "Ergebnis"),))
    verlauf = [PersonText("a"), ModellText("b"), PersonText("c"), schluss.schritt, ergebnis]
    assert frage(ziel_, verlauf)[0] == "Fertig."
    assert server.anfragen[1].koerper["input"] == [
        {"role": "user", "content": "a"},
        {"role": "assistant", "content": "b"},
        {"role": "user", "content": "c"},
        BEGRUENDUNG,
        AUFRUF,
        {"type": "function_call_output", "call_id": "call_1", "output": "Ergebnis"},
    ]
    assert "reasoning" not in server.anfragen[1].koerper


@pytest.mark.parametrize(
    ("grund", "erwartet"),
    [("max_output_tokens", Grund.LAENGE), ("content_filter", Grund.VERWEIGERT)],
)
def test_unvollstaendig_ruft_kein_werkzeug_auf(server: Server, grund: str, erwartet: Grund) -> None:
    ende = _fertig("incomplete", incomplete_details={"reason": grund})
    server.antwortet(als_strom([_teil(0, AUFRUF), ende]))
    _, schluss = frage(ziel(server, "openai"))
    assert (schluss.grund, schluss.aufrufe) == (erwartet, ())


def test_verweigerung_ist_sichtbar(server: Server) -> None:
    ablehnung = {"type": "response.refusal.delta", "delta": "Das geht nicht."}
    server.antwortet(als_strom([ablehnung, _fertig()]))
    text, schluss = frage(ziel(server, "openai"))
    assert (text, schluss.grund) == ("Das geht nicht.", Grund.VERWEIGERT)


@pytest.mark.parametrize(
    ("status", "fehler_", "erwartet"),
    [
        (401, {"code": "invalid_api_key"}, Fehlerart.SCHLUESSEL),
        (429, {"code": "insufficient_quota"}, Fehlerart.GUTHABEN),
        (429, {"code": "credit_balance_exhausted"}, Fehlerart.GUTHABEN),
        (404, {"code": "model_not_found"}, Fehlerart.MODELL),
        (
            400,
            {"code": "unsupported_value", "param": "reasoning.effort"},
            Fehlerart.DENKAUFWAND,
        ),
        (400, {"code": "context_length_exceeded"}, Fehlerart.ZU_LANG),
        (503, {"code": "server_is_overloaded"}, Fehlerart.UEBERLASTET),
    ],
)
def test_fehler_in_eigenen_worten(
    server: Server, status: int, fehler_: dict[str, str], erwartet: Fehlerart
) -> None:
    server.antwortet(als_json({"error": {**fehler_, "message": "Text des Anbieters"}}, status))
    with pytest.raises(AnbieterError) as fehler:
        frage(ziel(server, "openai"))
    assert fehler.value.art is erwartet
    assert "Text des Anbieters" not in str(fehler.value)


@pytest.mark.parametrize(
    "ereignis",
    [
        {"type": "error", "code": "insufficient_quota", "message": "…"},
        {"type": "response.failed", "response": {"error": {"code": "insufficient_quota"}}},
    ],
)
def test_fehler_im_datenstrom(server: Server, ereignis: dict[str, Any]) -> None:
    server.antwortet(als_strom([_text("Halb"), ereignis]))
    with pytest.raises(AnbieterError) as fehler:
        frage(ziel(server, "openai"))
    assert fehler.value.art is Fehlerart.GUTHABEN


def test_abgerissene_antwort_ist_kein_erfolg(server: Server) -> None:
    server.antwortet(als_strom([_text("Halb")]))
    with pytest.raises(AnbieterError) as fehler:
        frage(ziel(server, "openai"))
    assert fehler.value.art is Fehlerart.ANTWORT


def test_modelle(server: Server) -> None:
    server.antwortet(als_json({"data": [{"id": "modell-b"}, {"id": "modell-a"}, {"x": 1}]}))
    modelle = liste(ziel(server, "openai"))
    assert [m.kennung for m in modelle] == ["modell-a", "modell-b"]
    assert all(m.stufen is None for m in modelle)
