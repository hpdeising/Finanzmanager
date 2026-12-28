# SPDX-License-Identifier: AGPL-3.0-or-later
"""Kurs einer Kennung gegen den letzten Handel (Fachkonzept Kap. 5.7, E-81), ohne Datenbank und
ohne Netz. Alle Vorgänge und Kurse sind erfunden."""

import uuid
from datetime import date
from decimal import Decimal
from fractions import Fraction
from typing import Any

import pytest
from hypothesis import given
from hypothesis import strategies as st

from app.module.depot.auszug.einlesen import vorgaenge_der_datei
from app.module.depot.bestand import Vorgang, Vorgangsart, rechne_bestand
from app.module.depot.db import Auszugsvorlage
from app.module.depot.handelsvergleich import AUFFAELLIG_AB, vergleiche
from tests.module.depot.test_auszug_revolut import KOPF, zeile

KAUFTAG = date(2025, 2, 3)
KURSTAG = date(2025, 6, 10)


def vorgang(art: str, tag: date = KAUFTAG, nummer: int = 1, **werte: str) -> Vorgang:
    zahlen: dict[str, Any] = {name: Decimal(wert) for name, wert in werte.items()}
    return Vorgang(uuid.uuid4(), Vorgangsart(art), tag, nummer, **zahlen)


KAUF = vorgang("kauf", stueck="2", betrag="20.00", gebuehr="7.50", steuer="1.00")


@pytest.mark.parametrize(
    ("kurs", "faktor", "hoeher"),
    [
        ("29.99999999", None, None),
        ("30", "3", True),
        ("30.00000001", "3", True),
        ("30.49", "3", True),
        ("30.5", "3.1", True),
        ("99.49", "9.9", True),
        ("99.5", "10", True),
        ("104.56", "10", True),
        ("105", "11", True),
        ("10", None, None),
        ("3.33333334", None, None),
        ("3.33333333", "3", False),
        ("1", "10", False),
    ],
)
def test_ab_dem_dreifachen_in_beide_richtungen(
    kurs: str, faktor: str | None, hoeher: bool | None
) -> None:
    """Gebühr und Steuer gehören nicht zum Preis; das Dreifache zählt schon. Der Faktor ist nur für
    die Anzeige gerundet."""
    ergebnis = vergleiche([[KAUF]], Decimal(kurs), KURSTAG)
    if faktor is None:
        assert ergebnis is None
        return
    assert ergebnis is not None
    assert (ergebnis.faktor, ergebnis.kurs_hoeher) == (Decimal(faktor), hoeher)
    assert (ergebnis.preis, ergebnis.tag, ergebnis.art) == (10, KAUFTAG, Vorgangsart.KAUF)
    assert ergebnis.bereinigt is False


def test_genau_die_grenze_ohne_rundung() -> None:
    """10,00 € für drei Stück: Der gerundete Preis je Stück entscheidet nicht."""
    drittel = vorgang("kauf", stueck="3", betrag="10.00")
    assert vergleiche([[drittel]], Decimal(10), KURSTAG) is not None
    assert vergleiche([[drittel]], Decimal("9.99999999"), KURSTAG) is None


def test_letzter_handel_zaehlt_auch_ein_verkauf() -> None:
    verkauf = vorgang("verkauf", date(2025, 3, 3), 2, stueck="1", betrag="50.00")
    ergebnis = vergleiche([[KAUF, verkauf]], Decimal(200), KURSTAG)
    assert ergebnis is not None
    assert (ergebnis.preis, ergebnis.tag, ergebnis.art) == (50, verkauf.tag, Vorgangsart.VERKAUF)
    # Am selben Tag entscheidet die Laufnummer, zwischen Depots der Tag.
    frueher = vorgang("kauf", date(2025, 3, 3), 1, stueck="1", betrag="1.00")
    assert vergleiche([[verkauf, frueher]], Decimal(50), KURSTAG) is None
    assert vergleiche([[verkauf], [KAUF]], Decimal(50), KURSTAG) is None


@pytest.mark.parametrize(
    "vorgaenge",
    [
        [],
        [vorgang("einbuchung", stueck="2", einstand="20.00")],
        [vorgang("ausschuettung", betrag="5.00")],
        [vorgang("kauf", stueck="2", betrag="0")],
    ],
    ids=["keiner", "einbuchung", "ausschuettung", "ohne_betrag"],
)
def test_ohne_preis_kein_vergleich(vorgaenge: list[Vorgang]) -> None:
    assert vergleiche([vorgaenge], Decimal(1_000_000), KURSTAG) is None


def teilung(tag: date, nummer: int = 2, neu: str = "10", alt: str = "1") -> Vorgang:
    return vorgang("teilung", tag, nummer, neu=neu, alt=alt)


def test_teilung_zwischen_kauf_und_kurs() -> None:
    """Zehn neue für eine alte: Aus 10,00 € wird 1,00 €."""
    geteilt = [KAUF, teilung(date(2025, 3, 3))]
    assert vergleiche([geteilt], Decimal(1), KURSTAG) is None
    ergebnis = vergleiche([geteilt], Decimal(10), KURSTAG)
    assert ergebnis is not None
    assert (ergebnis.preis, ergebnis.faktor, ergebnis.bereinigt) == (1, 10, True)
    # Vom Tag der Teilung an gilt der neue Kurs, davor der alte.
    assert vergleiche([geteilt], Decimal(1), date(2025, 3, 3)) is None
    assert vergleiche([geteilt], Decimal(10), date(2025, 3, 2)) is None


def test_kauf_nach_der_teilung_und_kurs_von_davor() -> None:
    spaet = vorgang("kauf", date(2025, 6, 11), 3, stueck="1", betrag="1.00")
    vorgaenge = [KAUF, teilung(date(2025, 6, 11)), spaet]
    assert vergleiche([vorgaenge], Decimal(10), KURSTAG) is None
    assert vergleiche([vorgaenge], Decimal(1), date(2025, 6, 11)) is None


def test_dieselbe_teilung_in_zwei_depots_zaehlt_einmal() -> None:
    tag = date(2025, 3, 3)
    beide = [[KAUF, teilung(tag)], [teilung(tag, neu="20", alt="2")]]
    assert vergleiche(beide, Decimal(1), KURSTAG) is None
    # Steht sie nur im anderen Depot, zählt sie auch.
    assert vergleiche([[KAUF], [teilung(tag)]], Decimal(1), KURSTAG) is None


def test_teilung_aus_einer_datei_zaehlt_wie_eine_im_depot() -> None:
    """Die Datei ist die erste Reihe. Steht dieselbe Teilung auch im Depot, zählt sie einmal."""
    tag = date(2025, 3, 3)
    datei = [KAUF, teilung(tag)]
    for depots in ([], [[teilung(tag, 1)]], [[vorgang("ausschuettung", tag, betrag="1.00")]]):
        ergebnis = vergleiche([datei, *depots], Decimal(10), KURSTAG)
        assert ergebnis is not None
        assert (ergebnis.preis, ergebnis.faktor, ergebnis.bereinigt) == (1, 10, True)
        assert vergleiche([datei, *depots], Decimal(1), KURSTAG) is None


def aus_datei(*zeilen: str, kuerzel: str = "ABCD") -> tuple[Vorgang, ...]:
    inhalt = "\n".join((KOPF, *zeilen, "")).encode()
    return vorgaenge_der_datei(inhalt, Auszugsvorlage.REVOLUT, kuerzel)


def test_vorgaenge_der_datei_nur_zum_kuerzel_und_in_euro() -> None:
    """Neueste oben: Die Reihenfolge folgt dem Zeitpunkt. Eine vermutete Gebühr gehört nicht zum
    Preis, ein Gesamtbetrag in Dollar wird mit dem Kurs der Zeile umgerechnet."""
    vorgaenge = aus_datei(
        zeile("2025-03-05T09:15:00Z", art="SELL - MARKET", gesamt="EUR 19.00"),
        zeile("2025-03-04T09:15:00Z", kuerzel="WXYZ"),
        zeile(
            "2025-03-03T09:15:00Z",
            preis="USD 11.00",
            gesamt="USD 22.00",
            waehrung="USD",
            kurs="1.1000",
        ),
    )
    assert [(v.art, v.tag.day, v.laufnummer, v.stueck, v.betrag, v.gebuehr) for v in vorgaenge] == [
        (Vorgangsart.KAUF, 3, 1, 2, 20, 0),
        (Vorgangsart.VERKAUF, 5, 2, 2, 20, 1),
    ]


def test_zeile_ohne_wechselkurs_zaehlt_nicht() -> None:
    dollar = {"preis": "USD 11.00", "gesamt": "USD 22.00", "waehrung": "USD"}
    ohne_kurs = zeile("2025-03-05T09:15:00Z", kurs="", **dollar)
    assert aus_datei(ohne_kurs) == ()
    assert vergleiche([aus_datei(ohne_kurs)], Decimal(1_000), KURSTAG) is None
    # Es bleibt bei der jüngsten lesbaren Zeile.
    ergebnis = vergleiche([aus_datei(zeile(), ohne_kurs)], Decimal(1_000), KURSTAG)
    assert ergebnis is not None
    assert (ergebnis.preis, ergebnis.tag) == (10, date(2025, 3, 3))


def test_teilung_in_der_datei_die_die_vorlage_nicht_kennt() -> None:
    """„STOCK SPLIT“ nennt kein Verhältnis: Geraten wird keines, verglichen wird mit dem Kauf."""
    vorgaenge = aus_datei(zeile(), zeile("2025-03-04T09:15:00Z", art="STOCK SPLIT", stueck="18"))
    assert [v.art for v in vorgaenge] == [Vorgangsart.KAUF]
    ergebnis = vergleiche([vorgaenge], Decimal(1), KURSTAG)
    assert ergebnis is not None
    assert (ergebnis.preis, ergebnis.bereinigt) == (10, False)
    # Ist sie im Depot erfasst, zählt sie auch für den Preis aus der Datei.
    assert vergleiche([vorgaenge, [teilung(date(2025, 3, 4))]], Decimal(1), KURSTAG) is None


@given(
    betrag=st.decimals("0.01", "100000", places=2),
    stueck=st.decimals("0.00000001", "10000", places=8),
    kurs=st.decimals("0.00000001", "100000", places=8),
    neu=st.integers(1, 50),
    alt=st.integers(1, 50),
)
def test_warnung_genau_ab_der_grenze_und_ohne_folgen(
    betrag: Decimal, stueck: Decimal, kurs: Decimal, neu: int, alt: int
) -> None:
    """Eine Warnung ändert weder Bestand noch Einstand."""
    vorgaenge = [
        vorgang("kauf", stueck=str(stueck), betrag=str(betrag)),
        teilung(date(2025, 3, 3), neu=str(neu), alt=str(alt)),
    ]
    vorher = rechne_bestand(vorgaenge)
    ergebnis = vergleiche([vorgaenge], kurs, KURSTAG)
    links, rechts = Fraction(kurs) * Fraction(stueck) * neu, Fraction(betrag) * alt
    assert (ergebnis is not None) == (max(links, rechts) >= 3 * min(links, rechts))
    if ergebnis is not None:
        assert ergebnis.kurs_hoeher == (links > rechts)
        assert ergebnis.faktor >= AUFFAELLIG_AB
    assert rechne_bestand(vorgaenge) == vorher
