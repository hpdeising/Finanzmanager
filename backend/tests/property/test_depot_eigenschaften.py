# SPDX-License-Identifier: AGPL-3.0-or-later
"""Eigenschaften der Rechnung im Depot (Fachkonzept Kap. 5.7, 12; E-71)."""

import uuid
from datetime import date, timedelta
from decimal import Decimal
from random import Random

from hypothesis import given
from hypothesis import strategies as st

from app.module.depot.bestand import NULL, Vorgang, Vorgangsart, rechne_bestand

BETRAEGE = st.decimals(Decimal("0.01"), Decimal(100_000), places=2)
STUECK = st.decimals(Decimal("0.00000001"), Decimal(1_000), places=8)


@st.composite
def verlaeufe(draw: st.DrawFn) -> list[Vorgang]:
    """Käufe, Einbuchungen mit Einstand, Teilungen, Verkäufe und Ausbuchungen, nie über den
    Bestand hinaus; mehrere Vorgänge an einem Tag sind möglich."""
    vorgaenge: list[Vorgang] = []
    tag = date(2024, 1, 1)
    for nummer in range(1, draw(st.integers(1, 15)) + 1):
        tag += timedelta(days=draw(st.integers(0, 3)))
        da = rechne_bestand(vorgaenge).stueck
        arten = [Vorgangsart.KAUF, Vorgangsart.EINBUCHUNG]
        if da > 0:
            arten += [Vorgangsart.VERKAUF, Vorgangsart.AUSBUCHUNG, Vorgangsart.TEILUNG]
        art = draw(st.sampled_from(arten))
        stueck, neu, alt = draw(STUECK), None, None
        if art is Vorgangsart.TEILUNG:
            stueck = NULL
            neu, alt = Decimal(draw(st.integers(1, 7))), Decimal(draw(st.integers(1, 7)))
        elif art in (Vorgangsart.VERKAUF, Vorgangsart.AUSBUCHUNG):
            stueck = draw(st.decimals(Decimal("0.00000001"), da, places=8))
        mit_geld = art in (Vorgangsart.KAUF, Vorgangsart.VERKAUF)
        einbuchung = art is Vorgangsart.EINBUCHUNG
        vorgaenge.append(
            Vorgang(
                uuid.uuid4(),
                art,
                tag,
                nummer,
                stueck,
                draw(BETRAEGE) if mit_geld else NULL,
                draw(st.decimals(0, 50, places=2)) if mit_geld else NULL,
                neu=neu,
                alt=alt,
                einstand=draw(BETRAEGE) if einbuchung else None,
                angeschafft_am=(
                    tag - timedelta(days=draw(st.integers(0, 30))) if einbuchung else None
                ),
            )
        )
    return vorgaenge


@given(verlaeufe(), st.randoms())
def test_reihenfolge_der_erfassung_ist_egal(vorgaenge: list[Vorgang], zufall: Random) -> None:
    gemischt = list(vorgaenge)
    zufall.shuffle(gemischt)
    assert rechne_bestand(gemischt) == rechne_bestand(vorgaenge)


@given(verlaeufe())
def test_verbrauchter_und_verbleibender_einstand_ergeben_den_gezahlten(
    vorgaenge: list[Vorgang],
) -> None:
    bestand = rechne_bestand(vorgaenge)
    gezahlt = sum(
        (
            v.betrag + v.gebuehr if v.art is Vorgangsart.KAUF else v.einstand or NULL
            for v in vorgaenge
            if v.art in (Vorgangsart.KAUF, Vorgangsart.EINBUCHUNG)
        ),
        NULL,
    )
    verbraucht = sum((a.einstand or NULL for a in bestand.abgaenge), NULL)
    assert verbraucht + (bestand.einstand or NULL) == gezahlt
    assert all(p.einstand is not None and p.einstand >= 0 for p in bestand.posten)


@given(verlaeufe())
def test_stueckzahlen_gehen_auf(vorgaenge: list[Vorgang]) -> None:
    """Jeder Abgang verbraucht genau seine Stücke; der Bestand ist nie negativ."""
    bestand = rechne_bestand(vorgaenge)
    for abgang in bestand.abgaenge:
        assert sum((t.stueck for t in abgang.verbrauch), NULL) == abgang.stueck
    assert all(p.stueck >= 0 for p in bestand.posten)
