# SPDX-License-Identifier: AGPL-3.0-or-later
"""Adapter für die Messages API von Anthropic (Fachkonzept 11.1, E-66). Antworten erfunden."""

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
from app.kern.sprachmodell.anthropic import ANTWORT_OHNE_ANGABE, VERSION
from tests.kern.sprachmodell.anbieter import (
    SCHLUESSEL,
    Server,
    als_json,
    als_strom,
    frage,
    liste,
    ziel,
)


def _start(eingabe: int = 12) -> dict[str, Any]:
    return {"type": "message_start", "message": {"usage": {"input_tokens": eingabe}}}


def _block(index: int, block: dict[str, Any], *stuecke: dict[str, Any]) -> list[dict[str, Any]]:
    return [
        {"type": "content_block_start", "index": index, "content_block": block},
        *({"type": "content_block_delta", "index": index, "delta": s} for s in stuecke),
        {"type": "content_block_stop", "index": index},
    ]


def _ende(grund: str, ausgabe: int = 7) -> list[dict[str, Any]]:
    return [
        {
            "type": "message_delta",
            "delta": {"stop_reason": grund},
            "usage": {"output_tokens": ausgabe},
        },
        {"type": "message_stop"},
    ]


def test_text_laeuft_fortlaufend_ein(server: Server) -> None:
    server.antwortet(
        als_strom(
            [
                _start(),
                {"type": "ping"},
                *_block(
                    0,
                    {"type": "text", "text": ""},
                    {"type": "text_delta", "text": "Guten "},
                    {"type": "text_delta", "text": "Tag."},
                ),
                {"type": "kuenftige_art", "inhalt": 1},
                *_ende("end_turn"),
            ]
        )
    )
    text, schluss = frage(ziel(server, "anthropic", denkaufwand="high", antwort_hoechstens=9000))
    assert text == "Guten Tag."
    assert schluss.grund is Grund.FERTIG
    assert (schluss.eingabe_token, schluss.ausgabe_token) == (12, 7)
    (anfrage,) = server.anfragen
    assert (anfrage.methode, anfrage.pfad) == ("POST", "/v1/messages")
    assert anfrage.kopf["x-api-key"] == SCHLUESSEL
    assert anfrage.kopf["anthropic-version"] == VERSION
    assert "authorization" not in anfrage.kopf
    assert anfrage.koerper == {
        "model": "modell-x",
        "max_tokens": 9000,
        "system": "Anweisung",
        "messages": [{"role": "user", "content": "Frage"}],
        "stream": True,
        "output_config": {"effort": "high"},
        "tools": [
            {
                "name": "akte",
                "description": "Liest die Akte.",
                "input_schema": {"type": "object", "properties": {}},
            }
        ],
    }


def test_werkzeugaufruf_und_unveraenderte_rueckgabe(server: Server) -> None:
    """Denkblöcke mit Signatur gehen in der Werkzeugschleife unverändert zurück."""
    server.antwortet(
        als_strom(
            [
                _start(),
                *_block(
                    0,
                    {"type": "thinking", "thinking": "", "signature": ""},
                    {"type": "thinking_delta", "thinking": "still "},
                    {"type": "thinking_delta", "thinking": "gedacht"},
                    {"type": "signature_delta", "signature": "sig=="},
                ),
                *_block(1, {"type": "redacted_thinking", "data": "geheim=="}),
                *_block(2, {"type": "text", "text": ""}),
                *_block(
                    3,
                    {"type": "tool_use", "id": "wz_1", "name": "akte", "input": {}},
                    {"type": "input_json_delta", "partial_json": '{"stich'},
                    {"type": "input_json_delta", "partial_json": 'tag": "2026-12-24"}'},
                ),
                *_block(4, {"type": "tool_use", "id": "wz_2", "name": "chronik", "input": {}}),
                *_ende("tool_use"),
            ]
        ),
        als_strom([_start(), *_block(0, {"type": "text", "text": "Fertig."}), *_ende("end_turn")]),
    )
    ziel_ = ziel(server, "anthropic")
    text, schluss = frage(ziel_)
    assert text == ""  # Gedachtes bekommt die Person nicht zu sehen
    assert schluss.grund is Grund.WERKZEUGE
    assert [(a.kennung, a.name, a.argumente) for a in schluss.aufrufe] == [
        ("wz_1", "akte", {"stichtag": "2026-12-24"}),
        ("wz_2", "chronik", {}),
    ]
    ergebnisse = Ergebnisse(
        (
            Werkzeugergebnis("wz_1", "akte", "Ergebnis"),
            Werkzeugergebnis("wz_2", "chronik", "Abgelehnt", fehler=True),
        )
    )
    text, _ = frage(
        ziel_,
        [PersonText("alt"), ModellText("früher"), PersonText("neu"), schluss.schritt, ergebnisse],
    )
    assert text == "Fertig."
    nachrichten = server.anfragen[1].koerper["messages"]
    assert nachrichten[1] == {"role": "assistant", "content": "früher"}
    assert nachrichten[3] == {
        "role": "assistant",
        "content": [
            {"type": "thinking", "thinking": "still gedacht", "signature": "sig=="},
            {"type": "redacted_thinking", "data": "geheim=="},
            {
                "type": "tool_use",
                "id": "wz_1",
                "name": "akte",
                "input": {"stichtag": "2026-12-24"},
            },
            {"type": "tool_use", "id": "wz_2", "name": "chronik", "input": {}},
        ],
    }
    assert nachrichten[4] == {
        "role": "user",
        "content": [
            {
                "type": "tool_result",
                "tool_use_id": "wz_1",
                "content": "Ergebnis",
                "is_error": False,
            },
            {
                "type": "tool_result",
                "tool_use_id": "wz_2",
                "content": "Abgelehnt",
                "is_error": True,
            },
        ],
    }
    assert "output_config" not in server.anfragen[1].koerper
    assert server.anfragen[1].koerper["max_tokens"] == ANTWORT_OHNE_ANGABE


def test_kaputte_argumente_brechen_nichts_ab(server: Server) -> None:
    aufruf: dict[str, Any] = {"type": "tool_use", "id": "wz_1", "name": "akte", "input": {}}
    stueck = {"type": "input_json_delta", "partial_json": '{"stichtag": '}
    server.antwortet(als_strom([_start(), *_block(0, aufruf, stueck), *_ende("tool_use")]))
    _, schluss = frage(ziel(server, "anthropic"))
    assert schluss.aufrufe[0].argumente is None
    assert schluss.schritt.teile[0]["input"] == {}


@pytest.mark.parametrize(
    ("grund", "erwartet"),
    [
        ("max_tokens", Grund.LAENGE),
        ("model_context_window_exceeded", Grund.LAENGE),
        ("refusal", Grund.VERWEIGERT),
        ("stop_sequence", Grund.FERTIG),
    ],
)
def test_gruende(server: Server, grund: str, erwartet: Grund) -> None:
    server.antwortet(als_strom([_start(), *_ende(grund)]))
    assert frage(ziel(server, "anthropic"))[1].grund is erwartet


@pytest.mark.parametrize(
    ("status", "art", "meldung", "erwartet"),
    [
        (401, "authentication_error", "invalid x-api-key", Fehlerart.SCHLUESSEL),
        (402, "billing_error", "…", Fehlerart.GUTHABEN),
        (429, "rate_limit_error", "…", Fehlerart.GUTHABEN),
        (404, "not_found_error", "model: modell-x", Fehlerart.MODELL),
        (
            400,
            "invalid_request_error",
            "output_config.effort 'max' is not supported",
            Fehlerart.DENKAUFWAND,
        ),
        (400, "invalid_request_error", "prompt is too long: 9 > 1", Fehlerart.ZU_LANG),
        (529, "overloaded_error", "Overloaded", Fehlerart.UEBERLASTET),
        (400, "invalid_request_error", "etwas anderes", Fehlerart.ABGELEHNT),
    ],
)
def test_fehler_in_eigenen_worten(
    server: Server, status: int, art: str, meldung: str, erwartet: Fehlerart
) -> None:
    server.antwortet(
        als_json({"type": "error", "error": {"type": art, "message": meldung}}, status)
    )
    with pytest.raises(AnbieterError) as fehler:
        frage(ziel(server, "anthropic"))
    assert fehler.value.art is erwartet
    assert meldung not in str(fehler.value)


def test_fehler_im_datenstrom(server: Server) -> None:
    fehler_ = {"type": "error", "error": {"type": "overloaded_error", "message": "Overloaded"}}
    server.antwortet(als_strom([_start(), fehler_]))
    with pytest.raises(AnbieterError) as fehler:
        frage(ziel(server, "anthropic"))
    assert fehler.value.art is Fehlerart.UEBERLASTET


def test_abgerissene_antwort_ist_kein_erfolg(server: Server) -> None:
    server.antwortet(als_strom([_start(), *_block(0, {"type": "text", "text": "Halb"})]))
    with pytest.raises(AnbieterError) as fehler:
        frage(ziel(server, "anthropic"))
    assert fehler.value.art is Fehlerart.ANTWORT


def test_modelle_mit_stufen_ueber_mehrere_seiten(server: Server) -> None:
    ja, nein = {"supported": True}, {"supported": False}
    server.antwortet(
        als_json(
            {
                "data": [
                    {
                        "id": "modell-a",
                        "display_name": "Modell A",
                        "max_tokens": 32000,
                        "capabilities": {
                            "effort": {
                                "supported": True,
                                "low": ja,
                                "medium": ja,
                                "high": ja,
                                "xhigh": None,
                                "max": nein,
                            }
                        },
                    }
                ],
                "has_more": True,
                "last_id": "modell-a",
            }
        ),
        als_json(
            {
                "data": [
                    {"id": "modell-b", "capabilities": {"effort": {**nein, "low": nein}}},
                    {"id": "modell-c"},
                ],
                "has_more": False,
            }
        ),
    )
    a, b, c = liste(ziel(server, "anthropic"))
    assert (a.kennung, a.name, a.stufen) == ("modell-a", "Modell A", ("low", "medium", "high"))
    assert a.antwort_hoechstens == 32000
    assert (b.name, b.stufen) == ("modell-b", ())  # kein Denkaufwand einstellbar
    assert c.stufen is None  # nicht gemeldet
    assert [x.pfad for x in server.anfragen] == [
        "/v1/models?limit=1000",
        "/v1/models?limit=1000&after_id=modell-a",
    ]
