# SPDX-License-Identifier: AGPL-3.0-or-later
"""Buchungen einer Festschreibung, nur berechnet (Fachkonzept Kap. 4.3, 5.2 Schritt 7).

Die Beträge sind von Hand gerechnet, nicht mit dem Programm.
"""

from collections.abc import Callable, Sequence
from datetime import date
from decimal import Decimal

import pytest

from app.kern.stammdaten import lade_basiszinsreihe
from app.module.verbindlichkeiten.berechnung import Ergebnis, berechne
from app.module.verbindlichkeiten.domain import (
    Aktenparameter,
    Bestandteil,
    Bestandteilart,
    Erlass,
    Erlassumfang,
    Zahlung,
    Zinsregel,
    Zinsregeltyp,
)
from app.module.verbindlichkeiten.festschreibung import (
    Bestandteilkonto,
    Buchungsart,
    Festschreibungsposten,
    Gegenkonto,
    festschreiben,
)

T = date
D = Decimal
REIHE = lade_basiszinsreihe()
ZINSLAUF = Buchungsart.ZINSLAUF
ANRECHNUNG = Buchungsart.ANRECHNUNG
ERLASS = Buchungsart.ERLASS
HF = "hauptforderung"


def hauptforderung(*regeln: Zinsregel) -> Bestandteil:
    return Bestandteil(HF, Bestandteilart.HAUPTFORDERUNG, D("1000.00"), regeln)


ZEHN_PROZENT = Zinsregel(Zinsregeltyp.FEST, ab=T(2025, 1, 1), satz=D("10"))


def rechner(
    bestandteil: Bestandteil,
    zahlungen: Sequence[Zahlung] = (),
    erlasse: Sequence[Erlass] = (),
) -> Callable[[date], Ergebnis]:
    """Die Berechnung zu einem Stichtag, wie ``festschreiben`` sie aufruft."""

    def berechne_zum(tag: date) -> Ergebnis:
        return berechne(Aktenparameter(), [bestandteil], zahlungen, tag, REIHE, erlasse)

    return berechne_zum


def zeilen(posten: Sequence[Festschreibungsposten]) -> list[tuple[object, ...]]:
    return [
        (
            p.stichtag,
            p.art,
            p.korrigiert,
            p.konto if isinstance(p.konto, Gegenkonto) else (p.konto.kennung, p.konto.zinsregel),
            p.betrag,
        )
        for p in posten
    ]


def test_zinsen_des_zeitraums_soll_zinsaufwand_haben_zinskonto() -> None:
    """Kap. 4.3: 01.01. bis 31.01. sind 31 Tage, 1000 x 10 % x 31 / 365 = 8,493… → 8,49 €."""
    gebucht = festschreiben(T(2025, 1, 31), [], rechner(hauptforderung(ZEHN_PROZENT)), [], [HF])
    assert zeilen(gebucht) == [
        (T(2025, 1, 31), ZINSLAUF, None, (HF, 0), D("-8.49")),
        (T(2025, 1, 31), ZINSLAUF, None, Gegenkonto.ZINSAUFWAND, D("8.49")),
    ]


def test_angebrochener_abschnitt_ist_keine_korrektur() -> None:
    """Kap. 5.2 Schritt 7: bis 15.01. 4,109… → 4,11 €; bis 31.01. 8,49 €, also 4,38 € im zweiten
    Zeitraum, ohne Korrekturbuchung."""
    berechne_zum = rechner(hauptforderung(ZEHN_PROZENT))
    erste = festschreiben(T(2025, 1, 15), [], berechne_zum, [], [HF])
    zweite = festschreiben(T(2025, 1, 31), [T(2025, 1, 15)], berechne_zum, erste, [HF])
    assert [p.betrag for p in erste] == [D("-4.11"), D("4.11")]
    assert zeilen(zweite) == [
        (T(2025, 1, 31), ZINSLAUF, None, (HF, 0), D("-4.38")),
        (T(2025, 1, 31), ZINSLAUF, None, Gegenkonto.ZINSAUFWAND, D("4.38")),
    ]


def test_jede_zinsregel_bucht_auf_ihr_zinskonto() -> None:
    """Kap. 4.2: ab 01.02. 5 %: 1000 x 5 % x 28 / 365 = 3,835… → 3,84 €."""
    bestandteil = hauptforderung(
        Zinsregel(Zinsregeltyp.FEST, ab=T(2025, 1, 1), bis=T(2025, 1, 31), satz=D("10")),
        Zinsregel(Zinsregeltyp.FEST, ab=T(2025, 2, 1), satz=D("5")),
    )
    gebucht = festschreiben(T(2025, 2, 28), [], rechner(bestandteil), [], [HF])
    assert zeilen(gebucht) == [
        (T(2025, 2, 28), ZINSLAUF, None, (HF, 0), D("-8.49")),
        (T(2025, 2, 28), ZINSLAUF, None, (HF, 1), D("-3.84")),
        (T(2025, 2, 28), ZINSLAUF, None, Gegenkonto.ZINSAUFWAND, D("12.33")),
    ]


def test_nachtraegliche_zahlung_ergibt_eine_korrekturbuchung() -> None:
    """Kap. 5.2 Schritt 7: Die Berechnung bleibt maßgeblich, gebuchte Beträge werden abgezogen;
    die Differenz bucht die nächste Festschreibung je Zeitraum und Art."""
    ohne_zinsen = hauptforderung()
    erste = festschreiben(T(2025, 1, 31), [], rechner(ohne_zinsen), [], [HF])
    assert erste == ()
    spaeter = rechner(ohne_zinsen, [Zahlung(T(2025, 1, 15), D("100.00"))])
    zweite = festschreiben(T(2025, 2, 28), [T(2025, 1, 31)], spaeter, erste, [HF])
    assert zeilen(zweite) == [
        (T(2025, 2, 28), ANRECHNUNG, T(2025, 1, 31), (HF, None), D("100.00")),
        (T(2025, 2, 28), ANRECHNUNG, T(2025, 1, 31), Gegenkonto.ZAHLUNGEN, D("-100.00")),
    ]
    # Eine dritte Festschreibung findet nichts mehr zu korrigieren.
    dritte = festschreiben(
        T(2025, 3, 31), [T(2025, 1, 31), T(2025, 2, 28)], spaeter, erste + zweite, [HF]
    )
    assert dritte == ()


def test_erlass_soll_bestandteile_haben_erlass() -> None:
    """Kap. 4.3, E-58: Soll auf dem Bestandteil und dem Zinskonto, Haben auf dem Konto Erlass."""
    berechne_zum = rechner(
        hauptforderung(ZEHN_PROZENT), erlasse=[Erlass(T(2025, 1, 31), Erlassumfang.REST)]
    )
    gebucht = festschreiben(T(2025, 2, 28), [], berechne_zum, [], [HF])
    assert [p for p in zeilen(gebucht) if p[1] is ERLASS] == [
        (T(2025, 2, 28), ERLASS, None, (HF, None), D("1000.00")),
        (T(2025, 2, 28), ERLASS, None, (HF, 0), D("8.49")),
        (T(2025, 2, 28), ERLASS, None, Gegenkonto.ERLASS, D("-1008.49")),
    ]


def test_stichtag_nach_der_vorigen_festschreibung() -> None:
    with pytest.raises(ValueError, match="nach dem der vorigen"):
        festschreiben(T(2025, 1, 31), [T(2025, 1, 31)], rechner(hauptforderung()), [], [HF])


def test_summe_je_art_ist_null() -> None:
    posten = festschreiben(
        T(2025, 6, 30),
        [],
        rechner(hauptforderung(ZEHN_PROZENT), [Zahlung(T(2025, 3, 1), D("300.00"))]),
        [],
        [HF],
    )
    for art in Buchungsart:
        assert sum((p.betrag for p in posten if p.art is art), D(0)) == 0
    assert Bestandteilkonto(HF, None) in {p.konto for p in posten}
