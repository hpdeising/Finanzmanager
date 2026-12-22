# SPDX-License-Identifier: AGPL-3.0-or-later
"""Beträge in deutscher Schreibweise für Schreiben (Fachkonzept Kap. 9).

Formatiert wird ohne Rundung: Ein Betrag mit mehr als zwei Nachkommastellen ist ein Fehler.
"""

from decimal import Decimal

import pytest

from app.kern.geld import als_euro_text


@pytest.mark.parametrize(
    ("wert", "erwartet"),
    [
        ("0", "0,00 €"),
        ("5", "5,00 €"),
        ("125.3", "125,30 €"),
        ("1234.56", "1.234,56 €"),
        ("1234567.00", "1.234.567,00 €"),
        ("150.0000", "150,00 €"),
        ("-1000", "-1.000,00 €"),
    ],
)
def test_deutsche_schreibweise(wert: str, erwartet: str) -> None:
    assert als_euro_text(Decimal(wert)) == erwartet.replace(" €", "\u00a0€")


@pytest.mark.parametrize("wert", ["0.001", "12.345"])
def test_mehr_als_zwei_nachkommastellen(wert: str) -> None:
    with pytest.raises(ValueError, match="Nachkommastellen"):
        als_euro_text(Decimal(wert))


def test_nicht_endlich() -> None:
    with pytest.raises(ValueError, match="endlich"):
        als_euro_text(Decimal("NaN"))
