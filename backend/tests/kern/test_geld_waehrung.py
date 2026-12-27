# SPDX-License-Identifier: AGPL-3.0-or-later
"""Währungen mit ihren Nachkommastellen (Fachkonzept Kap. 5.9; E-77)."""

import json
from decimal import Decimal
from pathlib import Path

import pytest

from app.kern.geld import WAEHRUNGEN, betrag_in, ist_waehrung, waehrungsname


@pytest.mark.parametrize(
    ("betrag", "waehrung"),
    [("1000", "JPY"), ("1000.0000", "JPY"), ("1.99", "USD"), ("-0.001", "KWD"), ("1.2300", "EUR")],
)
def test_passende_nachkommastellen(betrag: str, waehrung: str) -> None:
    assert betrag_in(betrag, waehrung) == Decimal(betrag)


@pytest.mark.parametrize(
    ("betrag", "waehrung", "meldung"),
    [
        ("1000.5", "JPY", "Ein Betrag in JPY (Japanischer Yen) hat keine Nachkommastellen."),
        ("7.123", "GBP", "Ein Betrag in GBP (Britisches Pfund) hat höchstens zwei"),
        ("7.1234", "KWD", "Ein Betrag in KWD (Kuwait-Dinar) hat höchstens drei"),
    ],
)
def test_zu_viele_nachkommastellen(betrag: str, waehrung: str, meldung: str) -> None:
    with pytest.raises(ValueError, match="Nachkommastellen") as fehler:
        betrag_in(betrag, waehrung)
    assert str(fehler.value).startswith(meldung)
    assert betrag not in str(fehler.value)


def test_nur_umlaufende_waehrungen() -> None:
    assert ist_waehrung("EUR")
    assert not any(ist_waehrung(w) for w in ("GBX", "GBp", "usd", "XAU", "XXX", "XTS", "CLF", ""))
    assert {stellen for _, stellen in WAEHRUNGEN.values()} == {0, 2, 3}
    assert waehrungsname("USD") == "US-Dollar (USD)"


def test_die_oberflaeche_kennt_dieselben_waehrungen() -> None:
    datei = Path(__file__).parents[3] / "frontend" / "src" / "kern" / "waehrungen.json"
    assert json.loads(datei.read_text(encoding="utf-8")) == {
        kuerzel: list(angaben) for kuerzel, angaben in WAEHRUNGEN.items()
    }
