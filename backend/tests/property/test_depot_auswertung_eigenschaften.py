# SPDX-License-Identifier: AGPL-3.0-or-later
"""Eigenschaften der Auswertung eines Depots (Fachkonzept Kap. 5.7, 12; E-82)."""

from datetime import date, timedelta
from decimal import Decimal

from hypothesis import given
from hypothesis import strategies as st

from app.module.depot.auswertung import Ausschuettung, werte_aus
from app.module.depot.bestand import NULL, Vorgangsart, Wertpapierart
from app.module.depot.inhalt import Depot, Vorgangsdaten
from tests.module.depot.hilfen_auswertung import STICHTAG, depot, papier, vorgang

BETRAG = st.decimals(Decimal("0.01"), Decimal(5_000), places=2)
KURS = st.none() | st.decimals(Decimal(0), Decimal(500), places=4)


@st.composite
def depots(draw: st.DrawFn) -> Depot:
    """Gekauft, eingebucht, teils ganz verkauft, mit Ausschüttungen aus drei Jahren."""
    papiere = [
        papier(f"P{i}", None if (k := draw(KURS)) is None else str(k), draw(st.sampled_from(arten)))
        for i in range(draw(st.integers(0, 6)))
        for arten in [list(Wertpapierart)]
    ]
    vorgaenge: list[Vorgangsdaten] = []
    for p in papiere:
        beginn = date(2023, 1, 2)
        vorgaenge.append(vorgang(p, Vorgangsart.KAUF, beginn, stueck="8", betrag=str(draw(BETRAG))))
        if draw(st.booleans()):
            vorgaenge.append(vorgang(p, Vorgangsart.EINBUCHUNG, beginn, stueck="2"))
        elif draw(st.booleans()):
            vorgaenge.append(
                vorgang(p, Vorgangsart.VERKAUF, date(2025, 9, 1), stueck="8", betrag="1")
            )
        for _ in range(draw(st.integers(0, 5))):
            betrag = draw(BETRAG)
            steuer = draw(st.decimals(NULL, betrag, places=2))
            tag = beginn + timedelta(days=draw(st.integers(0, 1_300)))
            vorgaenge.append(
                vorgang(p, Vorgangsart.AUSSCHUETTUNG, tag, betrag=str(betrag), steuer=str(steuer))
            )
    return depot(papiere, vorgaenge)


@given(depots())
def test_zeilen_ergeben_das_depot(d: Depot) -> None:
    a = werte_aus(d, STICHTAG)
    assert sum((z.position.kurswert or NULL for z in a.zeilen), NULL) == d.kurswert
    assert (a.summe.kurswert or NULL) == d.kurswert


@given(depots())
def test_ausschuettungen_je_wertpapier_ergeben_die_monate(d: Depot) -> None:
    """Am Monatsende decken sich die zwölf Monate mit zwölf Säulen."""
    a = werte_aus(d, STICHTAG)
    monate = {
        (j.jahr, monat): betrag for j in a.jahre for monat, betrag in enumerate(j.monate, start=1)
    }
    letzte = [w for (j, m), w in monate.items() if (2025, 7) <= (j, m) <= (2026, 6)]
    je_papier = sum((z.ausschuettungen for z in a.zeilen), a.nicht_mehr)
    assert je_papier == sum(letzte, Ausschuettung()) == a.ausschuettungen
