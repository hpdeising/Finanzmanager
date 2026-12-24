# SPDX-License-Identifier: AGPL-3.0-or-later
"""Wiederkehrende Umsätze erkennen (Fachkonzept Kap. 8, E-68). Alle Daten sind erfunden."""

from datetime import date, timedelta
from decimal import Decimal

import pytest
from hypothesis import given
from hypothesis import strategies as st

from app.kern.austausch import Regelzahlung, Zahlungsrichtung
from app.kern.rhythmus import ABSTAND, Rhythmus, faelligkeiten
from app.module.konten.wiederkehrend import Eintrag, erkenne

HEUTE = date(2026, 12, 24)


def reihe(name: str, *umsaetze: tuple[date, str]) -> list[Eintrag]:
    return [Eintrag(tag, Decimal(betrag), name) for tag, betrag in umsaetze]


def monatlich(name: str, betrag: str, *monate: int) -> list[Eintrag]:
    return reihe(name, *((date(2026, monat, 2), betrag) for monat in monate))


def test_monatliche_miete() -> None:
    assert erkenne(monatlich("Hausverwaltung Muster", "-650.00", 10, 11, 12), HEUTE) == (
        Regelzahlung(
            bezeichnung="Hausverwaltung Muster",
            richtung=Zahlungsrichtung.AUSGANG,
            betrag=Decimal("650.00"),
            rhythmus=Rhythmus.MONATLICH,
            zuletzt=date(2026, 12, 2),
            schwankt=False,
        ),
    )


def test_zweimal_reicht_im_monat_nicht_im_jahr_schon() -> None:
    assert erkenne(monatlich("Muster", "-10.00", 11, 12), HEUTE) == ()
    jahr = reihe("Versicherung", (date(2025, 3, 1), "-240.00"), (date(2026, 3, 2), "-240.00"))
    [regel] = erkenne(jahr, HEUTE)
    assert regel.rhythmus is Rhythmus.JAEHRLICH
    # Bei nur zwei Malen muss der Betrag gleich sein, sonst ist es zu oft Zufall.
    anders = reihe("Versicherung", (date(2025, 3, 1), "-240.00"), (date(2026, 3, 2), "-241.00"))
    assert erkenne(anders, HEUTE) == ()


def test_schwankender_betrag_nennt_den_letzten() -> None:
    strom = reihe(
        "Stadtwerke",
        (date(2026, 10, 1), "-80.00"),
        (date(2026, 11, 2), "-95.00"),
        (date(2026, 12, 1), "-90.00"),
    )
    [regel] = erkenne(strom, HEUTE)
    assert (regel.betrag, regel.schwankt) == (Decimal("90.00"), True)
    strom[0] = Eintrag(date(2026, 10, 1), Decimal("-20.00"), "Stadtwerke")
    assert erkenne(strom, HEUTE) == ()


def test_zwei_vertraege_beim_selben_anbieter() -> None:
    beide = monatlich("Telefon", "-20.00", 10, 11, 12) + monatlich("Telefon", "-35.00", 10, 11, 12)
    assert [r.betrag for r in erkenne(beide, HEUTE)] == [Decimal("35.00"), Decimal("20.00")]


def test_nach_einer_erhoehung_gilt_der_neue_betrag() -> None:
    abo = monatlich("Abo", "-9.99", 7, 8, 9, 10, 11) + monatlich("Abo", "-11.99", 12)
    for stichtag in (date(2026, 12, 2), HEUTE):
        [regel] = erkenne(abo, stichtag)
        assert (regel.betrag, regel.schwankt) == (Decimal("11.99"), True)


def test_was_aufgehoert_hat_ist_kein_vorschlag() -> None:
    assert erkenne(monatlich("Abo", "-9.99", 6, 7, 8, 9), HEUTE) == ()


def test_einkaeufe_sind_nicht_regelmaessig() -> None:
    tage = [HEUTE - timedelta(days=5 * n) for n in range(20)]
    assert erkenne(reihe("Biomarkt", *((tag, "-20.00") for tag in tage)), HEUTE) == ()


def test_eingang_und_ausgang_getrennt_ohne_ruecksicht_auf_schreibweise() -> None:
    lohn = monatlich("Beispiel GmbH", "2000.00", 10, 11) + monatlich(
        " BEISPIEL  GmbH ", "2000.00", 12
    )
    rueck = monatlich("Beispiel GmbH", "-5.00", 12)
    [regel] = erkenne(lohn + rueck, HEUTE)
    assert regel.richtung is Zahlungsrichtung.EINGANG
    assert regel.bezeichnung == "BEISPIEL GmbH"


@given(
    beginn=st.dates(date(2020, 1, 1), date(2026, 12, 31)),
    rhythmus=st.sampled_from(sorted(ABSTAND)),
    verschiebung=st.lists(st.integers(0, 2), min_size=4, max_size=4),
)
def test_jede_regelmaessige_reihe_wird_erkannt(
    beginn: date, rhythmus: Rhythmus, verschiebung: list[int]
) -> None:
    """Auch wenn die Bank wegen eines Wochenendes bis zu zwei Tage später bucht."""
    tage = list(faelligkeiten(rhythmus, beginn, None, beginn, date(2040, 1, 1)))[:4]
    umsaetze = [
        Eintrag(tag + timedelta(days=plus), Decimal("-12.34"), "Muster")
        for tag, plus in zip(tage, verschiebung, strict=True)
    ]
    [regel] = erkenne(umsaetze, umsaetze[-1].tag)
    assert (regel.rhythmus, regel.zuletzt) == (rhythmus, umsaetze[-1].tag)


@pytest.mark.parametrize("name", ["", "   "])
def test_ohne_gegenueber_kein_vorschlag(name: str) -> None:
    assert erkenne(monatlich(name, "-5.00", 10, 11, 12), HEUTE) == ()
