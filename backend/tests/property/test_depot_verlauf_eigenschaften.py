# SPDX-License-Identifier: AGPL-3.0-or-later
"""Eigenschaften des Wertverlaufs aller Depots (Fachkonzept Kap. 5.7, 12; E-83)."""

import uuid
from collections.abc import Sequence
from datetime import date, timedelta
from decimal import Decimal

from hypothesis import given
from hypothesis import strategies as st

from app.module.depot.bestand import Vorgang, Vorgangsart, Wertpapierart, rechne_bestand
from app.module.depot.bestand import rechne_bestaende as bestaende
from app.module.depot.inhalt import Depot, Vorgangsdaten, Wertpapier
from app.module.depot.verlauf import Kurse, Zeitraum, punkttage, stand_heute, zeichne
from tests.module.depot.hilfen_auswertung import depot, papier, vorgang
from tests.module.depot.hilfen_verlauf import HEUTE, kurse

BETRAG = st.decimals(Decimal("0.01"), Decimal(5_000), places=2)
KURS = st.decimals(Decimal(0), Decimal(500), places=4)
TAGE = punkttage(Zeitraum.HALBJAHR, HEUTE - timedelta(days=400), HEUTE)


@st.composite
def vorgaenge(draw: st.DrawFn, papiere: Sequence[Wertpapier]) -> list[Vorgangsdaten]:
    """Gekauft oder eingebucht, teils geteilt, teils ganz oder halb verkauft."""
    ergebnis: list[Vorgangsdaten] = []
    for p in papiere:
        tag = HEUTE - timedelta(days=draw(st.integers(100, 300)))
        if draw(st.booleans()):
            betrag = str(draw(BETRAG))
            ergebnis.append(vorgang(p, Vorgangsart.KAUF, tag, stueck="8", betrag=betrag))
        else:
            ergebnis.append(vorgang(p, Vorgangsart.EINBUCHUNG, tag, stueck="8"))
        tag += timedelta(days=draw(st.integers(0, 50)))
        if draw(st.booleans()):
            ergebnis.append(vorgang(p, Vorgangsart.TEILUNG, tag, neu="3", alt="2"))
        tag += timedelta(days=draw(st.integers(0, 40)))
        if (verkauft := draw(st.sampled_from([None, "4", "8"]))) is not None:
            ergebnis.append(vorgang(p, Vorgangsart.VERKAUF, tag, stueck=verkauft, betrag="1"))
    return ergebnis


@st.composite
def lagen(draw: st.DrawFn) -> tuple[list[Depot], Kurse, list[Wertpapier]]:
    """Bis zu drei Depots, die sich Wertpapiere teilen; alle haben heute einen Kurs und davor nur
    an manchen Tagen."""
    papiere: list[Wertpapier] = []
    gespeichert: dict[Wertpapier, dict[date, str]] = {}
    for nummer in range(draw(st.integers(1, 4))):
        heute = str(draw(KURS))
        p = papier(f"P{nummer}", heute, draw(st.sampled_from(list(Wertpapierart))), HEUTE)
        alte = draw(st.dictionaries(st.integers(1, 200), KURS, max_size=6))
        gespeichert[p] = {HEUTE - timedelta(days=t): str(k) for t, k in alte.items()}
        gespeichert[p][HEUTE] = heute
        papiere.append(p)
    depots: list[Depot] = []
    for _ in range(draw(st.integers(1, 3))):
        auswahl = [p for p in papiere if draw(st.booleans())]
        depots.append(depot(auswahl, draw(vorgaenge(auswahl)), stichtag=HEUTE))
    return depots, kurse(gespeichert, tage=200), papiere


@given(lagen())
def test_der_punkt_heute_ist_die_summe_der_depots(lage: tuple[list[Depot], Kurse, object]) -> None:
    depots, gespeichert, _ = lage
    (linie,) = zeichne(depots, gespeichert, {Zeitraum.HALBJAHR: TAGE})
    heute = linie.punkte[-1]
    stand = stand_heute(depots, HEUTE).summe
    assert heute.kurswert == stand.kurswert == sum(d.kurswert for d in depots)
    assert (heute.einstand, heute.gewinn) == (stand.einstand, stand.gewinn)
    assert heute.gewinn_prozent == stand.gewinn_prozent


@given(lagen(), st.data())
def test_ein_fehlender_kurs_aendert_keinen_anderen_punkt(
    lage: tuple[list[Depot], Kurse, list[Wertpapier]], data: st.DataObject
) -> None:
    """Heute behält jedes Wertpapier seinen Kurs, also hat es im Zeitraum immer noch einen."""
    depots, gespeichert, papiere = lage
    stelle = data.draw(st.sampled_from(papiere)).id, data.draw(st.sampled_from(TAGE[:-1]))
    weniger = {k: v for k, v in gespeichert.items() if k != stelle}
    (vorher,) = zeichne(depots, gespeichert, {Zeitraum.HALBJAHR: TAGE})
    (nachher,) = zeichne(depots, weniger, {Zeitraum.HALBJAHR: TAGE})
    for alt, neu in zip(vorher.punkte, nachher.punkte, strict=True):
        if alt.tag != stelle[1]:
            assert alt == neu
        else:
            assert neu.kurswert in (alt.kurswert, None)


@given(st.data())
def test_bestaende_auf_einmal_wie_einzeln(data: st.DataObject) -> None:
    """Die Bestände an vielen Tagen sind dieselben wie je Tag für sich gerechnet."""
    p = papier("P", None)
    alle = [
        Vorgang(
            uuid.uuid4(),
            v.art,
            v.tag,
            n,
            v.stueck or Decimal(0),
            v.betrag or Decimal(0),
            neu=v.neu,
            alt=v.alt,
        )
        for n, v in enumerate(data.draw(vorgaenge([p])))
    ]
    assert list(bestaende(alle, TAGE)) == [rechne_bestand(alle, tag) for tag in TAGE]
