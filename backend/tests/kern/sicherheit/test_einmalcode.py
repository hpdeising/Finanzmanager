# SPDX-License-Identifier: AGPL-3.0-or-later
"""Einmalcode für die Einrichtung des Haushalts (Fachkonzept 11.1, 11.2). Codes erfunden."""

import pytest

from app.kern.sicherheit import EinmalcodeFehltError, einmalcode_stimmt

ERWARTET = "KXRT-4M9P-ZW7Q"


@pytest.mark.parametrize(
    "eingabe",
    ["KXRT-4M9P-ZW7Q", "kxrt-4m9p-zw7q", "KXRT4M9PZW7Q", " kxrt 4m9p zw7q ", "KX-RT-4M-9P-ZW-7Q"],
)
def test_schreibweise_zaehlt_nicht(eingabe: str) -> None:
    """Gruppen, Leerzeichen und Kleinbuchstaben sind dieselbe Eingabe wie im Terminal."""
    assert einmalcode_stimmt(eingabe, ERWARTET)


@pytest.mark.parametrize(
    "eingabe",
    ["", "KXRT-4M9P-ZW7", "KXRT-4M9P-ZW7QQ", "KXRT-4M9P-ZW7R", "ÄXRT-4M9P-ZW7Q", "-- --"],
)
def test_anderer_code(eingabe: str) -> None:
    assert not einmalcode_stimmt(eingabe, ERWARTET)


@pytest.mark.parametrize("erwartet", [None, "", "   ", "ABCD-EFGH-JKL", "1234"])
def test_ohne_brauchbaren_code_bleibt_die_einrichtung_gesperrt(erwartet: str | None) -> None:
    """Fehlt der Code oder ist er kürzer als zwölf Zeichen, nimmt der Server keinen an."""
    with pytest.raises(EinmalcodeFehltError):
        einmalcode_stimmt(ERWARTET, erwartet)
