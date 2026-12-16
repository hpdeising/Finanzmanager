# SPDX-License-Identifier: AGPL-3.0-or-later
"""Wiedervorlagen: Eingabe und Stand zum Tag (Fachkonzept Kap. 4.5, 5.4, 10; E-57).

Eine Wiedervorlage ist ein eingetragener Termin ohne Norm. Sie warnt 7 Tage vorher und am Tag
selbst; danach ist sie überfällig, bis sie erledigt ist. Alle Angaben sind erfunden.
"""

from datetime import date, timedelta

import pytest

from app.module.verbindlichkeiten.domain import (
    VORLAUF_WIEDERVORLAGE,
    EingabeUngueltigError,
    Wiedervorlage,
    Wiedervorlagekategorie,
    Wiedervorlagestand,
    stand_der_wiedervorlage,
)

K = Wiedervorlagekategorie
S = Wiedervorlagestand
HEUTE = date(2026, 12, 16)


def wiedervorlage(
    *,
    betreff: str = "Antwort auf Auskunftsersuchen prüfen",
    erledigt_am: date | None = None,
    notiz: str | None = None,
) -> Wiedervorlage:
    return Wiedervorlage(
        betreff=betreff,
        kategorie=K.WIEDERVORLAGE,
        faellig_am=HEUTE,
        erledigt_am=erledigt_am,
        notiz=notiz,
    )


def test_kategorien_wie_im_fachkonzept() -> None:
    assert [k.value for k in K] == [
        "wiedervorlage",
        "frist_gegenseite",
        "eigene_frist",
        "rechtsbehelf_ausserhalb_katalog",
        "kontrolle",
    ]


def test_vorlauf_sind_sieben_tage() -> None:
    assert VORLAUF_WIEDERVORLAGE == 7


@pytest.mark.parametrize(
    ("tage", "erwartet"),
    [
        (30, S.OFFEN),
        (8, S.OFFEN),
        (7, S.BALD),
        (1, S.BALD),
        (0, S.HEUTE),
        (-1, S.UEBERFAELLIG),
        (-400, S.UEBERFAELLIG),
    ],
)
def test_stand_nach_tagen_bis_zur_faelligkeit(tage: int, erwartet: Wiedervorlagestand) -> None:
    """7 Tage vorher und am Tag selbst warnt sie; danach ist sie überfällig (E-57)."""
    assert stand_der_wiedervorlage(HEUTE + timedelta(days=tage), None, HEUTE) is erwartet


@pytest.mark.parametrize("tage", [-10, 0, 3, 30])
def test_erledigt_warnt_nie(tage: int) -> None:
    faellig = HEUTE + timedelta(days=tage)
    assert stand_der_wiedervorlage(faellig, HEUTE, HEUTE) is S.ERLEDIGT


def test_betreff_ohne_rand() -> None:
    assert wiedervorlage(betreff="  Ratenplan nachfragen \t").betreff == "Ratenplan nachfragen"


@pytest.mark.parametrize(
    ("betreff", "meldung"),
    [
        ("", "braucht einen Betreff"),
        ("   ", "braucht einen Betreff"),
        ("Zeile eins\nZeile zwei", "in einer Zeile"),
        ("x" * 301, "höchstens 300 Zeichen"),
    ],
)
def test_betreff_eine_zeile_bis_300_zeichen(betreff: str, meldung: str) -> None:
    with pytest.raises(EingabeUngueltigError, match=meldung):
        wiedervorlage(betreff=betreff)


def test_betreff_mit_300_zeichen() -> None:
    assert len(wiedervorlage(betreff="x" * 300).betreff) == 300


def test_leere_notiz_ist_keine() -> None:
    assert wiedervorlage(notiz="  \n ").notiz is None
    assert wiedervorlage(notiz=" Zeile\nzwei ").notiz == " Zeile\nzwei "


def test_notiz_bis_20000_zeichen() -> None:
    assert wiedervorlage(notiz="n" * 20_000).notiz is not None
    with pytest.raises(EingabeUngueltigError, match=r"höchstens 20\.000 Zeichen"):
        wiedervorlage(notiz="n" * 20_001)


def test_erledigt_am_ist_optional() -> None:
    assert wiedervorlage().erledigt_am is None
    assert wiedervorlage(erledigt_am=HEUTE).erledigt_am == HEUTE
