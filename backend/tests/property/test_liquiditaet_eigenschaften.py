# SPDX-License-Identifier: AGPL-3.0-or-later
"""Eigenschaften der Liquiditätsvorschau (Fachkonzept Kap. 5.6, 12; E-69)."""

from datetime import date, timedelta
from decimal import Decimal
from random import Random

from hypothesis import given
from hypothesis import strategies as st

from app.kern.rhythmus import ABSTAND, Rhythmus, faelligkeiten
from app.kern.zeit import monate_spaeter
from app.module.liquiditaet.db import Postenrichtung
from app.module.liquiditaet.vorschau import Zahlung, rechne, zeitraum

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
