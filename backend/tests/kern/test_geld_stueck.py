# SPDX-License-Identifier: AGPL-3.0-or-later
"""Stückzahlen und Kurse mit acht Nachkommastellen (Fachkonzept Kap. 4.5, 5.7; E-71)."""

from decimal import Decimal, localcontext

import pytest

from app.kern.geld import multipliziere, runde_stueck, stueck_speicherbar


def test_runden_auf_acht_stellen() -> None:
    assert runde_stueck(Decimal("0.123456785")) == Decimal("0.12345679")
    assert runde_stueck(Decimal("0.333333333")) == Decimal("0.33333333")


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
