# SPDX-License-Identifier: AGPL-3.0-or-later
"""Vorschläge für Empfänger und Felder (Fachkonzept Kap. 9). Alle Namen sind erfunden."""

from datetime import date
from decimal import Decimal

import pytest

from app.kern.dokumente import Postanschrift, aus_freitext
from app.kern.stammdaten import (
    Auskunfteien,
    Vollstreckungsgerichte,
    lade_auskunfteien,
    lade_vollstreckungsgerichte,
)
from app.module.verbindlichkeiten.domain import Ereignis, Ereignistyp
from app.module.verbindlichkeiten.schreiben import (
    schreibenart,
    vorbelegung,
)


@pytest.mark.parametrize(
    ("freitext", "erwartet"),
    [
        (
            "Musterstraße 1\n12345 Musterstadt",
            Postanschrift("G", ("Musterstraße 1",), "12345", "Musterstadt"),
        ),
        (
            " Postfach 9 \n\n 01067  Dresden ",
            Postanschrift("G", ("Postfach 9",), "01067", "Dresden"),
        ),
        ("Musterstraße 1\nMusterstadt", Postanschrift("G", ("Musterstraße 1", "Musterstadt"))),
        (None, Postanschrift("G", ())),
    ],
)
def test_aus_freitext(freitext: str | None, erwartet: Postanschrift) -> None:
    assert aus_freitext("G", freitext) == erwartet


def belege(
    nummer: str,
    gerichte: Vollstreckungsgerichte,
    auskunfteien: Auskunfteien,
    *ereignisse: Ereignis,
    land: str | None = "BY",
) -> dict[str, str | bool]:
    return vorbelegung(
        schreibenart(nummer),
        glaeubiger=Postanschrift("Muster Inkasso GmbH", ()),
        ereignisse=ereignisse,
        ausgeglichen_am=date(2026, 11, 30),
        laufende_rate=Decimal("75.00"),
        haushalt_land=land,
        gerichte=gerichte,
        auskunfteien=auskunfteien,
    ).felder


@pytest.fixture
def gerichte() -> Vollstreckungsgerichte:
    return lade_vollstreckungsgerichte()


@pytest.fixture
def auskunfteien() -> Auskunfteien:
    return lade_auskunfteien()


def test_felder_nach_schreiben(
    gerichte: Vollstreckungsgerichte, auskunfteien: Auskunfteien
) -> None:
    assert belege("V-01", gerichte, auskunfteien) == {}
    assert belege("V-02", gerichte, auskunfteien) == {"rate": "75.00"}
    assert belege("V-05", gerichte, auskunfteien) == {}


def test_titel_aus_ereignissen(
    gerichte: Vollstreckungsgerichte, auskunfteien: Auskunfteien
) -> None:
    felder = belege(
        "V-03",
        gerichte,
        auskunfteien,
        Ereignis(Ereignistyp.ZUSTELLUNG_KOSTENFESTSETZUNGSBESCHLUSS, date(2025, 2, 1)),
        Ereignis(Ereignistyp.ZUSTELLUNG_VOLLSTRECKUNGSBESCHEID, date(2024, 6, 3)),
        Ereignis(Ereignistyp.ZUSTELLUNG_URTEIL, None),
    )
    assert felder == {
        "ausgleich_am": "2026-11-30",
        "titel": (
            "Vollstreckungsbescheid, zugestellt am 03.06.2024; "
            "Kostenfestsetzungsbeschluss, zugestellt am 01.02.2025"
        ),
    }


def test_ohne_titel_leer(gerichte: Vollstreckungsgerichte, auskunfteien: Auskunfteien) -> None:
    assert belege("V-03", gerichte, auskunfteien)["titel"] == ""


def test_letzte_eintragungsanordnung(
    gerichte: Vollstreckungsgerichte, auskunfteien: Auskunfteien
) -> None:
    felder = belege(
        "V-04",
        gerichte,
        auskunfteien,
        Ereignis(Ereignistyp.EINTRAGUNGSANORDNUNG, date(2025, 3, 1)),
        Ereignis(Ereignistyp.EINTRAGUNGSANORDNUNG, date(2024, 1, 5)),
    )
    assert felder == {"eintragungsanordnung_am": "2025-03-01", "glaeubiger": "Muster Inkasso GmbH"}


def test_angaben_aus_der_letzten_eintragungsanordnung(
    gerichte: Vollstreckungsgerichte, auskunfteien: Auskunfteien
) -> None:
    """V-04 übernimmt DR-Aktenzeichen und Gerichtsvollzieher aus derselben Eintragungsanordnung
    wie ihr Datum, nie aus einer anderen (Kap. 9, Entscheidung vom 08.12.2026)."""
    felder = belege(
        "V-04",
        gerichte,
        auskunfteien,
        Ereignis(
            Ereignistyp.EINTRAGUNGSANORDNUNG,
            date(2025, 3, 1),
            dr_aktenzeichen="DR II 123/26",
            gerichtsvollzieher="Gerichtsvollzieherin Beispiel",
        ),
        Ereignis(
            Ereignistyp.EINTRAGUNGSANORDNUNG,
            date(2024, 1, 5),
            dr_aktenzeichen="DR I 7/24",
            gerichtsvollzieher="Gerichtsvollzieher Muster",
        ),
    )
    assert felder == {
        "eintragungsanordnung_am": "2025-03-01",
        "dr_aktenzeichen": "DR II 123/26",
        "gerichtsvollzieher": "Gerichtsvollzieherin Beispiel",
        "glaeubiger": "Muster Inkasso GmbH",
    }
    nur_aelter = belege(
        "V-04",
        gerichte,
        auskunfteien,
        Ereignis(Ereignistyp.EINTRAGUNGSANORDNUNG, date(2025, 3, 1)),
        Ereignis(Ereignistyp.EINTRAGUNGSANORDNUNG, date(2024, 1, 5), dr_aktenzeichen="DR I 7/24"),
    )
    assert "dr_aktenzeichen" not in nur_aelter


def test_ohne_land_kein_gericht_vorausgewaehlt(
    gerichte: Vollstreckungsgerichte, auskunfteien: Auskunfteien
) -> None:
    belegung = vorbelegung(
        schreibenart("V-04"),
        glaeubiger=Postanschrift("G", ()),
        ereignisse=(),
        ausgeglichen_am=None,
        laufende_rate=None,
        haushalt_land=None,
        gerichte=gerichte,
        auskunfteien=auskunfteien,
    )
    assert not any(v.vorausgewaehlt for v in belegung.empfaenger)
    assert belegung.felder == {"glaeubiger": "G"}


@pytest.mark.parametrize("nummer", ["V-01", "V-02", "V-03", "V-06"])
def test_vertreter_vor_dem_glaeubiger(
    gerichte: Vollstreckungsgerichte, auskunfteien: Auskunfteien, nummer: str
) -> None:
    """Kap. 9, E-59: An den Gläubiger gerichtete Schreiben schlagen den Vertreter vor, je mit
    seinem eigenen Aktenzeichen; der Gläubiger bleibt zur Auswahl."""
    belegung = vorbelegung(
        schreibenart(nummer),
        glaeubiger=Postanschrift("Muster Bank AG", ()),
        glaeubiger_zeichen="AZ-7",
        vertreter=Postanschrift("Kanzlei Beispiel", ("Weg 2",), "11111", "Beispielburg"),
        vertreter_zeichen="K-99",
        ereignisse=(),
        ausgeglichen_am=None,
        laufende_rate=None,
        haushalt_land="BY",
        gerichte=gerichte,
        auskunfteien=auskunfteien,
    )
    assert [
        (v.kennung, v.anschrift.name, v.vorausgewaehlt, v.zeichen) for v in belegung.empfaenger
    ] == [
        ("vertreter", "Kanzlei Beispiel", True, "K-99"),
        ("glaeubiger", "Muster Bank AG", False, "AZ-7"),
    ]


def test_ohne_vertreter_der_glaeubiger_mit_seinem_zeichen(
    gerichte: Vollstreckungsgerichte, auskunfteien: Auskunfteien
) -> None:
    belegung = vorbelegung(
        schreibenart("V-01"),
        glaeubiger=Postanschrift("Muster Bank AG", ()),
        glaeubiger_zeichen="AZ-7",
        ereignisse=(),
        ausgeglichen_am=None,
        laufende_rate=None,
        haushalt_land="BY",
        gerichte=gerichte,
        auskunfteien=auskunfteien,
    )
    assert [(v.kennung, v.vorausgewaehlt, v.zeichen) for v in belegung.empfaenger] == [
        ("glaeubiger", True, "AZ-7")
    ]


@pytest.mark.parametrize("nummer", ["V-04", "V-05"])
def test_vertreter_nicht_bei_gericht_und_auskunftei(
    gerichte: Vollstreckungsgerichte, auskunfteien: Auskunfteien, nummer: str
) -> None:
    belegung = vorbelegung(
        schreibenart(nummer),
        glaeubiger=Postanschrift("Muster Bank AG", ()),
        vertreter=Postanschrift("Kanzlei Beispiel", ()),
        ereignisse=(),
        ausgeglichen_am=None,
        laufende_rate=None,
        haushalt_land="BY",
        gerichte=gerichte,
        auskunfteien=auskunfteien,
    )
    assert all(v.kennung != "vertreter" and v.zeichen is None for v in belegung.empfaenger)
