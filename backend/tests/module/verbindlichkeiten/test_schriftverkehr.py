# SPDX-License-Identifier: AGPL-3.0-or-later
"""Schriftverkehr (Fachkonzept Kap. 4.5, E-57): Angaben, Wirkung und Suche.

Alle Angaben sind erfunden.
"""

from datetime import date, time, timedelta, timezone
from decimal import Decimal

import pytest

from app.kern.stammdaten import lade_basiszinsreihe, lade_feiertagskalender
from app.module.verbindlichkeiten.berechnung import berechne
from app.module.verbindlichkeiten.domain import (
    OHNE_WIRKUNG,
    TEXT_SCHRIFTVERKEHR,
    Aktenparameter,
    Bestandteil,
    Bestandteilart,
    EingabeUngueltigError,
    Ereignis,
    Ereignistyp,
    Schriftrichtung,
    Schriftverkehr,
    Zahlung,
    passt_zur_suche,
)
from app.module.verbindlichkeiten.fristen import fristen_aus_ereignissen
from app.module.verbindlichkeiten.status import status_berechnen

T = date
BRIEF = Schriftverkehr(
    T(2025, 3, 5), Schriftrichtung.AUSGEHEND, "Ratenzahlung angeboten.", art="Brief"
)


def test_schriftverkehr_mit_allen_angaben() -> None:
    eintrag = Schriftverkehr(
        T(2025, 3, 5),
        Schriftrichtung.EINGEHEND,
        "Rückruf erbeten.",
        art="Telefonat",
        uhrzeit=time(10, 15),
    )
    assert eintrag.ereignis == Ereignis(
        Ereignistyp.SCHRIFTVERKEHR,
        T(2025, 3, 5),
        uhrzeit=time(10, 15),
        richtung=Schriftrichtung.EINGEHEND,
        art="Telefonat",
    )


def test_art_und_uhrzeit_sind_optional() -> None:
    eintrag = Schriftverkehr(T(2025, 3, 5), Schriftrichtung.INTERN, "Notiz an mich.")
    assert eintrag.ereignis.art is None
    assert eintrag.ereignis.uhrzeit is None


@pytest.mark.parametrize("text", ["", "   ", "\n\t"])
def test_text_ist_pflicht(text: str) -> None:
    with pytest.raises(EingabeUngueltigError, match="Text des Schriftverkehrs ist leer"):
        Schriftverkehr(T(2025, 3, 5), Schriftrichtung.AUSGEHEND, text)


def test_text_hat_hoechstens_10000_zeichen() -> None:
    assert TEXT_SCHRIFTVERKEHR == 10_000
    Schriftverkehr(T(2025, 3, 5), Schriftrichtung.AUSGEHEND, "ä" * 10_000)
    with pytest.raises(EingabeUngueltigError, match=r"höchstens 10\.000 Zeichen"):
        Schriftverkehr(T(2025, 3, 5), Schriftrichtung.AUSGEHEND, "ä" * 10_001)


@pytest.mark.parametrize("art", ["", " Brief", "Brief\nE-Mail", "x" * 301])
def test_art_ist_eine_zeile_bis_300_zeichen(art: str) -> None:
    with pytest.raises(EingabeUngueltigError, match=r"^art"):
        Schriftverkehr(T(2025, 3, 5), Schriftrichtung.AUSGEHEND, "Text", art=art)


@pytest.mark.parametrize(
    "uhrzeit",
    [time(10, 15, 30), time(10, 15, 0, 1), time(10, 15, tzinfo=timezone(timedelta(hours=1)))],
)
def test_uhrzeit_auf_die_minute_ohne_zeitzone(uhrzeit: time) -> None:
    with pytest.raises(EingabeUngueltigError, match="Uhrzeit"):
        Schriftverkehr(T(2025, 3, 5), Schriftrichtung.AUSGEHEND, "Text", uhrzeit=uhrzeit)


def test_uhrzeit_gibt_es_bei_jedem_ereignis() -> None:
    """Kap. 4.5: optional die Uhrzeit; sie ordnet nur die Chronik."""
    assert Ereignis(Ereignistyp.ANERKENNTNIS, T(2025, 3, 5), uhrzeit=time(9, 0)).uhrzeit == time(
        9, 0
    )


@pytest.mark.parametrize(
    "angaben",
    [{"richtung": Schriftrichtung.EINGEHEND}, {"art": "Brief"}],
)
def test_richtung_und_art_nur_bei_schriftverkehr(angaben: dict[str, object]) -> None:
    with pytest.raises(EingabeUngueltigError, match="nur bei schriftverkehr"):
        Ereignis(Ereignistyp.ANERKENNTNIS, T(2025, 3, 5), **angaben)  # type: ignore[arg-type]


def test_schriftverkehr_wirkt_auf_nichts() -> None:
    """E-57: nicht auf Fristen, Status, Merkmale und Anrechnung; er ist kein Anerkenntnis."""
    assert frozenset({Ereignistyp.SCHRIFTVERKEHR}) == OHNE_WIRKUNG
    kalender = lade_feiertagskalender()
    mahnbescheid = Ereignis(Ereignistyp.ZUSTELLUNG_MAHNBESCHEID, T(2025, 3, 3))
    ohne = fristen_aus_ereignissen([mahnbescheid], kalender, "BY")
    mit = fristen_aus_ereignissen([mahnbescheid, BRIEF.ereignis], kalender, "BY")
    assert mit == ohne
    ergebnis = berechne(
        Aktenparameter(),
        [Bestandteil("hauptforderung", Bestandteilart.HAUPTFORDERUNG, Decimal("500.00"))],
        [Zahlung(T(2025, 2, 1), Decimal("100.00"))],
        T(2025, 6, 30),
        lade_basiszinsreihe(),
    )
    assert status_berechnen(
        [mahnbescheid, BRIEF.ereignis], T(2025, 6, 30), ergebnis
    ) == status_berechnen([mahnbescheid], T(2025, 6, 30), ergebnis)


@pytest.mark.parametrize(
    ("suche", "passt"),
    [
        ("", True),
        ("raten", True),
        ("RATENZAHLUNG", True),
        ("brief raten", True),
        ("angeboten brief", True),
        ("Vergleich", False),
        ("raten vergleich", False),
    ],
)
def test_suche_ohne_gross_und_kleinschreibung_jedes_wort(suche: str, passt: bool) -> None:
    assert passt_zur_suche(suche, BRIEF.text, BRIEF.art) is passt


def test_suche_ohne_felder_passt_nur_leer() -> None:
    assert passt_zur_suche("", None) is True
    assert passt_zur_suche("brief", None) is False
