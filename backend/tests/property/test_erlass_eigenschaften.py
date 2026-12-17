# SPDX-License-Identifier: AGPL-3.0-or-later
"""Eigenschaften des Erlasses (Fachkonzept Kap. 12, E-58).

- Ein Erlass mit Umfang ``rest`` ergibt an seinem Tag eine Restschuld von 0,00 €.
- Die Summe aus Anrechnung und Erlass ist die Summe aller Bestandteile und Zinsen bis dahin.
- Ein Erlass ist keine Zahlung: Er ändert die Anrechnung früherer Zahlungen nicht.
"""

from datetime import date
from decimal import Decimal

from hypothesis import given
from hypothesis import strategies as st

from app.kern.stammdaten import lade_basiszinsreihe
from app.module.verbindlichkeiten.berechnung import Ergebnis, berechne
from app.module.verbindlichkeiten.domain import (
    Aktenparameter,
    Anrechnungsregel,
    Bestandteil,
    Bestandteilart,
    Erlass,
    Erlassumfang,
    Tageszaehlung,
    Teilung,
    Zahltag,
    Zahlung,
    Zinsbeginn,
    Zinsregel,
    Zinsregeltyp,
)

REIHE = lade_basiszinsreihe()
# Innerhalb der belegten Basiszinsreihe (stammdaten/basiszinssatz.yaml).
TAGE = st.dates(min_value=date(2024, 1, 1), max_value=date(2026, 12, 31))
BETRAEGE = st.decimals(min_value=Decimal("0.01"), max_value=Decimal(100000), places=2)

Fall = tuple[Aktenparameter, list[Bestandteil], list[Zahlung], date]


@st.composite
def _zinsregeln(draw: st.DrawFn) -> tuple[Zinsregel, ...]:
    typ = draw(st.sampled_from([Zinsregeltyp.FEST, Zinsregeltyp.GESETZLICH_288_1, None]))
    if typ is None:
        return ()
    ab = draw(TAGE)
    if typ is Zinsregeltyp.FEST:
        satz = draw(st.decimals(min_value=0, max_value=20, places=2))
        return (Zinsregel(typ, ab=ab, satz=satz),)
    return (Zinsregel(typ, ab=ab),)


@st.composite
def _faelle(draw: st.DrawFn) -> Fall:
    """Zufällige Akte mit Zahlungen und dem Tag eines Erlasses."""
    arten = [
        Bestandteilart.HAUPTFORDERUNG,
        Bestandteilart.KOSTEN_VERFAHREN,
        Bestandteilart.KOSTEN_VORGERICHTLICH,
        Bestandteilart.ZINSEN,
    ]
    bestandteile: list[Bestandteil] = []
    for nummer in range(draw(st.integers(min_value=1, max_value=3))):
        art = draw(st.sampled_from(arten))
        regeln = () if art is Bestandteilart.ZINSEN else draw(_zinsregeln())
        bestandteile.append(
            Bestandteil(f"b{nummer}", art, draw(BETRAEGE), regeln, draw(st.none() | TAGE))
        )
    zahlungen = [Zahlung(draw(TAGE), draw(BETRAEGE)) for _ in range(draw(st.integers(0, 4)))]
    parameter = Aktenparameter(
        anrechnung=draw(st.sampled_from([Anrechnungsregel.BGB_367, Anrechnungsregel.BGB_497])),
        tageszaehlung=draw(st.sampled_from(list(Tageszaehlung))),
        zinsbeginn=draw(st.sampled_from(list(Zinsbeginn))),
        zahltag=draw(st.sampled_from(list(Zahltag))),
        teilung=draw(st.sampled_from(list(Teilung))),
        teilungstage=frozenset(draw(st.sets(TAGE, max_size=3))),
    )
    return parameter, bestandteile, zahlungen, draw(TAGE)


def _rechne(fall: Fall, erlasse: tuple[Erlass, ...]) -> Ergebnis:
    parameter, bestandteile, zahlungen, tag = fall
    return berechne(parameter, bestandteile, zahlungen, tag, REIHE, erlasse)


@given(_faelle())
def test_erlass_des_rests_ergibt_restschuld_null(fall: Fall) -> None:
    """Kap. 12: Restschuld 0,00 € am Tag des Erlasses; Anrechnung und Erlass decken alles."""
    _, bestandteile, _, tag = fall
    ergebnis = _rechne(fall, (Erlass(tag, Erlassumfang.REST),))
    assert ergebnis.gesamt == 0
    assert [w.restschuld_danach for w in ergebnis.erlasswirkungen] == [Decimal(0)]
    zur_akte = [b for b in bestandteile if b.entstanden_am is None or b.entstanden_am <= tag]
    entstanden = sum(b.betrag for b in zur_akte) + sum(a.zins for a in ergebnis.abschnitte)
    angerechnet = sum(z.angerechnet for z in ergebnis.anrechnungen if z.gruppe is not None)
    erlassen = sum(z.erlassen for z in ergebnis.erlasse)
    assert erlassen == ergebnis.erlasswirkungen[0].erlassen
    assert angerechnet + erlassen == entstanden


@given(_faelle())
def test_erlass_aendert_die_anrechnung_frueherer_zahlungen_nicht(fall: Fall) -> None:
    """Kap. 5.2: Der Erlass wirkt nach den Zahlungen desselben Tags und ist keine Zahlung."""
    _, _, zahlungen, tag = fall
    ohne = _rechne(fall, ())
    mit = _rechne(fall, (Erlass(tag, Erlassumfang.REST),))
    for zahlung in (z for z in zahlungen if z.datum < tag):
        assert [z for z in mit.anrechnungen if z.zahlung is zahlung] == [
            z for z in ohne.anrechnungen if z.zahlung is zahlung
        ]
    assert mit.ueberzahlung == ohne.ueberzahlung
