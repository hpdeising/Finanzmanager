# SPDX-License-Identifier: AGPL-3.0-or-later
"""Eigenschaften der Auszüge mit Vorlage (Fachkonzept Kap. 5.7, 12; E-74)."""

import uuid
from datetime import UTC, datetime, timedelta
from decimal import Decimal, localcontext

from hypothesis import given
from hypothesis import strategies as st

from app.kern.geld import runde_auf_cent
from app.kern.import_ import baue_merkmale
from app.module.depot.auszug import revolut
from app.module.depot.bestand import NULL, Vorgangsart
from app.module.depot.merkmal import Platz, ordne, zeitpunkt
from tests.module.depot.test_auszug_revolut import KOPF

ARTEN = {"BUY - MARKET": Vorgangsart.KAUF, "SELL - MARKET": Vorgangsart.VERKAUF}


def zahlen(stellen: int, hoechstens: int) -> st.SearchStrategy[Decimal]:
    return st.integers(1, hoechstens * 10**stellen).map(lambda n: Decimal(n).scaleb(-stellen))


@given(
    art=st.sampled_from(sorted(ARTEN)),
    stueck=zahlen(8, 1_000),
    preis=st.integers(0, 4).flatmap(lambda n: zahlen(n, 2_000)),
    differenz=st.decimals("-50", "50", places=2),
    kurs=st.one_of(st.none(), zahlen(4, 200)),
    mit_gebuehr=st.booleans(),
)
def test_betrag_und_gebuehr_ergeben_den_gesamtbetrag(
    art: str,
    stueck: Decimal,
    preis: Decimal,
    differenz: Decimal,
    kurs: Decimal | None,
    mit_gebuehr: bool,
) -> None:
    """Beim Kauf Betrag plus Gebühr, beim Verkauf Betrag minus Gebühr, centgenau in Euro."""
    gesamt = abs(runde_auf_cent(stueck * preis) + differenz)
    waehrung = "EUR" if kurs is None else "USD"
    zeile = (
        f"2025-03-03T09:15:00Z,ABCD,{art},{stueck:f},{waehrung} {preis:f},{waehrung} {gesamt:f},"
        f"{waehrung},{kurs or 1:f}"
    )
    auszug = revolut.VORLAGE.lies(f"{KOPF}\n{zeile}\n".encode())
    with localcontext(prec=60):
        erwartet = runde_auf_cent(gesamt / (kurs or 1))
    if erwartet <= 0:
        assert "Total Amount" in auszug.fehler[0].fehler
        return
    [gelesen] = auszug.zeilen
    angaben = gelesen.angaben(uuid.uuid4(), mit_gebuehr=mit_gebuehr)
    assert angaben.betrag is not None
    assert angaben.betrag > 0
    gebuehr = angaben.gebuehr or NULL
    assert gebuehr >= 0
    vorzeichen = 1 if angaben.art is Vorgangsart.KAUF else -1
    assert angaben.betrag + vorzeichen * gebuehr == erwartet == gelesen.gesamt
    if not mit_gebuehr:
        assert gebuehr == 0


@given(st.lists(st.tuples(st.integers(0, 3), st.one_of(st.none(), st.integers(0, 50)))))
def test_reihenfolge_am_tag(vorgaenge: list[tuple[int, int | None]]) -> None:
    """Jede Laufnummer bleibt vergeben, an ihrem Tag, und Uhrzeiten steigen."""
    beginn = datetime(2025, 3, 3, 8, tzinfo=UTC)
    plaetze = [
        Platz(
            (beginn + timedelta(days=tag)).date(),
            nummer,
            None if minute is None else beginn + timedelta(days=tag, minutes=minute),
        )
        for nummer, (tag, minute) in enumerate(vorgaenge, start=1)
    ]
    neu = ordne(plaetze)
    assert sorted(neu.values()) == [p.laufnummer for p in plaetze]
    for tag in {p.tag for p in plaetze}:
        am_tag = [p for p in plaetze if p.tag == tag]
        assert {neu[p.laufnummer] for p in am_tag} == {p.laufnummer for p in am_tag}
        mit_uhrzeit = sorted(
            (neu[p.laufnummer], p.zeitpunkt) for p in am_tag if p.zeitpunkt is not None
        )
        zeiten = [zeit for _, zeit in mit_uhrzeit]
        assert zeiten == sorted(zeiten)
        assert all(neu[p.laufnummer] == p.laufnummer for p in am_tag if p.zeitpunkt is None)


@given(st.lists(st.sampled_from(["a", "b", "c"])))
def test_merkmale_einer_datei_sind_verschieden(kuerzel: list[str]) -> None:
    """Auch gleiche Zeilen; der Zeitpunkt lässt sich wieder lesen."""
    zeit = datetime(2025, 3, 3, 8, tzinfo=UTC)
    merkmale = baue_merkmale("revolut", [(zeit.isoformat(), k) for k in kuerzel])
    assert len(set(merkmale)) == len(kuerzel)
    assert all(zeitpunkt(m) == zeit for m in merkmale)
