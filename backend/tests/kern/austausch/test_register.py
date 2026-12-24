# SPDX-License-Identifier: AGPL-3.0-or-later
"""Register und Meldungen der Schnittstellen zwischen Modulen (Fachkonzept Kap. 4.6, E-72)."""

from datetime import date
from decimal import Decimal
from typing import cast

import pytest

from app.kern.austausch import (
    Blick,
    ErwarteteZahlung,
    Lage,
    Lagequelle,
    Register,
    Zahlungsrichtung,
    vermoegenslage,
)

TAG = date(2026, 12, 24)
NIEMAND = cast("Blick", None)


def nichts(_blick: Blick, _tag: date) -> Lage | None:
    return None


def quelle(kennung: str, reihenfolge: int = 1, wert: Lage | None = None) -> Lagequelle:
    return Lagequelle(kennung, kennung, reihenfolge, (lambda _b, _t: wert) if wert else nichts)


def test_reihenfolge_dann_kennung() -> None:
    register = Register[Lagequelle]()
    for eintrag in (quelle("c.x", 1), quelle("b.x", 2), quelle("a.x", 2)):
        register.melde_an(eintrag)
    assert [q.kennung for q in register.alle()] == ["c.x", "a.x", "b.x"]


def test_gleiche_anmeldung_ist_harmlos_andere_nicht() -> None:
    register = Register[Lagequelle]()
    register.melde_an(quelle("a.x"))
    register.melde_an(quelle("a.x"))
    with pytest.raises(ValueError, match="schon etwas anderes"):
        register.melde_an(quelle("a.x", 2))
    assert len(register.alle()) == 1


@pytest.mark.parametrize("kennung", ["ohnepunkt", "Gross.x", "a.b.c", ""])
def test_kennung_mit_falscher_form(kennung: str) -> None:
    with pytest.raises(ValueError, match="Kennung"):
        Register[Lagequelle]().melde_an(quelle(kennung))


def test_vermoegenslage_laesst_module_ohne_daten_weg() -> None:
    register = Register[Lagequelle]()
    register.melde_an(quelle("a.leer"))
    register.melde_an(quelle("b.null", 2, Lage(Decimal(0))))
    register.melde_an(quelle("c.schuld", 3, Lage(Decimal("-12.50"), "Hinweis")))
    zeilen = vermoegenslage(NIEMAND, TAG, register)
    assert [(z.kennung, z.lage.betrag) for z in zeilen] == [
        ("b.null", Decimal(0)),
        ("c.schuld", Decimal("-12.50")),
    ]


@pytest.mark.parametrize("betrag", [Decimal(0), Decimal("-1")])
def test_erwartete_zahlung_ist_positiv(betrag: Decimal) -> None:
    with pytest.raises(ValueError, match="positiv"):
        ErwarteteZahlung(TAG, betrag, Zahlungsrichtung.AUSGANG, "Muster Inkasso")
