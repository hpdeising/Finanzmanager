# SPDX-License-Identifier: AGPL-3.0-or-later
"""Adapter für Chat Completions: Google, Mistral, andere (Fachkonzept 11.1, E-66).

Alle Antworten sind erfunden, in den Formen, die die Anbieter dokumentieren.
"""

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
    Antwort,
    Server,
    als_json,
    als_strom,
    frage,
    liste,
    ziel,
)

FERTIG = "data: [DONE]\n\n"


def _stueck(ende: str | None = None, **stueck: Any) -> dict[str, Any]:
    return {"choices": [{"index": 0, "delta": stueck, "finish_reason": ende}]}


def _aufruf(index: int, name: str | None, argumente: Any, **angaben: Any) -> dict[str, Any]:
    funktion = {"arguments": argumente} | ({} if name is None else {"name": name})
    return {"index": index, "function": funktion, **angaben}


def test_text_mit_verbrauch(server: Server) -> None:
    verbrauch: dict[str, Any] = {
        "choices": [],
        "usage": {"prompt_tokens": 30, "completion_tokens": 5},
    }
    server.antwortet(
        als_strom(
            [
                _stueck(role="assistant", content=""),
                _stueck(content="Guten "),
                _stueck(content="Tag."),
                _stueck("stop"),
                verbrauch,
            ],
            ende=FERTIG,
        )
    )
    text, schluss = frage(ziel(server, denkaufwand="high"))
    assert (text, schluss.grund) == ("Guten Tag.", Grund.FERTIG)
    assert (schluss.eingabe_token, schluss.ausgabe_token) == (30, 5)
    (anfrage,) = server.anfragen
    assert anfrage.pfad == "/v1/chat/completions"
    assert anfrage.kopf["authorization"] == f"Bearer {SCHLUESSEL}"
    assert anfrage.koerper == {
        "model": "modell-x",
        "messages": [
            {"role": "system", "content": "Anweisung"},
            {"role": "user", "content": "Frage"},
        ],
        "stream": True,
        "stream_options": {"include_usage": True},
        "reasoning_effort": "high",
        "tools": [
            {
                "type": "function",
                "function": {
                    "name": "akte",
                    "description": "Liest die Akte.",
                    "parameters": {"type": "object", "properties": {}},
                },
            }
        ],
    }


def test_ohne_schluessel_kein_kopf(server: Server) -> None:
    server.antwortet(als_strom([_stueck("stop", content="Hallo")]))
    _, schluss = frage(ziel(server, schluessel=None))
    assert "authorization" not in server.anfragen[0].kopf
    assert (schluss.eingabe_token, schluss.ausgabe_token) == (None, None)


def test_werkzeugaufruf_in_stuecken(server: Server) -> None:
    server.antwortet(
        als_strom(
            [
                _stueck(content="Ich sehe nach."),
                _stueck(tool_calls=[_aufruf(0, "akte", "", id="c1", type="function")]),
                _stueck(tool_calls=[_aufruf(0, None, '{"stich')]),
                _stueck(tool_calls=[_aufruf(0, None, 'tag": "2026-12-24"}')]),
                _stueck(tool_calls=[_aufruf(1, "chronik", "", id="c2")]),
                _stueck("tool_calls"),
            ],
            ende=FERTIG,
        ),
        als_strom([_stueck("stop", content="Fertig.")]),
    )
    ziel_ = ziel(server)
    text, schluss = frage(ziel_)
    assert (text, schluss.grund) == ("Ich sehe nach.", Grund.WERKZEUGE)
    assert [(a.kennung, a.name, a.argumente) for a in schluss.aufrufe] == [
        ("c1", "akte", {"stichtag": "2026-12-24"}),
        ("c2", "chronik", {}),
    ]
    ergebnisse = Ergebnisse(
        (Werkzeugergebnis("c1", "akte", "A"), Werkzeugergebnis("c2", "chronik", "B"))
    )
    frage(ziel_, [PersonText("a"), ModellText("b"), PersonText("c"), schluss.schritt, ergebnisse])
    assert server.anfragen[1].koerper["messages"][4:] == [
        {
            "role": "assistant",
            "content": "Ich sehe nach.",
            "tool_calls": [
                {
                    "id": "c1",
                    "type": "function",
                    "function": {"name": "akte", "arguments": '{"stichtag": "2026-12-24"}'},
                },
                {
                    "id": "c2",
                    "type": "function",
                    "function": {"name": "chronik", "arguments": "{}"},
                },
            ],
        },
        {"role": "tool", "tool_call_id": "c1", "content": "A"},
        {"role": "tool", "tool_call_id": "c2", "content": "B"},
    ]


def test_signatur_von_google_geht_unveraendert_zurueck(server: Server) -> None:
    """Ohne sie lehnt der Anbieter den nächsten Schritt ab. Zwei vollständige Aufrufe mit
    demselben Index bleiben zwei Aufrufe, und „stop“ beendet die Werkzeugschleife nicht."""
    signatur = {"google": {"thought_signature": "sig=="}}
    server.antwortet(
        als_strom(
            [
                _stueck(
                    "stop",
                    tool_calls=[
                        _aufruf(0, "akte", "{}", id="c1", extra_content=signatur),
                        _aufruf(0, "chronik", "{}", id="c2"),
                    ],
                )
            ]
        )
    )
    _, schluss = frage(ziel(server, "google"))
    assert schluss.grund is Grund.WERKZEUGE
    assert [a.name for a in schluss.aufrufe] == ["akte", "chronik"]
    (nachricht,) = schluss.schritt.teile
    assert nachricht["tool_calls"][0]["extra_content"] == signatur
    assert "extra_content" not in nachricht["tool_calls"][1]


def test_mistral_mit_denkteilen(server: Server) -> None:
    """Text als Liste aus Denk- und Textteilen; Argumente dürfen ein Objekt sein. Felder, die
    der Anbieter nicht dokumentiert, sendet der Adapter nicht."""

    def denke(text: str, **angaben: Any) -> dict[str, Any]:
        return {"type": "thinking", "thinking": [{"type": "text", "text": text}], **angaben}

    server.antwortet(
        als_strom(
            [
                _stueck(content=[denke("still ")]),
                _stueck(content=[denke("gedacht", closed=True)]),
                _stueck(content=[{"type": "text", "text": "Ich "}]),
                _stueck(content="sehe nach."),
                _stueck("tool_calls", tool_calls=[_aufruf(0, "akte", {"a": 1}, id="D681PevKs")]),
            ],
            ende=FERTIG,
        ),
        als_strom([_stueck("stop", content="Fertig.")]),
    )
    ziel_ = ziel(server, "mistral")
    text, schluss = frage(ziel_)
    assert text == "Ich sehe nach."
    assert schluss.aufrufe[0].argumente == {"a": 1}
    (nachricht,) = schluss.schritt.teile
    assert nachricht["content"] == [
        {
            "type": "thinking",
            "thinking": [{"type": "text", "text": "still gedacht"}],
            "closed": True,
        },
        {"type": "text", "text": "Ich sehe nach."},
    ]
    ergebnis = Ergebnisse((Werkzeugergebnis("D681PevKs", "akte", "A"),))
    frage(ziel_, [PersonText("a"), schluss.schritt, ergebnis])
    assert all("stream_options" not in a.koerper for a in server.anfragen)
    assert server.anfragen[1].koerper["messages"][-1]["name"] == "akte"


def test_denktext_anderer_anbieter_bleibt_unsichtbar_und_geht_zurueck(server: Server) -> None:
    server.antwortet(
        als_strom([_stueck(reasoning="still "), _stueck("stop", reasoning="gedacht", content="Ja")])
    )
    text, schluss = frage(ziel(server))
    assert text == "Ja"
    assert schluss.schritt.teile[0]["reasoning"] == "still gedacht"


def test_kaputte_argumente_brechen_nichts_ab(server: Server) -> None:
    server.antwortet(als_strom([_stueck("stop", tool_calls=[_aufruf(0, "akte", "kein JSON")])]))
    _, schluss = frage(ziel(server))
    assert schluss.aufrufe[0].argumente is None
    assert schluss.aufrufe[0].kennung  # auch ohne ID des Anbieters
    assert schluss.schritt.teile[0]["tool_calls"][0]["function"]["arguments"] == "{}"


@pytest.mark.parametrize(
    ("ende", "erwartet"),
    [
        ("length", Grund.LAENGE),
        ("model_length", Grund.LAENGE),
        ("content_filter", Grund.VERWEIGERT),
    ],
)
def test_gruende(server: Server, ende: str, erwartet: Grund) -> None:
    server.antwortet(als_strom([_stueck(ende, content="…")]))
    assert frage(ziel(server))[1].grund is erwartet


@pytest.mark.parametrize(
    ("anbieter", "status", "inhalt", "erwartet"),
    [
        ("mistral", 401, {"detail": "Invalid API Key"}, Fehlerart.SCHLUESSEL),
        ("mistral", 402, {"code": "2300"}, Fehlerart.GUTHABEN),
        ("mistral", 400, {"code": "1500", "message": "Invalid model: x"}, Fehlerart.MODELL),
        ("mistral", 400, {"code": "3051", "message": "reasoning_effort"}, Fehlerart.DENKAUFWAND),
        ("mistral", 429, {"code": "1300"}, Fehlerart.GUTHABEN),
        ("mistral", 429, {"code": "3505"}, Fehlerart.UEBERLASTET),
        ("google", 403, [{"error": {"status": "PERMISSION_DENIED", "message": "API key …"}}], Fehlerart.SCHLUESSEL),  # noqa: E501
        ("google", 429, [{"error": {"status": "RESOURCE_EXHAUSTED"}}], Fehlerart.GUTHABEN),
        ("anderer", 404, {"error": {"message": "model 'x' not found"}}, Fehlerart.MODELL),
        ("anderer", 400, {"error": {"message": "x does not support tools"}}, Fehlerart.WERKZEUGE),
        ("anderer", 404, {"detail": "Not Found"}, Fehlerart.KEIN_DIENST),
        ("anderer", 500, {}, Fehlerart.UEBERLASTET),
    ],
)  # fmt: skip
def test_fehler_in_eigenen_worten(
    server: Server, anbieter: Any, status: int, inhalt: object, erwartet: Fehlerart
) -> None:
    server.antwortet(als_json(inhalt, status))
    with pytest.raises(AnbieterError) as fehler:
        frage(ziel(server, anbieter))
    assert fehler.value.art is erwartet


def test_fehler_im_datenstrom(server: Server) -> None:
    server.antwortet(als_strom([_stueck(content="Halb"), {"error": {"message": "overloaded"}}]))
    with pytest.raises(AnbieterError) as fehler:
        frage(ziel(server))
    assert fehler.value.art is Fehlerart.UEBERLASTET


@pytest.mark.parametrize(
    "antwort",
    [
        als_strom([_stueck(content="Halb")]),
        Antwort(["<html>Willkommen</html>"], kopf={"Content-Type": "text/html"}),
        Antwort(["data: kein JSON\n\n"]),
    ],
)
def test_keine_ganze_antwort_ist_kein_erfolg(server: Server, antwort: Antwort) -> None:
    server.antwortet(antwort)
    with pytest.raises(AnbieterError) as fehler:
        frage(ziel(server))
    assert fehler.value.art is Fehlerart.ANTWORT


def test_modelle_von_google_ohne_vorsatz(server: Server) -> None:
    server.antwortet(als_json({"data": [{"id": "models/modell-b"}, {"id": "models/modell-a"}]}))
    assert [m.kennung for m in liste(ziel(server, "google"))] == ["modell-a", "modell-b"]


def test_modelle_von_mistral_nur_mit_gespraech_und_werkzeugen(server: Server) -> None:
    def eintrag(name: str, *, chat: bool, werkzeuge: bool, denkt: bool) -> dict[str, Any]:
        return {
            "id": name,
            "capabilities": {
                "completion_chat": chat,
                "function_calling": werkzeuge,
                "reasoning": denkt,
            },
        }

    server.antwortet(
        als_json(
            {
                "data": [
                    eintrag("a", chat=True, werkzeuge=True, denkt=True),
                    eintrag("b", chat=True, werkzeuge=True, denkt=False),
                    eintrag("c", chat=False, werkzeuge=False, denkt=False),
                    eintrag("d", chat=True, werkzeuge=False, denkt=False),
                ]
            }
        )
    )
    modelle = liste(ziel(server, "mistral"))
    assert [(m.kennung, m.stufen) for m in modelle] == [("a", None), ("b", ())]


def test_modellliste_die_keine_ist(server: Server) -> None:
    server.antwortet(Antwort(["<html>"], kopf={"Content-Type": "text/html"}))
    with pytest.raises(AnbieterError) as fehler:
        liste(ziel(server))
    assert fehler.value.art is Fehlerart.KEIN_DIENST
