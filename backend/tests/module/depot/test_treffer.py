# SPDX-License-Identifier: AGPL-3.0-or-later
"""Reihenfolge der Treffer einer Kursquelle (Fachkonzept Kap. 5.7, E-81). Alles ist erfunden."""

from app.module.depot.kursabruf.quelle import Treffer
from app.module.depot.kursabruf.treffer import ordne


def treffer(kuerzel: str | None, boerse: str, waehrung: str | None) -> Treffer:
    kennung = f"{kuerzel}.{boerse}"
    return Treffer(kennung, "Muster AG", boerse, waehrung, kuerzel=kuerzel)


FREMDES = treffer("ABCDY", "US", "USD")
NUR_KUERZEL = treffer("abcd", "XX", "EUR")
WIE_IM_AUSZUG = treffer("ABCD", "US", "usd")
OHNE_WAEHRUNG = treffer("ABCD", "YY", None)
EURO = treffer("QRS", "XX", "EUR")


def test_kuerzel_und_waehrung_dann_kuerzel_dann_die_quelle() -> None:
    alle = [FREMDES, NUR_KUERZEL, EURO, OHNE_WAEHRUNG, WIE_IM_AUSZUG]
    geordnet = ordne(alle, {"ABCD": {"USD"}})
    assert [g.treffer for g in geordnet] == [
        WIE_IM_AUSZUG,
        NUR_KUERZEL,
        OHNE_WAEHRUNG,
        FREMDES,
        EURO,
    ]
    assert [(g.kuerzel_passt, g.waehrung_passt) for g in geordnet] == [
        (True, True),
        (True, False),
        (True, None),
        (False, True),
        (False, False),
    ]


def test_ohne_auszug_euro_zuerst() -> None:
    geordnet = ordne([FREMDES, NUR_KUERZEL, WIE_IM_AUSZUG, EURO], {})
    assert [g.treffer for g in geordnet] == [NUR_KUERZEL, EURO, FREMDES, WIE_IM_AUSZUG]
    assert {(g.kuerzel_passt, g.waehrung_passt) for g in geordnet} == {(None, None)}


def test_pence_sind_pfund_und_jedes_kuerzel_hat_seine_waehrung() -> None:
    pence, anderes = treffer("ABCD", "LN", "GBX"), treffer("WXYZ", "LN", "GBP")
    geordnet = ordne([anderes, pence], {"ABCD": {"GBP"}, "WXYZ": {"USD"}})
    assert [g.treffer for g in geordnet] == [pence, anderes]
    assert [g.waehrung_passt for g in geordnet] == [True, False]
