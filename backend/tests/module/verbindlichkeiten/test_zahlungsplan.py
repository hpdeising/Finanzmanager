# SPDX-License-Identifier: AGPL-3.0-or-later
"""Künftige Raten und Vergleichszahlungen einer Akte (Fachkonzept Kap. 4.6, 5.6; E-69, E-72)."""

from datetime import date
from decimal import Decimal

from hypothesis import given
from hypothesis import strategies as st

from app.kern.zeit import monate_spaeter
from app.module.verbindlichkeiten.domain import Ereignis, Ereignistyp, Zahlung
from app.module.verbindlichkeiten.zuordnung.plan import (
    Planzahlung,
    plan_der_raten,
    plan_des_vergleichs,
)

VON = date(2027, 1, 1)
BIS = date(2027, 12, 31)


def test_monate_spaeter_wandert_nicht() -> None:
    tage = [monate_spaeter(date(2027, 1, 31), n) for n in range(4)]
    assert tage == [date(2027, 1, 31), date(2027, 2, 28), date(2027, 3, 31), date(2027, 4, 30)]
    assert monate_spaeter(date(2027, 1, 31), 12) == date(2028, 1, 31)
    assert monate_spaeter(date(2027, 1, 31), 13) == date(2028, 2, 29)


def raten(
    restschuld: Decimal | None, zahlungen: tuple[Zahlung, ...] = (), rate: str = "50"
) -> tuple[Planzahlung, ...]:
    return plan_der_raten(
        vereinbart_am=date(2026, 10, 15),
        rate=Decimal(rate),
        restschuld=restschuld,
        zahlungen=zahlungen,
        von=VON,
        bis=BIS,
    )


def test_raten_enden_mit_der_restschuld() -> None:
    assert raten(Decimal(120)) == (
        Planzahlung(date(2027, 1, 15), Decimal(50)),
        Planzahlung(date(2027, 2, 15), Decimal(50)),
        Planzahlung(date(2027, 3, 15), Decimal(20)),
    )


def test_ohne_berechnung_laufen_die_raten_bis_zum_ende() -> None:
    assert len(raten(None)) == 12


def test_schon_gezahlte_rate_entfaellt() -> None:
    gezahlt = (Zahlung(date(2027, 1, 2), Decimal(50)),)
    assert raten(Decimal(100), gezahlt)[0].tag == date(2027, 2, 15)
    zu_wenig = (Zahlung(date(2027, 1, 2), Decimal(49)),)
    assert raten(Decimal(100), zu_wenig)[0].tag == date(2027, 1, 15)


def vergleich(zahlbar_bis: date, rate: str | None = None) -> Ereignis:
    return Ereignis(
        Ereignistyp.VERGLEICH_VEREINBART,
        date(2026, 12, 10),
        betrag=Decimal(300),
        zahlbar_bis=zahlbar_bis,
        rate=None if rate is None else Decimal(rate),
    )


def test_vergleich_ohne_rate_ist_am_letzten_tag_faellig() -> None:
    gezahlt = (Zahlung(date(2026, 12, 9), Decimal(5)), Zahlung(date(2026, 12, 10), Decimal(100)))
    plan = plan_des_vergleichs(vergleich(date(2027, 3, 1)), gezahlt, von=VON, bis=BIS)
    assert plan == (Planzahlung(date(2027, 3, 1), Decimal(200)),)


def test_vergleich_mit_rate_und_rest() -> None:
    plan = plan_des_vergleichs(vergleich(date(2027, 3, 10), "80"), (), von=VON, bis=BIS)
    assert plan == (
        Planzahlung(date(2027, 1, 10), Decimal(80)),
        Planzahlung(date(2027, 2, 10), Decimal(80)),
        Planzahlung(date(2027, 3, 10), Decimal(140)),
    )


def test_ueberfaelliger_vergleich_ist_sofort_faellig() -> None:
    plan = plan_des_vergleichs(vergleich(date(2026, 12, 20), "80"), (), von=VON, bis=BIS)
    assert plan == (Planzahlung(VON, Decimal(300)),)


def test_bezahlter_oder_spaeterer_vergleich_meldet_nichts() -> None:
    bezahlt = (Zahlung(date(2026, 12, 11), Decimal(300)),)
    assert plan_des_vergleichs(vergleich(date(2027, 3, 1)), bezahlt, von=VON, bis=BIS) == ()
    assert plan_des_vergleichs(vergleich(date(2028, 3, 1)), (), von=VON, bis=BIS) == ()


@given(
    st.decimals(min_value="0.01", max_value="5000", places=2),
    st.decimals(min_value="0.01", max_value="5000", places=2),
    st.dates(date(2025, 1, 1), date(2026, 12, 31)),
)
def test_raten_uebersteigen_nie_die_restschuld(
    restschuld: Decimal, rate: Decimal, vereinbart: date
) -> None:
    plan = plan_der_raten(
        vereinbart_am=vereinbart, rate=rate, restschuld=restschuld, zahlungen=(), von=VON, bis=BIS
    )
    assert sum(p.betrag for p in plan) == min(restschuld, rate * 12)
    assert all(VON <= p.tag <= BIS and 0 < p.betrag <= rate for p in plan)
