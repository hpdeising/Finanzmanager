# SPDX-License-Identifier: AGPL-3.0-or-later
"""Eigenschaften des Statusmodells (Fachkonzept Kap. 6), mit zufälligen Fällen.

- Nach dem Ausgleich ist die Akte in der Nachwirkung, ausgeglichen oder geschlossen, sonst nie
  (E-37); in der Nachwirkung genau dann, wenn eine Aufgabe offen ist.
- Ohne Ausgleich gibt es keine Nachwirkungs-Aufgaben.
- Als irrtümlich angelegt geschlossen ist die Akte ab diesem Tag ``geschlossen``, ohne
  Merkmale, Aufgaben und Warnungen, gleich was sonst geschah (E-46). Die beiden Eigenschaften
  davor gelten deshalb für Akten ohne ``akte_irrtuemlich``.
"""

from datetime import date
from decimal import Decimal

from hypothesis import given
from hypothesis import strategies as st

from app.kern.stammdaten import lade_basiszinsreihe
from app.module.verbindlichkeiten.berechnung import berechne
from app.module.verbindlichkeiten.domain import (
    Aktenparameter,
    Bestandteil,
    Bestandteilart,
    Ereignis,
    Ereignistyp,
    Erlassumfang,
    Vergleichspartei,
    Zahlung,
)
from app.module.verbindlichkeiten.status import Status, status_berechnen

REIHE = lade_basiszinsreihe()
STICHTAG = date(2026, 12, 31)
HF = Bestandteil("hauptforderung", Bestandteilart.HAUPTFORDERUNG, Decimal("1000.00"))
TAGE = st.dates(min_value=date(2024, 1, 1), max_value=date(2026, 12, 31))
BETRAEGE = st.integers(min_value=1, max_value=60000).map(lambda c: Decimal(c) / 100)
# Beide schließen die Akte unabhängig von der Restschuld (E-46, E-65); eigene Tests unten.
OHNE_IRRTUM = [
    t
    for t in Ereignistyp
    if t not in {Ereignistyp.AKTE_IRRTUEMLICH, Ereignistyp.ERLEDIGT_UEBERNOMMEN}
]


def ereignis(typ: Ereignistyp, tag: date) -> Ereignis:
    """Ereignis mit den Pflichtangaben, die Angebot und Vereinbarung eines Vergleichs und ein
    Erlass brauchen (E-58), dazu die Aufteilung einer Nebenforderung (E-65); alle übrigen Typen
    kommen ohne Angaben aus. Die Berechnung in den Tests unten kennt die Erlasse nicht; so prüfen
    sie den Status nur aus den Ereignissen."""
    if typ is Ereignistyp.VERGLEICH_ANGEBOTEN:
        return Ereignis(typ, tag, von=Vergleichspartei.SCHULDNER, betrag=Decimal("500.00"))
    if typ is Ereignistyp.VERGLEICH_VEREINBART:
        return Ereignis(typ, tag, betrag=Decimal("500.00"), zahlbar_bis=tag)
    if typ is Ereignistyp.ERLASS:
        return Ereignis(typ, tag, umfang=Erlassumfang.REST)
    if typ is Ereignistyp.NEBENFORDERUNG_AUFGETEILT:
        return Ereignis(typ, tag, bestandteile=("nebenforderung",))
    return Ereignis(typ, tag)


EREIGNISSE = st.lists(
    st.tuples(st.sampled_from(OHNE_IRRTUM), TAGE).map(lambda t: ereignis(t[0], t[1])),
    max_size=6,
)


@given(st.lists(st.tuples(TAGE, BETRAEGE), max_size=5), EREIGNISSE)
def test_nachwirkung_genau_bei_ausgleich(
    zahlungen: list[tuple[date, Decimal]], ereignisse: list[Ereignis]
) -> None:
    ergebnis = berechne(
        Aktenparameter(), [HF], [Zahlung(d, b) for d, b in zahlungen], STICHTAG, REIHE
    )
    status = status_berechnen(ereignisse, STICHTAG, ergebnis)
    ausgeglichen = ergebnis.gesamt == 0 and bool(zahlungen)
    nach_ausgleich = {Status.NACHWIRKUNG, Status.AUSGEGLICHEN, Status.GESCHLOSSEN}
    assert (status.status in nach_ausgleich) is ausgeglichen
    assert bool(status.aufgaben) is ausgeglichen
    if ausgeglichen:
        offen = any(not a.information and a.erledigt_am is None for a in status.aufgaben)
        assert (status.status is Status.NACHWIRKUNG) is offen


@given(st.lists(st.tuples(TAGE, BETRAEGE), max_size=5), EREIGNISSE, TAGE)
def test_irrtuemlich_angelegt_immer_geschlossen(
    zahlungen: list[tuple[date, Decimal]], ereignisse: list[Ereignis], irrtum: date
) -> None:
    ergebnis = berechne(
        Aktenparameter(), [HF], [Zahlung(d, b) for d, b in zahlungen], STICHTAG, REIHE
    )
    alle = [*ereignisse, Ereignis(Ereignistyp.AKTE_IRRTUEMLICH, irrtum)]
    status = status_berechnen(alle, STICHTAG, ergebnis)
    assert status.status is Status.GESCHLOSSEN
    assert status.merkmale == frozenset()
    assert status.aufgaben == ()
    assert status.warnungen == ()


@given(st.lists(st.tuples(TAGE, BETRAEGE), max_size=5), EREIGNISSE, TAGE)
def test_erledigt_uebernommen_immer_geschlossen_ohne_aufgaben(
    zahlungen: list[tuple[date, Decimal]], ereignisse: list[Ereignis], erledigt: date
) -> None:
    """Eine erledigt übernommene Akte ist ab dem Tag des Ereignisses geschlossen, gleich wie
    hoch ihre Restschuld ist, ohne Nachwirkungs-Aufgaben (E-65)."""
    ergebnis = berechne(
        Aktenparameter(), [HF], [Zahlung(d, b) for d, b in zahlungen], STICHTAG, REIHE
    )
    alle = [*ereignisse, Ereignis(Ereignistyp.ERLEDIGT_UEBERNOMMEN, erledigt)]
    status = status_berechnen(alle, STICHTAG, ergebnis)
    assert status.status is Status.GESCHLOSSEN
    assert status.aufgaben == ()
