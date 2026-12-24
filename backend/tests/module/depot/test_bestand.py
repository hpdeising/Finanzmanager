# SPDX-License-Identifier: AGPL-3.0-or-later
"""Bestand, Einstand und Gewinn nach FIFO (Fachkonzept Kap. 5.7, E-71). Alle Zahlen sind
erfunden und im Kopf nachgerechnet."""

import uuid
from dataclasses import replace
from datetime import date, timedelta
from decimal import Decimal

import pytest

from app.module.depot.bestand import (
    BestandUeberschrittenError,
    Posten,
    Vorgang,
    Vorgangsart,
    Wertpapierart,
    kurswert,
    rechne_bestand,
)
from app.module.depot.inhalt import Kursstand, Position, Wertpapier

TAG = date(2025, 1, 1)


def v(
    art: Vorgangsart,
    tag: int,
    stueck: str = "0",
    nummer: int = 0,
    *,
    angeschafft_am: date | None = None,
    **werte: str,
) -> Vorgang:
    vorgang = Vorgang(
        uuid.uuid4(),
        art,
        TAG + timedelta(days=tag),
        nummer or tag,
        Decimal(stueck),
        angeschafft_am=angeschafft_am,
    )
    return replace(vorgang, **{k: Decimal(w) for k, w in werte.items()})


def test_einstand_mit_gebuehr_ohne_steuer() -> None:
    bestand = rechne_bestand(
        [v(Vorgangsart.KAUF, 1, "10", betrag="100.00", gebuehr="1.50", steuer="2.00")]
    )
    assert (bestand.stueck, bestand.einstand) == (Decimal(10), Decimal("101.50"))


def test_verkauf_verbraucht_die_aeltesten_zuerst() -> None:
    """10 Stück zu 101,50 und 10 zu 200: 15 verkauft verbrauchen 101,50 und die Hälfte von 200."""
    bestand = rechne_bestand(
        [
            v(Vorgangsart.KAUF, 1, "10", betrag="100.00", gebuehr="1.50"),
            v(Vorgangsart.KAUF, 2, "10", betrag="200.00"),
            v(Vorgangsart.VERKAUF, 3, "15", betrag="300.00", gebuehr="2.00", steuer="20.00"),
        ]
    )
    [abgang] = bestand.abgaenge
    assert [t.einstand for t in abgang.verbrauch] == [Decimal("101.50"), Decimal("100.00")]
    # 300 - 2 - 201,50; die Steuer steht daneben.
    assert abgang.gewinn == Decimal("96.50")
    assert (bestand.stueck, bestand.einstand) == (Decimal(5), Decimal("100.00"))


def test_geteilter_einstand_verliert_keinen_cent() -> None:
    """100 durch drei Stück: 33,33 gehen weg, 66,67 bleiben; davon die Hälfte aufgerundet."""
    kauf = v(Vorgangsart.KAUF, 1, "3", betrag="100.00")
    verkaeufe = [v(Vorgangsart.VERKAUF, tag, "1", betrag="40.00") for tag in (2, 3, 4)]
    bestand = rechne_bestand([kauf, *verkaeufe])
    assert [a.einstand for a in bestand.abgaenge] == [
        Decimal("33.33"),
        Decimal("33.34"),
        Decimal("33.33"),
    ]
    assert bestand.posten == ()


def test_einbuchung_steht_nach_dem_tag_der_anschaffung() -> None:
    kauf = v(Vorgangsart.KAUF, 5, "1", betrag="50.00")
    alt = v(Vorgangsart.EINBUCHUNG, 9, "1", einstand="10.00", angeschafft_am=TAG)
    neu = v(Vorgangsart.EINBUCHUNG, 9, "1", 10, einstand="70.00")
    bestand = rechne_bestand([kauf, alt, neu])
    assert [p.einstand for p in bestand.posten] == [
        Decimal("10.00"),
        Decimal("50.00"),
        Decimal("70.00"),
    ]
    assert bestand.posten[-1].angeschafft_am == neu.tag


def test_unbekannter_einstand_nennt_weder_einstand_noch_gewinn() -> None:
    ohne = v(Vorgangsart.EINBUCHUNG, 1, "2")
    kauf = v(Vorgangsart.KAUF, 2, "2", betrag="20.00")
    bestand = rechne_bestand([ohne, kauf, v(Vorgangsart.VERKAUF, 3, "3", betrag="90.00")])
    [abgang] = bestand.abgaenge
    assert (abgang.einstand, abgang.gewinn) == (None, None)
    assert (bestand.stueck_ohne_einstand, bestand.einstand) == (Decimal(0), Decimal("10.00"))
    nur_ohne = rechne_bestand([ohne])
    assert (nur_ohne.stueck_ohne_einstand, nur_ohne.einstand) == (Decimal(2), None)


def test_ausbuchung_ohne_gewinn() -> None:
    bestand = rechne_bestand(
        [v(Vorgangsart.KAUF, 1, "2", betrag="20.00"), v(Vorgangsart.AUSBUCHUNG, 2, "1")]
    )
    [abgang] = bestand.abgaenge
    assert (abgang.einstand, abgang.gewinn) == (Decimal("10.00"), None)


def test_teilung_aendert_stueck_und_laesst_den_einstand() -> None:
    """Drei neue für zwei alte; ein Drittel wird auf acht Stellen gerundet."""
    kauf = v(Vorgangsart.KAUF, 1, "10", betrag="100.00")
    eins = v(Vorgangsart.KAUF, 1, "1", 2, betrag="9.00")
    bestand = rechne_bestand([kauf, eins, v(Vorgangsart.TEILUNG, 3, neu="1", alt="3")])
    assert [p.stueck for p in bestand.posten] == [Decimal("3.33333333"), Decimal("0.33333333")]
    assert bestand.einstand == Decimal("109.00")
    zusammen = rechne_bestand([kauf, v(Vorgangsart.TEILUNG, 3, neu="3", alt="2")])
    assert zusammen.stueck == Decimal(15)


@pytest.mark.parametrize(
    ("kurs_am", "kurs", "erwartet"),
    [(150, "130.00", None), (153, "43.40", "911.40"), (160, "44.00", "924.00")],
    ids=["davor", "am Tag der Teilung", "danach"],
)
def test_kurs_von_vor_der_teilung_zaehlt_nicht(
    kurs_am: int, kurs: str, erwartet: str | None
) -> None:
    """7 Aktien zu 130,00, dann drei für eine: 21 Stück sind nicht 2.730,00 wert."""
    vorgaenge = [
        v(Vorgangsart.KAUF, 1, "7", betrag="900.00"),
        v(Vorgangsart.TEILUNG, 153, neu="3", alt="1"),
    ]
    stand = Kursstand(uuid.uuid4(), TAG + timedelta(days=kurs_am), Decimal(kurs))
    papier = Wertpapier(uuid.uuid4(), "ZZ00TESTAKT0", Wertpapierart.AKTIE, "Muster AG", stand)
    position = Position(papier, rechne_bestand(vorgaenge))
    wert = None if erwartet is None else Decimal(erwartet)
    assert position.kurswert == wert
    assert position.gewinn == (None if wert is None else wert - 900)
    assert position.kurs_vor_teilung == (TAG + timedelta(days=153) if wert is None else None)
    # Vor der Teilung gilt der alte Kurs für die alte Stückzahl.
    vorher = Position(papier, rechne_bestand(vorgaenge, TAG + timedelta(days=152)))
    assert vorher.kurswert == 7 * Decimal(kurs)


def test_ueber_den_bestand_hinaus() -> None:
    kauf = v(Vorgangsart.KAUF, 5, "1", betrag="10.00")
    with pytest.raises(BestandUeberschrittenError) as fehler:
        rechne_bestand([kauf, v(Vorgangsart.VERKAUF, 4, "1", betrag="10.00")])
    assert fehler.value.tag == TAG + timedelta(days=4)


def test_stichtag_und_reihenfolge_am_selben_tag() -> None:
    kauf = v(Vorgangsart.KAUF, 1, "1", 1, betrag="10.00")
    verkauf = v(Vorgangsart.VERKAUF, 1, "1", 2, betrag="12.00")
    spaeter = v(Vorgangsart.KAUF, 7, "4", betrag="40.00")
    bestand = rechne_bestand([spaeter, verkauf, kauf], TAG + timedelta(days=6))
    assert bestand.posten == ()
    assert [a.gewinn for a in bestand.abgaenge] == [Decimal("2.00")]
    assert rechne_bestand([spaeter, verkauf, kauf]).posten == (
        Posten(spaeter.id, spaeter.tag, Decimal(4), Decimal("40.00")),
    )


@pytest.mark.parametrize(
    ("art", "stueck", "kurs", "erwartet"),
    [
        (Wertpapierart.ETF, "10", "12.345", "123.45"),
        (Wertpapierart.AKTIE, "0.5", "0.01", "0.01"),  # ab einem halben Cent aufgerundet
        (Wertpapierart.ANLEIHE, "1000", "98.5", "985.00"),  # Prozent des Nennbetrags
    ],
)
def test_kurswert(art: Wertpapierart, stueck: str, kurs: str, erwartet: str) -> None:
    assert kurswert(art, Decimal(stueck), Decimal(kurs)) == Decimal(erwartet)
