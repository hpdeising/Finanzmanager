# SPDX-License-Identifier: AGPL-3.0-or-later
"""Stückzahlen und Kurse mit acht Nachkommastellen (Fachkonzept Kap. 4.5, 5.7; E-71)."""

from decimal import Decimal, localcontext

import pytest

from app.kern.geld import multipliziere, runde, runde_stueck, runde_ungefaehr, stueck_speicherbar


def test_runden_auf_acht_stellen() -> None:
    assert runde_stueck(Decimal("0.123456785")) == Decimal("0.12345679")
    assert runde_stueck(Decimal("0.333333333")) == Decimal("0.33333333")


@pytest.mark.parametrize(
    ("genau", "ungefaehr"),
    [
        ("3", "3"),
        ("3.0499", "3.0"),
        ("3.05", "3.1"),
        ("9.9499", "9.9"),
        ("9.95", "10"),
        ("10", "10"),
        ("10.04", "10"),
        ("10.4999", "10"),
        ("10.5", "11"),
        ("123456789012345678.5", "123456789012345679"),
        ("-10.5", "-11"),
    ],
)
def test_ungefaehre_zahl_fuer_die_anzeige(genau: str, ungefaehr: str) -> None:
    """Ab zehn ganz, darunter höchstens eine Nachkommastelle (E-81)."""
    with localcontext(prec=3):
        assert runde_ungefaehr(Decimal(genau)) == Decimal(ungefaehr)


@pytest.mark.parametrize(
    ("genau", "stellen", "gerundet"),
    [
        ("23.45", 1, "23.5"),
        ("-23.45", 1, "-23.5"),
        ("33.333333335", 8, "33.33333334"),
        ("44352.94", -2, "44400"),
        ("44350", -2, "44400"),
        ("44349.99", -2, "44300"),
        ("12.5", 0, "13"),
        ("-0.04", 1, "0.0"),
    ],
)
def test_auf_gewaehlte_stellen(genau: str, stellen: int, gerundet: str) -> None:
    """Kaufmännisch, ohne Exponent und ohne negative Null (E-82)."""
    with localcontext(prec=3):
        assert f"{runde(Decimal(genau), stellen)}" == gerundet


def test_genau_malnehmen_unabhaengig_vom_kontext() -> None:
    with localcontext(prec=3):
        assert multipliziere(Decimal("1234.5678"), Decimal("1000.01")) == Decimal("1234580.145678")


def test_speicherbar() -> None:
    assert stueck_speicherbar(Decimal("99999999999.12345678")) > 0
    assert stueck_speicherbar(Decimal("1.000000000")) == 1
    for wert in ("100000000000", "0.123456789", "NaN"):
        with pytest.raises(ValueError, match=r".") as fehler:
            stueck_speicherbar(Decimal(wert))
        assert "12345" not in str(fehler.value)
