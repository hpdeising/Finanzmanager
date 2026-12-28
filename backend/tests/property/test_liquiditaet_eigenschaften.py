# SPDX-License-Identifier: AGPL-3.0-or-later
"""Eigenschaften der Liquiditätsvorschau (Fachkonzept Kap. 5.6, 12; E-69)."""

from datetime import date, timedelta
from decimal import Decimal
from itertools import pairwise
from random import Random

from hypothesis import given
from hypothesis import strategies as st

from app.kern.rhythmus import ABSTAND, Rhythmus, faelligkeiten
from app.kern.zeit import monate_spaeter
from app.module.liquiditaet.db import Postenrichtung
from app.module.liquiditaet.vorschau import Zahlung, fasse_zusammen, rechne, zeitraum

TAGE = st.dates(date(2020, 1, 1), date(2035, 12, 31))
BETRAEGE = st.decimals(Decimal("0.01"), Decimal(10_000), places=2)


@st.composite
def faelle(draw: st.DrawFn) -> tuple[date, Decimal, list[Zahlung]]:
    stichtag = draw(TAGE)
    von, bis = zeitraum(stichtag)
    zahlungen = draw(
        st.lists(
            st.builds(
                Zahlung,
                tag=st.dates(von, bis),
                betrag=BETRAEGE,
                richtung=st.sampled_from(Postenrichtung),
                herkunft=st.just("erfunden"),
            ),
            max_size=25,
        )
    )
    return stichtag, draw(st.decimals(-5000, 5000, places=2)), zahlungen


@given(faelle())
def test_verlauf_geht_auf(fall: tuple[date, Decimal, list[Zahlung]]) -> None:
    stichtag, start, zahlungen = fall
    v = rechne(stichtag=stichtag, startbestand=start, puffer=Decimal(0), zahlungen=zahlungen)
    summe = sum(
        (z.betrag if z.richtung is Postenrichtung.EINNAHME else -z.betrag for z in zahlungen),
        Decimal(0),
    )
    assert v.monate[-1].stand == start + summe
    assert start + sum((m.ueberschuss for m in v.monate), Decimal(0)) == v.monate[-1].stand
    assert sum(m.voll for m in v.monate) == 12
    # Der Zeitraum ist lückenlos.
    assert v.monate[0].von == stichtag + timedelta(days=1)
    for vorher, nachher in zip(v.monate, v.monate[1:], strict=False):
        assert nachher.von == vorher.bis + timedelta(days=1)
    assert v.niedrigster == min([start, *(s.stand for s in v.schritte)])
    assert v.niedrigster <= min(m.stand for m in v.monate)


@given(faelle())
def test_rechenweg_nennt_jede_zahlung_genau_einmal(
    fall: tuple[date, Decimal, list[Zahlung]],
) -> None:
    """Je Monat, Richtung und Herkunft eine Zeile; der letzte Stand ist der des Monats."""
    stichtag, start, zahlungen = fall
    v = rechne(stichtag=stichtag, startbestand=start, puffer=Decimal(0), zahlungen=zahlungen)
    zeilen = fasse_zusammen(v.schritte)
    assert sum(z.anzahl for z in zeilen) == len(zahlungen)
    assert [z.bis for z in zeilen] == sorted(z.bis for z in zeilen)
    for monat in v.monate:
        darin = [z for z in zeilen if monat.von <= z.bis <= monat.bis]
        assert all(monat.von <= z.von for z in darin)
        assert len({(z.richtung, z.herkunft, z.quelle) for z in darin}) == len(darin)
        for richtung, summe in (
            (Postenrichtung.EINNAHME, monat.einnahmen),
            (Postenrichtung.AUSGABE, monat.ausgaben),
        ):
            assert sum((z.summe for z in darin if z.richtung is richtung), Decimal(0)) == summe
        if darin:
            assert darin[-1].stand == monat.stand


@given(faelle(), st.randoms())
def test_reihenfolge_der_eingabe_ist_egal(
    fall: tuple[date, Decimal, list[Zahlung]], zufall: Random
) -> None:
    stichtag, start, zahlungen = fall
    gemischt = list(zahlungen)
    zufall.shuffle(gemischt)
    eins, zwei = (
        rechne(stichtag=stichtag, startbestand=start, puffer=Decimal(0), zahlungen=z)
        for z in (zahlungen, gemischt)
    )
    assert (eins.monate, eins.niedrigster, eins.niedrigster_am, eins.frei_je_monat) == (
        zwei.monate,
        zwei.niedrigster,
        zwei.niedrigster_am,
        zwei.frei_je_monat,
    )


@given(faelle(), BETRAEGE)
def test_zusaetzliche_ausgabe_hebt_den_niedrigsten_stand_nie(
    fall: tuple[date, Decimal, list[Zahlung]], betrag: Decimal
) -> None:
    stichtag, start, zahlungen = fall
    von, _ = zeitraum(stichtag)
    mehr = [*zahlungen, Zahlung(von, betrag, Postenrichtung.AUSGABE, "Was wäre, wenn")]
    ohne, mit = (
        rechne(stichtag=stichtag, startbestand=start, puffer=Decimal(0), zahlungen=z)
        for z in (zahlungen, mehr)
    )
    assert ohne.niedrigster - betrag <= mit.niedrigster <= ohne.niedrigster


@given(
    st.sampled_from(sorted(ABSTAND)),
    TAGE,
    st.none() | TAGE,
    TAGE,
    st.integers(0, 500),
)
def test_faelligkeiten_wie_beim_durchzaehlen(
    rhythmus: Rhythmus, beginn: date, ende: date | None, von: date, laenge: int
) -> None:
    """Der Sprung an den Anfang des Zeitraums lässt keine Fälligkeit aus."""
    bis = von + timedelta(days=laenge)
    alle = (monate_spaeter(beginn, n * ABSTAND[rhythmus]) for n in range(240))
    erwartet = [t for t in alle if von <= t <= bis and (ende is None or t <= ende)]
    assert list(faelligkeiten(rhythmus, beginn, ende, von, bis)) == erwartet


@given(TAGE, st.none() | TAGE, TAGE, st.integers(0, 500))
def test_taeglich_ist_lueckenlos_von_montag_bis_freitag(
    beginn: date, ende: date | None, von: date, laenge: int
) -> None:
    bis = von + timedelta(days=laenge)
    erwartet = [
        tag
        for tag in (von + timedelta(days=n) for n in range(laenge + 1))
        if tag >= beginn and (ende is None or tag <= ende) and tag.isoweekday() <= 5
    ]
    assert list(faelligkeiten(Rhythmus.TAEGLICH, beginn, ende, von, bis)) == erwartet


@given(TAGE, st.none() | TAGE, TAGE, st.integers(0, 500))
def test_woechentlich_ist_immer_derselbe_wochentag(
    beginn: date, ende: date | None, von: date, laenge: int
) -> None:
    bis = von + timedelta(days=laenge)
    erwartet = [
        tag
        for tag in (von + timedelta(days=n) for n in range(laenge + 1))
        if tag >= beginn and (ende is None or tag <= ende) and (tag - beginn).days % 7 == 0
    ]
    tage = list(faelligkeiten(Rhythmus.WOECHENTLICH, beginn, ende, von, bis))
    assert tage == erwartet
    assert all(b - a == timedelta(days=7) for a, b in pairwise(tage))


@given(
    st.sampled_from(Rhythmus),
    TAGE,
    st.none() | TAGE,
    TAGE,
    st.lists(st.integers(0, 500), min_size=3, max_size=3).map(sorted),
)
def test_teilzeitraum_ist_ein_ausschnitt(
    rhythmus: Rhythmus, beginn: date, ende: date | None, anfang: date, abstaende: list[int]
) -> None:
    """Für jeden Rhythmus: aufsteigend, eindeutig, im Zeitraum und unabhängig vom Ausschnitt."""
    von, bis, schluss = (anfang + timedelta(days=n) for n in abstaende)
    ganz = list(faelligkeiten(rhythmus, beginn, ende, anfang, schluss))
    assert ganz == sorted(set(ganz))
    assert all(anfang <= t <= schluss and t >= beginn for t in ganz)
    teil = list(faelligkeiten(rhythmus, beginn, ende, von, bis))
    assert teil == [t for t in ganz if von <= t <= bis]
