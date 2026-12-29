# SPDX-License-Identifier: AGPL-3.0-or-later
"""Entwicklung eines Geldmarktfonds (Fachkonzept Kap. 5.11, E-84). Kurse und Beträge sind
erfunden, die Erwartungen von Hand gerechnet."""

from datetime import date
from decimal import Decimal

import pytest

from app.kern.wechselkurse import Kursbuch
from app.module.konten.entwicklung import Bewegung, Entwicklung, Fondszeitraum, berechne, erster_tag

D = Decimal
NULL = D(0)


def bewegung(tag: int, betrag: str, gebuehr: str | None = None, *, monat: int = 3) -> Bewegung:
    """Mit Gebühr ein Ertrag, sonst eine Umschichtung."""
    wert = NULL if gebuehr is None else D(gebuehr)
    return Bewegung(date(2025, monat, tag), D(betrag), wert, gebuehr is not None)


BEISPIEL = [
    bewegung(3, "100.00"),
    bewegung(4, "0.02", "0.0012"),
    bewegung(5, "0.03", "0.0012"),
    bewegung(6, "0.02", "0.0012"),
    bewegung(6, "-40.00"),
    bewegung(6, "-0.02"),
]
KURSE = Kursbuch(
    bis=date(2025, 3, 31),
    ezb={
        "USD": [
            (date(2025, 3, 3), D("1.0000")),
            (date(2025, 3, 5), D("1.0000")),
            (date(2025, 3, 6), D("1.0000")),
            (date(2025, 3, 31), D("1.2500")),
        ]
    },
)


def rechne(
    bewegungen: list[Bewegung],
    *,
    anfang: str = "0",
    von: date | None = None,
    waehrung: str = "EUR",
    kursbuch: Kursbuch = KURSE,
) -> Entwicklung:
    return berechne(
        bewegungen,
        anfang=D(anfang),
        anfang_am=date(2025, 3, 3),
        von=von,
        bis=date(2025, 3, 31),
        waehrung=waehrung,
        kursbuch=kursbuch,
    )


def test_beispiel() -> None:
    e = rechne(BEISPIEL)
    assert (e.eingezahlt, e.ausgezahlt) == (D("100.00"), D("40.02"))
    assert (e.zinsen, e.gebuehren) == (D("0.0736"), D("0.0036"))
    assert e.zinsen - e.gebuehren == D("0.07")
    assert (e.bestand, e.stand) == (NULL, D("60.05"))
    assert (e.wechselkurs, e.kurs_fehlt_am) == (None, None)


def test_wechselkurs_in_euro() -> None:
    """60,05 zu 1,25 sind 48,04 €; davor kostete ein Euro einen Dollar."""
    e = rechne(BEISPIEL, waehrung="USD")
    assert e.wechselkurs == D("48.04") - D("100.00") + D("40.02") - D("0.07")


def test_bestand_zu_beginn_zaehlt_mit() -> None:
    e = rechne(BEISPIEL, waehrung="USD", von=date(2025, 3, 6))
    assert (e.von, e.bestand) == (date(2025, 3, 6), D("100.05"))
    assert (e.eingezahlt, e.ausgezahlt, e.zinsen) == (NULL, D("40.02"), D("0.0212"))
    assert e.wechselkurs == D("48.04") - D("100.05") + D("40.02") - D("0.02")


def test_ohne_kurs_wird_nichts_geschaetzt() -> None:
    e = rechne(BEISPIEL, waehrung="USD", kursbuch=Kursbuch())
    assert (e.wechselkurs, e.kurs_fehlt_am) == (None, date(2025, 3, 3))
    assert e.stand == D("60.05")


def test_aufgeloest_braucht_keinen_kurs_von_heute() -> None:
    """Null ist in jeder Währung null."""
    kurse = Kursbuch(bis=date(2025, 3, 3), ezb={"USD": [(date(2025, 3, 3), D("2"))]})
    e = rechne([bewegung(3, "8.00"), bewegung(3, "-8.00")], waehrung="USD", kursbuch=kurse)
    assert (e.stand, e.wechselkurs) == (NULL, NULL)


def test_gebuehr_von_hand() -> None:
    e = rechne([bewegung(3, "10.00"), bewegung(4, "-1.00", "0")])
    assert (e.zinsen, e.gebuehren, e.stand) == (NULL, D("1.00"), D("9.00"))


def test_tag_mit_mehr_gebuehr_als_zins() -> None:
    e = rechne([bewegung(3, "10.00"), bewegung(4, "-0.01", "0.0110")])
    assert (e.zinsen, e.gebuehren) == (D("0.0010"), D("0.0110"))


@pytest.mark.parametrize(
    ("zeitraum", "erwartet"),
    [
        (Fondszeitraum.DIESES_JAHR, date(2024, 1, 1)),
        (Fondszeitraum.ZWOELF_MONATE, date(2023, 3, 1)),
        (Fondszeitraum.GESAMT, None),
    ],
)
def test_zeitraum(zeitraum: Fondszeitraum, erwartet: date | None) -> None:
    assert erster_tag(zeitraum, date(2024, 2, 29)) == erwartet
