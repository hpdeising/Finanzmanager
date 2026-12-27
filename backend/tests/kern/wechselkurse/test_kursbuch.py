# SPDX-License-Identifier: AGPL-3.0-or-later
"""Umrechnen für die Anzeige (Fachkonzept Kap. 5.9, Nummern 4 bis 8; E-77). Alle Kurse sind
erfunden."""

from datetime import date
from decimal import Decimal
from fractions import Fraction

import pytest
from hypothesis import given
from hypothesis import strategies as st

from app.kern.wechselkurse import Eurosumme, Fremdbetrag, Kurs, Kursbuch, Umrechnung, aelteste_tage

FREITAG = date(2025, 6, 6)
DIENSTAG = date(2025, 6, 10)  # der Montag davor ist hier ein erfundener Feiertag der EZB
BUCH = Kursbuch(
    bis=DIENSTAG,
    ezb={
        "USD": [(FREITAG, Decimal("1.25")), (DIENSTAG, Decimal("1.50"))],
        "BGN": [(date(2025, 5, 30), Decimal("1.9558"))],
    },
    eigene={
        "KWD": [(date(2025, 1, 2), Decimal("0.32")), (DIENSTAG, Decimal("0.40"))],
        "USD": [(date(2025, 1, 2), Decimal(9))],
    },
)


@pytest.mark.parametrize(
    ("waehrung", "tag", "kurs"),
    [
        ("USD", FREITAG, Kurs(Decimal("1.25"), FREITAG, eigener=False)),
        ("USD", date(2025, 6, 9), Kurs(Decimal("1.25"), FREITAG, eigener=False)),
        # Nach dem Ende der geladenen Kurse gilt der letzte weiter, auch nach Monaten.
        ("USD", date(2025, 12, 1), Kurs(Decimal("1.50"), DIENSTAG, eigener=False)),
        # Mehr als sieben Tage alt, während andere Währungen neuere Kurse haben: kein Kurs.
        ("BGN", DIENSTAG, None),
        ("BGN", FREITAG, Kurs(Decimal("1.9558"), date(2025, 5, 30), eigener=False)),
        ("KWD", FREITAG, Kurs(Decimal("0.32"), date(2025, 1, 2), eigener=True)),
        ("KWD", DIENSTAG, Kurs(Decimal("0.40"), DIENSTAG, eigener=True)),
        ("KWD", date(2025, 1, 1), None),
        # Vor dem ersten Referenzkurs springt der eigene ein.
        ("USD", date(2025, 3, 3), Kurs(Decimal(9), date(2025, 1, 2), eigener=True)),
        ("GBP", FREITAG, None),
    ],
)
def test_welcher_kurs_gilt(waehrung: str, tag: date, kurs: Kurs | None) -> None:
    assert BUCH.kurs(waehrung, tag) == kurs


def test_umrechnen() -> None:
    assert BUCH.rechne_um(Decimal("-10.00"), "USD", DIENSTAG) == Umrechnung(
        Decimal("-6.67"), Decimal("1.50"), DIENSTAG, eigener=False
    )
    assert BUCH.rechne_um(Decimal(10), "EUR", DIENSTAG) is None
    assert BUCH.in_euro(Decimal("10.00"), "EUR", DIENSTAG) == Decimal("10.00")
    assert BUCH.in_euro(Decimal(10), "GBP", DIENSTAG) is None
    assert BUCH.in_euro(Decimal(0), "GBP", DIENSTAG) == 0


def test_summe_nennt_was_fehlt() -> None:
    summe = Eurosumme(BUCH)
    assert summe.nimm(Decimal("5.00"), "EUR", FREITAG) == Decimal("5.00")
    assert not summe.umgerechnet
    summe.nimm(Decimal("1.00"), "USD", DIENSTAG)
    summe.nimm(Decimal("1.00"), "USD", DIENSTAG)
    assert summe.nimm(Decimal("3.00"), "GBP", FREITAG) is None
    summe.nimm(Decimal("4.00"), "GBP", FREITAG)
    summe.nimm(Decimal(0), "CHF", FREITAG)
    # Zweimal 0,67: Summen bestehen aus den gerundeten Beträgen.
    assert (summe.betrag, summe.umgerechnet) == (Decimal("6.34"), True)
    assert summe.fehlt == (Fremdbetrag("GBP", Decimal("7.00")),)


def test_aelteste_tage() -> None:
    tage = [("USD", DIENSTAG), ("GBP", DIENSTAG), ("USD", FREITAG)]
    assert aelteste_tage(tage) == {"USD": FREITAG, "GBP": DIENSTAG}


@given(
    betrag=st.decimals("-99999999", "99999999", places=3),
    kurs=st.decimals("0.0001", "99999", places=5),
)
def test_gegen_exakte_brueche(betrag: Decimal, kurs: Decimal) -> None:
    buch = Kursbuch(FREITAG, {"KWD": [(FREITAG, kurs)]})
    genau = Fraction(betrag) / Fraction(kurs) * 100
    cent = (abs(genau) * 2 + 1) // 2 * (1 if betrag >= 0 else -1)
    assert buch.in_euro(betrag, "KWD", FREITAG) == Decimal(int(cent)).scaleb(-2)
