# SPDX-License-Identifier: AGPL-3.0-or-later
"""Liquiditätsvorschau (Fachkonzept Kap. 5.6, E-69). Alle Werte sind erfunden."""

from datetime import date
from decimal import Decimal

import pytest

from app.kern.rhythmus import Rhythmus, faelligkeiten
from app.module.liquiditaet.db import Postenrichtung
from app.module.liquiditaet.vorschau import Vorschau, Zahlung, fasse_zusammen, rechne, zeitraum

EIN, AUS = Postenrichtung.EINNAHME, Postenrichtung.AUSGABE
STICHTAG = date(2027, 1, 20)


def zahlung(tag: date, betrag: str, richtung: Postenrichtung = AUS) -> Zahlung:
    return Zahlung(tag, Decimal(betrag), richtung, "erfunden")


def vorschau(
    *zahlungen: Zahlung, start: str = "100", puffer: str = "0", stichtag: date = STICHTAG
) -> Vorschau:
    return rechne(
        stichtag=stichtag,
        startbestand=Decimal(start),
        puffer=Decimal(puffer),
        zahlungen=zahlungen,
    )


@pytest.mark.parametrize(
    ("stichtag", "von", "bis"),
    [
        (date(2027, 1, 20), date(2027, 1, 21), date(2028, 1, 31)),
        (date(2027, 2, 28), date(2027, 3, 1), date(2028, 2, 29)),
        (date(2026, 12, 1), date(2026, 12, 2), date(2027, 12, 31)),
    ],
)
def test_zeitraum_ist_der_rest_des_monats_und_zwoelf_volle(
    stichtag: date, von: date, bis: date
) -> None:
    assert zeitraum(stichtag) == (von, bis)


def test_faelligkeiten_wandern_am_monatsende_nicht() -> None:
    tage = faelligkeiten(
        Rhythmus.MONATLICH, date(2027, 1, 31), None, date(2027, 2, 1), date(2027, 5, 31)
    )
    assert list(tage) == [
        date(2027, 2, 28),
        date(2027, 3, 31),
        date(2027, 4, 30),
        date(2027, 5, 31),
    ]


@pytest.mark.parametrize(
    ("rhythmus", "tage"),
    [
        (Rhythmus.VIERTELJAEHRLICH, ["2027-02-15", "2027-05-15", "2027-08-15", "2027-11-15"]),
        (Rhythmus.HALBJAEHRLICH, ["2027-05-15", "2027-11-15"]),
        (Rhythmus.JAEHRLICH, ["2027-11-15"]),
        (Rhythmus.EINMALIG, []),
    ],
)
def test_faelligkeiten_zaehlen_vom_beginn_aus(rhythmus: Rhythmus, tage: list[str]) -> None:
    beginn = date(2019, 11, 15)
    gefunden = faelligkeiten(rhythmus, beginn, None, date(2027, 1, 21), date(2028, 1, 31))
    assert [tag.isoformat() for tag in gefunden] == tage


def test_ende_zaehlt_mit() -> None:
    beginn, bis = date(2027, 2, 10), date(2028, 1, 31)
    assert list(faelligkeiten(Rhythmus.MONATLICH, beginn, date(2027, 3, 10), beginn, bis)) == [
        beginn,
        date(2027, 3, 10),
    ]
    assert list(faelligkeiten(Rhythmus.MONATLICH, beginn, date(2027, 3, 9), beginn, bis)) == [
        beginn
    ]


def test_einmalig_nur_im_zeitraum() -> None:
    tag = date(2027, 6, 1)
    assert list(faelligkeiten(Rhythmus.EINMALIG, tag, None, tag, tag)) == [tag]
    assert not list(faelligkeiten(Rhythmus.EINMALIG, tag, None, date(2027, 6, 2), date.max))


def test_verlauf_je_monat_und_schritt() -> None:
    ergebnis = vorschau(
        zahlung(date(2027, 2, 1), "1200", EIN),
        zahlung(date(2027, 1, 25), "80.50"),
        zahlung(date(2027, 2, 3), "700"),
    )
    assert [(s.zahlung.tag.day, s.stand) for s in ergebnis.schritte] == [
        (25, Decimal("19.50")),
        (1, Decimal("1219.50")),
        (3, Decimal("519.50")),
    ]
    rest, februar, *uebrige = ergebnis.monate
    assert (rest.von, rest.bis, rest.voll) == (date(2027, 1, 21), date(2027, 1, 31), False)
    assert (rest.ausgaben, rest.ueberschuss, rest.stand) == (
        Decimal("80.50"),
        Decimal("-80.50"),
        Decimal("19.50"),
    )
    assert (februar.einnahmen, februar.ausgaben, februar.stand) == (
        Decimal(1200),
        Decimal(700),
        Decimal("519.50"),
    )
    assert len(uebrige) == 11
    assert all(m.voll and m.stand == Decimal("519.50") for m in uebrige)


def test_am_monatsletzten_gibt_es_keinen_rest() -> None:
    monate = vorschau(stichtag=date(2027, 1, 31)).monate
    assert len(monate) == 12
    assert monate[0].von == date(2027, 2, 1)
    assert monate[-1].bis == date(2028, 1, 31)


def test_ausgaben_zaehlen_vor_einnahmen_desselben_tages() -> None:
    tag = date(2027, 2, 1)
    ergebnis = vorschau(zahlung(tag, "500", EIN), zahlung(tag, "150"))
    assert (ergebnis.niedrigster, ergebnis.niedrigster_am) == (Decimal(-50), tag)


def test_niedrigster_stand_nennt_den_ersten_tag_und_kann_der_startbestand_sein() -> None:
    erster = vorschau(
        zahlung(date(2027, 2, 1), "100"),
        zahlung(date(2027, 3, 1), "30", EIN),
        zahlung(date(2027, 4, 1), "30"),
    )
    assert (erster.niedrigster, erster.niedrigster_am) == (Decimal(0), date(2027, 2, 1))
    steigend = vorschau(zahlung(date(2027, 2, 1), "5", EIN))
    assert (steigend.niedrigster, steigend.niedrigster_am) == (Decimal(100), STICHTAG)


def test_puffer_aendert_nur_die_zusaetzliche_anzeige() -> None:
    ausgabe = zahlung(date(2027, 2, 1), "60")
    ohne, mit = vorschau(ausgabe), vorschau(ausgabe, puffer="50")
    assert mit.niedrigster_ohne_puffer == Decimal(-10)
    assert (mit.niedrigster, mit.frei_je_monat, mit.monate) == (
        ohne.niedrigster,
        ohne.frei_je_monat,
        ohne.monate,
    )


def test_durchschnitt_nur_aus_vollen_monaten_einmal_gerundet() -> None:
    ergebnis = vorschau(
        zahlung(date(2027, 1, 25), "999"),
        zahlung(date(2027, 2, 1), "100", EIN),
        zahlung(date(2027, 3, 1), "0.10", EIN),
    )
    # 100,10 / 12 = 8,341…
    assert ergebnis.frei_je_monat == Decimal("8.34")


def test_zahlung_ausserhalb_des_zeitraums_ist_ein_fehler() -> None:
    with pytest.raises(ValueError, match="außerhalb"):
        vorschau(zahlung(STICHTAG, "1"))


def test_rechenweg_fasst_gleiche_herkunft_je_monat_zusammen() -> None:
    def plan(tag: date, betrag: str = "5") -> Zahlung:
        return Zahlung(tag, Decimal(betrag), AUS, "Sparplan", "depot.sparplan")

    tage = [date(2027, 1, 29), date(2027, 2, 1), date(2027, 2, 2), date(2027, 2, 3)]
    ergebnis = vorschau(
        *(plan(tag) for tag in tage),
        zahlung(date(2027, 2, 2), "40", EIN),
        Zahlung(date(2027, 2, 2), Decimal(1), AUS, "Sparplan"),  # eigener Posten, gleicher Name
    )
    assert len(ergebnis.schritte) == 6
    zeilen = [
        (z.von.isoformat(), z.bis.isoformat(), z.anzahl, z.summe, z.quelle, z.stand)
        for z in fasse_zusammen(ergebnis.schritte)
    ]
    assert zeilen == [
        ("2027-01-29", "2027-01-29", 1, Decimal(5), "depot.sparplan", Decimal(95)),
        ("2027-02-02", "2027-02-02", 1, Decimal(1), None, Decimal(84)),
        ("2027-02-02", "2027-02-02", 1, Decimal(40), None, Decimal(124)),
        ("2027-02-01", "2027-02-03", 3, Decimal(15), "depot.sparplan", Decimal(119)),
    ]


def test_niedrigster_stand_innerhalb_einer_zusammengefassten_zeile() -> None:
    """Gerechnet wird Tag für Tag, auch wenn der Rechenweg die Raten in einer Zeile nennt."""
    raten = [zahlung(date(2027, 2, t), "50") for t in (1, 2, 3, 4)]
    ergebnis = vorschau(*raten, zahlung(date(2027, 2, 3), "500", EIN))
    assert (ergebnis.niedrigster, ergebnis.niedrigster_am) == (Decimal(-50), date(2027, 2, 3))
    assert [z.stand for z in fasse_zusammen(ergebnis.schritte)] == [Decimal(450), Decimal(400)]
