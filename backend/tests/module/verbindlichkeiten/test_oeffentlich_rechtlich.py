# SPDX-License-Identifier: AGPL-3.0-or-later
"""Öffentlich-rechtliche Forderungen (Fachkonzept Kap. 5.4, 5.5; E-59, P-26)."""

import pytest

from app.module.verbindlichkeiten.domain import (
    HINWEIS_OEFFENTLICH_RECHTLICH,
    OeffentlichRechtlich,
    fristen_berechnen,
)


def test_p26_voreinstellung_keine_fristen_und_keine_verjaehrung() -> None:
    """Bis zur Klärung: nur Kennzeichen und Hinweis (P-26)."""
    assert fristen_berechnen(oeffentlich_rechtlich=True) is False


def test_jede_andere_akte_rechnet_fristen() -> None:
    assert fristen_berechnen(oeffentlich_rechtlich=False) is True


@pytest.mark.parametrize(
    ("einstellung", "erwartet"),
    [(OeffentlichRechtlich.NUR_HINWEIS, False), (OeffentlichRechtlich.WIE_JEDE_AKTE, True)],
)
def test_p26_einstellbar(einstellung: OeffentlichRechtlich, erwartet: bool) -> None:
    assert fristen_berechnen(oeffentlich_rechtlich=True, p26=einstellung) is erwartet


def test_hinweis_nennt_verjaehrung_rechtsbehelfsfristen_und_wiedervorlage() -> None:
    assert HINWEIS_OEFFENTLICH_RECHTLICH == (
        "Für öffentlich-rechtliche Forderungen berechnet der Finanzmanager weder Verjährung noch"
        " Rechtsbehelfsfristen. Trag Fristen als Wiedervorlage ein."
    )
