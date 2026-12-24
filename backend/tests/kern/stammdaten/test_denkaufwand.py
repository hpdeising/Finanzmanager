# SPDX-License-Identifier: AGPL-3.0-or-later
"""Stufen des Denkaufwands laden (Fachkonzept Kap. 7, 11.1; E-66). Die Beispiele sind erfunden."""

from datetime import date
from typing import Any

import pytest

from app.kern.stammdaten import Denkaufwand, StammdatenUngueltigError


def _daten(**eintrag: Any) -> dict[str, Any]:
    return {
        "quelle": "Beispiel",
        "geprueft_von": "Test",
        "stand": date(2026, 12, 24),
        "eintraege": [
            {
                "anbieter": "openai",
                "modelle": ["modell-a", "modell-a-2026"],
                "stufen": ["none", "low"],
                "standard": "low",
                "quelle": "https://doku.example/modell-a",
                "geprueft_am": date(2026, 12, 24),
                **eintrag,
            }
        ],
    }


def test_stufen_je_anbieter_und_modell() -> None:
    bekannt = Denkaufwand.aus_daten(_daten())
    stufen = bekannt.stufen("openai", "modell-a-2026")
    assert stufen is not None
    assert (stufen.stufen, stufen.standard) == (("none", "low"), "low")


def test_unbekanntes_modell_ist_kein_fehler() -> None:
    bekannt = Denkaufwand.aus_daten(_daten())
    assert bekannt.stufen("openai", "modell-b") is None
    assert bekannt.stufen("google", "modell-a") is None


@pytest.mark.parametrize(
    "eintrag",
    [
        {"standard": "max"},
        {"stufen": ["low", "low"]},
        {"stufen": []},
        {"stufen": [None]},
        {"modelle": ["modell-a", "modell-a"]},
        {"quelle": ""},
        {"geprueft_am": "gestern"},
        {"preis": "1"},
    ],
)
def test_kaputte_datei(eintrag: dict[str, Any]) -> None:
    with pytest.raises(StammdatenUngueltigError):
        Denkaufwand.aus_daten(_daten(**eintrag))
