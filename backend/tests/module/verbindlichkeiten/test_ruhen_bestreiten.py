# SPDX-License-Identifier: AGPL-3.0-or-later
"""Ruhen und Bestreiten mit Umfang (Fachkonzept Kap. 4.5, 6; E-57).

``akte_ruht`` und ``akte_wieder_aufgenommen`` setzen und beenden das Merkmal ``ruhend``;
Fristen und Verjährung laufen weiter. ``forderung_bestritten`` hat einen Umfang und bei
``teilweise`` optional einen Betrag; beides ist Angabe, keine Rechengröße. Alle Angaben sind
erfunden.
"""

from dataclasses import replace
from datetime import date
from decimal import Decimal

import pytest

from app.kern.stammdaten import lade_basiszinsreihe, lade_feiertagskalender
from app.module.verbindlichkeiten.berechnung import Ergebnis, berechne
from app.module.verbindlichkeiten.domain import (
    Aktenparameter,
    Bestandteil,
    Bestandteilart,
    Bestreitensumfang,
    EingabeUngueltigError,
    Ereignis,
    Ereignistyp,
    Zahlung,
)
from app.module.verbindlichkeiten.fristen import fristen_aus_ereignissen
from app.module.verbindlichkeiten.status import Merkmal, laufendes_bestreiten, status_berechnen
from app.module.verbindlichkeiten.verjaehrung import verjaehrung_berechnen

T = date
D = Decimal
E = Ereignistyp
U = Bestreitensumfang
STICHTAG = T(2026, 6, 30)
HF = Bestandteil(
    "hauptforderung", Bestandteilart.HAUPTFORDERUNG, D("800.00"), faellig_am=T(2022, 4, 1)
)
MAHNBESCHEID = Ereignis(E.ZUSTELLUNG_MAHNBESCHEID, T(2026, 3, 2))
KALENDER = lade_feiertagskalender()


def ergebnis(stichtag: date = STICHTAG) -> Ergebnis:
    return berechne(
        Aktenparameter(),
        [HF],
        [Zahlung(T(2025, 2, 3), D("100.00"))],
        stichtag,
        lade_basiszinsreihe(),
    )


def merkmale(ereignisse: list[Ereignis], stichtag: date = STICHTAG) -> frozenset[Merkmal]:
    return status_berechnen(ereignisse, stichtag, ergebnis(stichtag)).merkmale


def folge(*typen: Ereignistyp) -> list[Ereignis]:
    return [Ereignis(typ, T(2025, 1, 1 + i)) for i, typ in enumerate(typen)]


# --- Ruhen -------------------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("typen", "ruhend"),
    [
        ((), False),
        ((E.AKTE_RUHT,), True),
        ((E.AKTE_RUHT, E.AKTE_WIEDER_AUFGENOMMEN), False),
        ((E.AKTE_RUHT, E.AKTE_WIEDER_AUFGENOMMEN, E.AKTE_RUHT), True),
        ((E.AKTE_WIEDER_AUFGENOMMEN,), False),
    ],
)
def test_ruhend_folgt_dem_letzten_der_beiden(typen: tuple[Ereignistyp, ...], ruhend: bool) -> None:
    """Kap. 6: maßgeblich ist das letzte von ``akte_ruht`` und ``akte_wieder_aufgenommen``."""
    assert (Merkmal.RUHEND in merkmale(folge(*typen))) is ruhend


def test_ruhend_erst_ab_dem_tag_des_ereignisses() -> None:
    ruht = [Ereignis(E.AKTE_RUHT, T(2026, 7, 1))]
    assert Merkmal.RUHEND not in merkmale(ruht, T(2026, 6, 30))
    assert Merkmal.RUHEND in merkmale(ruht, T(2026, 7, 1))


def test_ruhen_aendert_status_aufgaben_und_hinweise_nicht() -> None:
    """E-57: Die Akte ruht, Warnungen bleiben; nur das Merkmal kommt dazu."""
    ruht = Ereignis(E.AKTE_RUHT, T(2026, 4, 1))
    ohne = status_berechnen([MAHNBESCHEID], STICHTAG, ergebnis())
    mit = status_berechnen([MAHNBESCHEID, ruht], STICHTAG, ergebnis())
    assert mit == replace(ohne, merkmale=ohne.merkmale | {Merkmal.RUHEND})


def test_ruhen_laesst_fristen_weiterlaufen() -> None:
    """E-57: Fristen laufen weiter."""
    ruht = Ereignis(E.AKTE_RUHT, T(2026, 3, 3))
    wieder = Ereignis(E.AKTE_WIEDER_AUFGENOMMEN, T(2026, 3, 20))
    ohne = fristen_aus_ereignissen([MAHNBESCHEID], KALENDER, "BY")
    assert fristen_aus_ereignissen([MAHNBESCHEID, ruht], KALENDER, "BY") == ohne
    assert fristen_aus_ereignissen([MAHNBESCHEID, ruht, wieder], KALENDER, "BY") == ohne


def test_ruhen_laesst_verjaehrung_weiterlaufen() -> None:
    """E-57: Verjährung läuft weiter; Ruhen ist weder Hemmung noch Neubeginn."""
    ruht = Ereignis(E.AKTE_RUHT, T(2023, 6, 1))
    ohne = verjaehrung_berechnen([HF], [], STICHTAG, KALENDER, "BY")
    mit = verjaehrung_berechnen([HF], [ruht], STICHTAG, KALENDER, "BY")
    assert mit == ohne


# --- Bestreiten mit Umfang ---------------------------------------------------------------------


def test_bestreiten_ganz() -> None:
    ereignis = Ereignis(E.FORDERUNG_BESTRITTEN, T(2025, 5, 5), umfang=U.GANZ)
    assert ereignis.umfang is U.GANZ
    assert ereignis.bestritten_betrag is None


def test_bestreiten_teilweise_mit_und_ohne_betrag() -> None:
    mit = Ereignis(
        E.FORDERUNG_BESTRITTEN, T(2025, 5, 5), umfang=U.TEILWEISE, bestritten_betrag=D("200.00")
    )
    assert mit.bestritten_betrag == D("200.00")
    ohne = Ereignis(E.FORDERUNG_BESTRITTEN, T(2025, 5, 5), umfang=U.TEILWEISE)
    assert ohne.bestritten_betrag is None


def test_bestreiten_ohne_umfang_bleibt_lesbar() -> None:
    """Ereignisse aus der Zeit vor E-57 haben keinen Umfang; sie bleiben gültig."""
    assert Ereignis(E.FORDERUNG_BESTRITTEN, T(2024, 1, 1)).umfang is None


@pytest.mark.parametrize("typ", [E.AKTE_RUHT, E.AKTE_WIEDER_AUFGENOMMEN])
def test_ruhen_und_wiederaufnahme_brauchen_ein_datum(typ: Ereignistyp) -> None:
    """Ohne Datum zählte das Ereignis für das Merkmal nie (Kap. 6, E-57)."""
    with pytest.raises(EingabeUngueltigError, match="brauchen ein Datum"):
        Ereignis(typ, None)


@pytest.mark.parametrize("typ", [E.BESTREITEN_BEENDET, E.ANERKENNTNIS, E.AKTE_RUHT])
def test_umfang_nur_bei_forderung_bestritten(typ: Ereignistyp) -> None:
    with pytest.raises(EingabeUngueltigError, match="umfang gibt es nur bei forderung_bestritten"):
        Ereignis(typ, T(2025, 5, 5), umfang=U.GANZ)


@pytest.mark.parametrize("umfang", [None, U.GANZ])
def test_betrag_nur_bei_teilweise(umfang: Bestreitensumfang | None) -> None:
    with pytest.raises(EingabeUngueltigError, match="nur bei umfang teilweise"):
        Ereignis(E.FORDERUNG_BESTRITTEN, T(2025, 5, 5), umfang=umfang, bestritten_betrag=D("10.00"))


@pytest.mark.parametrize(
    ("betrag", "meldung"),
    [
        (D("0.00"), "muss positiv sein"),
        (D("-5.00"), "muss positiv sein"),
        (D("10.00001"), "höchstens vier Nachkommastellen"),
    ],
)
def test_betrag_positiv_mit_hoechstens_vier_nachkommastellen(betrag: Decimal, meldung: str) -> None:
    with pytest.raises(EingabeUngueltigError, match=meldung):
        Ereignis(
            E.FORDERUNG_BESTRITTEN, T(2025, 5, 5), umfang=U.TEILWEISE, bestritten_betrag=betrag
        )


def test_umfang_und_betrag_aendern_keine_rechengroesse() -> None:
    """E-57: Umfang und Betrag sind Angabe; Status, Merkmale, Fristen und Verjährung sind
    dieselben wie bei einem Bestreiten ohne Umfang."""
    schlicht = Ereignis(E.FORDERUNG_BESTRITTEN, T(2026, 4, 1))
    teilweise = replace(schlicht, umfang=U.TEILWEISE, bestritten_betrag=D("200.00"))
    assert status_berechnen([MAHNBESCHEID, teilweise], STICHTAG, ergebnis()) == status_berechnen(
        [MAHNBESCHEID, schlicht], STICHTAG, ergebnis()
    )
    assert fristen_aus_ereignissen(
        [MAHNBESCHEID, teilweise], KALENDER, "BY"
    ) == fristen_aus_ereignissen([MAHNBESCHEID, schlicht], KALENDER, "BY")
    assert verjaehrung_berechnen([HF], [teilweise], STICHTAG, KALENDER, "BY") == (
        verjaehrung_berechnen([HF], [schlicht], STICHTAG, KALENDER, "BY")
    )


def test_laufendes_bestreiten_ist_das_letzte() -> None:
    """Das Merkmal zeigt Umfang und Betrag des Bestreitens, das am Stichtag gilt (Kap. 6)."""
    erstes = Ereignis(E.FORDERUNG_BESTRITTEN, T(2025, 1, 1), umfang=U.GANZ)
    zweites = Ereignis(
        E.FORDERUNG_BESTRITTEN, T(2025, 3, 1), umfang=U.TEILWEISE, bestritten_betrag=D("50.00")
    )
    ende = Ereignis(E.BESTREITEN_BEENDET, T(2025, 4, 1))
    assert laufendes_bestreiten([erstes, zweites], STICHTAG) == zweites
    assert laufendes_bestreiten([erstes, zweites], T(2025, 2, 1)) == erstes
    assert laufendes_bestreiten([erstes, zweites, ende], STICHTAG) is None
    assert laufendes_bestreiten([], STICHTAG) is None
