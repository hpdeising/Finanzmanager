# SPDX-License-Identifier: AGPL-3.0-or-later
"""Stand eines Schriftstücks an seiner Zuordnung (Fachkonzept Kap. 4.5, E-60)."""

from datetime import date

import pytest

from app.module.verbindlichkeiten.domain import (
    BEZEICHNUNG_LAENGE,
    EingabeUngueltigError,
    Schriftstueck,
)


def test_alles_ist_freiwillig() -> None:
    leer = Schriftstueck()
    assert leer.bezeichnung is None
    assert leer.datum_schreiben is None
    assert leer.versendet_am is None
    assert leer.gegenstandslos is False


@pytest.mark.parametrize("eingabe", ["", "   ", "\n\t "])
def test_bezeichnung_nur_aus_leerraum_ist_keine(eingabe: str) -> None:
    assert Schriftstueck(bezeichnung=eingabe).bezeichnung is None


def test_bezeichnung_ohne_rand_mit_zeilen() -> None:
    angaben = Schriftstueck(bezeichnung="  Antwort auf das Ratenangebot\nzweite Seite fehlt \n")
    assert angaben.bezeichnung == "Antwort auf das Ratenangebot\nzweite Seite fehlt"


def test_bezeichnung_bis_zur_grenze() -> None:
    assert BEZEICHNUNG_LAENGE == 2_000
    assert Schriftstueck(bezeichnung="ä" * 2_000).bezeichnung == "ä" * 2_000
    with pytest.raises(EingabeUngueltigError, match=r"höchstens 2\.000 Zeichen"):
        Schriftstueck(bezeichnung="ä" * 2_001)


def test_meldung_nennt_den_wert_nicht() -> None:
    with pytest.raises(EingabeUngueltigError) as fehler:
        Schriftstueck(bezeichnung="Geheim" + "x" * 2_000)
    assert "Geheim" not in str(fehler.value)


def test_daten_werden_nicht_gegeneinander_geprueft() -> None:
    """Versendet vor dem Datum des Schreibens: Das Programm kennt keine Regel dagegen."""
    angaben = Schriftstueck(
        datum_schreiben=date(2026, 11, 20), versendet_am=date(2026, 11, 2), gegenstandslos=True
    )
    assert angaben.versendet_am == date(2026, 11, 2)
    assert angaben.gegenstandslos is True
