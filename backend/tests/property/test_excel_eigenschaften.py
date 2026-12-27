# SPDX-License-Identifier: AGPL-3.0-or-later
"""Eigenschaften der Zahlen und Texte aus Excel (Fachkonzept Kap. 8, 12; E-79)."""

from contextlib import suppress
from decimal import Decimal

import pytest
from hypothesis import given
from hypothesis import strategies as st

from app.kern.geld import aus_gleitkomma
from app.kern.import_.zeichensatz import wandle_zurueck
from tests.exceldatei import falsch_gelesen


@given(
    ziffern=st.integers(-(10**19), 10**19),
    geschrieben=st.integers(0, 12),
    stellen=st.sampled_from([4, 8]),
)
def test_jede_zahl_kommt_genau_so_zurueck_oder_ist_ein_fehler(
    ziffern: int, geschrieben: int, stellen: int
) -> None:
    wert = Decimal(ziffern).scaleb(-geschrieben)
    rohwert = repr(float(wert))  # So steht sie nach dem Speichern in der Datei.
    kurz = wert.normalize()
    passt = int(kurz.as_tuple().exponent) >= -stellen
    if passt and kurz.adjusted() + 1 + stellen <= 15:
        assert aus_gleitkomma(rohwert, stellen) == wert
    elif abs(wert) >= Decimal(10) ** (15 - stellen):
        with pytest.raises(ValueError, match="eindeutig"):
            aus_gleitkomma(rohwert, stellen)
    else:
        # Was hinter den möglichen Stellen steht, fällt nie still weg.
        with suppress(ValueError):
            assert abs(aus_gleitkomma(rohwert, stellen) - wert) <= abs(wert) * Decimal(2) ** -51


deutsch = st.text(st.sampled_from("abcXYZ äöüÄÖÜß€–„“éŁ,.-1"), max_size=12)


@given(st.lists(deutsch, max_size=8, unique=True), st.sampled_from(["cp1252", "mac_roman"]))
def test_falsch_gelesene_texte_kommen_genau_so_zurueck(texte: list[str], zeichensatz: str) -> None:
    falsch = [falsch_gelesen(t, zeichensatz) for t in texte]
    neu, eindeutig = wandle_zurueck(falsch)
    assert eindeutig
    assert [neu.get(t, t) for t in falsch] == texte


@given(st.lists(deutsch, max_size=8, unique=True))
def test_richtige_texte_werden_nie_veraendert(texte: list[str]) -> None:
    """Höchstens gibt es eine Meldung."""
    neu, eindeutig = wandle_zurueck(texte)
    assert not neu or not eindeutig
