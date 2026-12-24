# SPDX-License-Identifier: AGPL-3.0-or-later
"""Welche Teile einer Forderung nicht mehr offen sind (Fachkonzept Kap. 5.5, E-70)."""

from datetime import date
from decimal import Decimal

import pytest

from app.kern.stammdaten import lade_basiszinsreihe, lade_feiertagskalender
from app.module.forderungen.erledigung import Erledigung, erledigt
from app.rechenwerk import (
    Aktenparameter,
    Bestandteil,
    Bestandteilart,
    Erlass,
    Erlassumfang,
    Tageszaehlung,
    Zahlung,
    Zinsregel,
    Zinsregeltyp,
)
from app.rechenwerk.berechnung import berechne
from app.rechenwerk.verjaehrung import Pruefpunkte, frueheste_verjaehrung

STICHTAG = date(2025, 12, 31)
TAG = date(2023, 1, 1)
# Zehn Prozent auf 1.000 Euro: je Jahr 100,00 Euro, im Schaltjahr 2024 bei act_365 100,27 Euro.
TEIL = Bestandteil(
    "Darlehen",
    Bestandteilart.HAUPTFORDERUNG,
    Decimal(1000),
    [Zinsregel(Zinsregeltyp.FEST, ab=TAG, satz=Decimal(10))],
    entstanden_am=TAG,
    faellig_am=TAG,
)
JAHRE = [f"Darlehen: Zinsen {jahr}" for jahr in (2023, 2024, 2025)]


def rechne(
    *zahlungen: tuple[date, str],
    verzicht: tuple[date, str] | None = None,
    zaehlung: Tageszaehlung = Tageszaehlung.ACT_365,
) -> dict[str, Erledigung]:
    parameter = Aktenparameter(tageszaehlung=zaehlung)
    gezahlt = [Zahlung(tag, Decimal(betrag)) for tag, betrag in zahlungen]
    erlasse = [Erlass(verzicht[0], Erlassumfang.BETRAG, Decimal(verzicht[1]))] if verzicht else []
    ergebnis = berechne(parameter, [TEIL], gezahlt, STICHTAG, lade_basiszinsreihe(), erlasse)
    verjaehrung, _ = frueheste_verjaehrung(
        [TEIL],
        [],
        STICHTAG,
        lade_feiertagskalender(),
        "SH",
        Pruefpunkte(),
        abschnitte=ergebnis.abschnitte,
        anrechnungen=ergebnis.anrechnungen,
    )
    assert [v.eintrag.gegenstand for v in verjaehrung] == ["Darlehen", *JAHRE]
    return dict(erledigt(verjaehrung, [TEIL], ergebnis, zaehlung))


def test_ohne_zahlung_ist_alles_offen() -> None:
    assert rechne() == {}


@pytest.mark.parametrize("zaehlung", [Tageszaehlung.ACT_365, Tageszaehlung.DREISSIG_360])
def test_aelteste_zinsen_sind_zuerst_getilgt(zaehlung: Tageszaehlung) -> None:
    """Genau das erste Jahr ist bezahlt; ein Cent weniger lässt es offen."""
    tag = date(2024, 12, 31)
    assert rechne((tag, "100.00"), zaehlung=zaehlung) == {JAHRE[0]: Erledigung.BEZAHLT}
    assert rechne((tag, "99.99"), zaehlung=zaehlung) == {}


def test_verzicht_statt_zahlung() -> None:
    """Das erste Jahr ist bezahlt, das zweite zum Teil bezahlt und im Übrigen erlassen."""
    ergebnis = rechne((date(2024, 12, 31), "150.00"), verzicht=(date(2024, 12, 31), "50.27"))
    assert ergebnis == {JAHRE[0]: Erledigung.BEZAHLT, JAHRE[1]: Erledigung.ERLEDIGT}


def test_bezahlte_hauptforderung_mit_offenen_zinsen_danach() -> None:
    """Zinsen, die vor der Tilgung entstanden sind, gelten mit ihr als bezahlt."""
    ergebnis = rechne((date(2023, 12, 31), "600.00"), (date(2024, 12, 31), "500.00"))
    assert ergebnis[JAHRE[0]] is Erledigung.BEZAHLT
    assert ergebnis[JAHRE[1]] is Erledigung.BEZAHLT
    assert "Darlehen" not in ergebnis
