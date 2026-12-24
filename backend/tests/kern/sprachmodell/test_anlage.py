# SPDX-License-Identifier: AGPL-3.0-or-later
"""Freigegebene Scans und Fotos an die Anbieter (Fachkonzept 11.1, E-67), in den Formen, die die
Anbieter dokumentieren. Der Inhalt ist erfunden."""

import json
from base64 import b64encode
from typing import Any

import pytest

from app.kern.sprachmodell import Anbieter, AnbieterError, Anlage, Fehlerart, PersonText
from app.kern.sprachmodell.deutung import deute
from app.kern.sprachmodell.gespraech import Medientyp
from tests.kern.sprachmodell.anbieter import Server, als_json, frage, ziel

DATEN = b"erfundener Scan"
B64 = b64encode(DATEN).decode()


def gesendet(server: Server, anbieter: Anbieter, medientyp: Medientyp) -> Any:
    """Inhalt der Nachricht, wie er beim Anbieter ankommt; die Antwort ist hier gleichgültig."""
    server.antwortet(als_json({"error": {"message": "egal"}}, 500))
    with pytest.raises(AnbieterError):
        frage(ziel(server, anbieter), [PersonText("Lies das.", Anlage(medientyp, DATEN))])
    koerper = server.anfragen[-1].koerper
    (nachricht,) = [n for n in koerper.get("messages", koerper.get("input")) if n["role"] == "user"]
    return nachricht["content"]


def test_anthropic(server: Server) -> None:
    arten: dict[Medientyp, str] = {"application/pdf": "document", "image/png": "image"}
    for medientyp, art in arten.items():
        assert gesendet(server, "anthropic", medientyp) == [
            {"type": art, "source": {"type": "base64", "media_type": medientyp, "data": B64}},
            {"type": "text", "text": "Lies das."},
        ]


def test_openai(server: Server) -> None:
    text = {"type": "input_text", "text": "Lies das."}
    assert gesendet(server, "openai", "application/pdf") == [
        {
            "type": "input_file",
            "filename": "dokument.pdf",
            "file_data": f"data:application/pdf;base64,{B64}",
        },
        text,
    ]
    assert gesendet(server, "openai", "image/jpeg") == [
        {"type": "input_image", "image_url": f"data:image/jpeg;base64,{B64}"},
        text,
    ]


@pytest.mark.parametrize("anbieter", ["google", "mistral", "anderer"])
def test_bild_ueber_chat_completions(server: Server, anbieter: Anbieter) -> None:
    assert gesendet(server, anbieter, "image/jpeg") == [
        {"type": "image_url", "image_url": {"url": f"data:image/jpeg;base64,{B64}"}},
        {"type": "text", "text": "Lies das."},
    ]


def test_pdf_nur_an_mistral(server: Server) -> None:
    assert gesendet(server, "mistral", "application/pdf")[0] == {
        "type": "document_url",
        "document_url": f"data:application/pdf;base64,{B64}",
    }


@pytest.mark.parametrize("anbieter", ["google", "anderer"])
def test_pdf_an_andere_wird_nicht_gesendet(server: Server, anbieter: Anbieter) -> None:
    beitrag = PersonText("Lies das.", Anlage("application/pdf", DATEN))
    with pytest.raises(AnbieterError) as fehler:
        frage(ziel(server, anbieter), [beitrag])
    assert fehler.value.art is Fehlerart.PDF
    assert server.anfragen == []


@pytest.mark.parametrize(
    "meldung",
    [
        "this model does not support image input",
        "Image input is not enabled for this model",
        "messages.0.content.0: document_url is not supported",
        "This model is missing data required for image input",
    ],
)
def test_modell_ohne_bilder(meldung: str) -> None:
    assert deute(400, json.dumps({"error": {"message": meldung}})).art is Fehlerart.BILD


def test_anlage_zeigt_ihren_inhalt_nicht() -> None:
    assert "Scan" not in repr(PersonText("x", Anlage("image/png", DATEN)))
