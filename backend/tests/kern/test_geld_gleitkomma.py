# SPDX-License-Identifier: AGPL-3.0-or-later
"""Zahlen, die eine Tabellenkalkulation als Gleitkommazahl gespeichert hat (Fachkonzept Kap. 8,
E-79)."""

from decimal import Decimal

import pytest

from app.kern.geld import aus_gleitkomma


@pytest.mark.parametrize(
    ("rohwert", "stellen", "wert"),
    [
        ("12.5", 4, "12.5"),
        ("-150", 4, "-150"),
        ("0.30000000000000004", 8, "0.3"),
        ("1.0049999999999999", 4, "1.005"),
        ("1.2345678000000001", 8, "1.2345678"),
        ("9999999.12345678", 8, "9999999.12345678"),
        ("99999999999.123398", 4, "99999999999.1234"),
        ("1E-8", 8, "0.00000001"),
        ("1.5E3", 4, "1500"),
        ("0", 4, "0"),
        ("-0", 4, "0"),
    ],
)
def test_eindeutiger_wert(rohwert: str, stellen: int, wert: str) -> None:
    ergebnis = aus_gleitkomma(rohwert, stellen)
    assert ergebnis == Decimal(wert)
    assert str(ergebnis) == wert.replace("0.00000001", "1E-8")


@pytest.mark.parametrize(
    ("rohwert", "stellen"),
    [
        ("1.123456789", 8),  # mehr Stellen, als die Spalte aufnimmt
        ("0.12345", 4),
        ("10000000.5", 8),  # die achte Nachkommastelle wäre die sechzehnte
        ("123456789012.5", 4),
        ("16561025466.63792", 4),  # sechzehn geltende Stellen
        ("1E300", 4),
        ("1E-300", 8),
        ("", 4),
        ("NaN", 4),
        ("Infinity", 4),
        ("1,5", 4),
        (" 1", 4),
        ("1E9999999999", 4),
        ("1" * 400, 4),
    ],
)
def test_ohne_eindeutigen_wert_gibt_es_keine_zahl(rohwert: str, stellen: int) -> None:
    with pytest.raises(ValueError, match="eindeutig"):
        aus_gleitkomma(rohwert, stellen)
