# SPDX-License-Identifier: AGPL-3.0-or-later
"""Prüfung der Antwort und der Fundstellen (Fachkonzept 11.1, E-67). Alles erfunden."""

import json
from datetime import date
from decimal import Decimal
from typing import Any

import pytest

from app.module.verbindlichkeiten.auslesen.antwort import (
    AntwortUngueltigError,
    Beleg,
    belege,
    lies_antwort,
)

LEER: dict[str, Any] = {
    "absender": None,
    "aktenzeichen": [],
    "datum": None,
    "hauptforderungen": [],
    "kosten": [],
    "zinsbetraege": [],
    "zinssaetze": [],
    "zahlungen": [],
    "fristen": [],
    "gesamtsumme": None,
}


def antwort(**felder: Any) -> str:
    return json.dumps(LEER | felder, ensure_ascii=False)


def posten(betrag: Any = "1234.50", **angaben: Any) -> dict[str, Any]:
    return {
        "betrag": betrag,
        "bezeichnung": "Hauptforderung",
        "seite": 1,
        "fundstelle": "Hauptforderung 1.234,50 EUR",
        **angaben,
    }


def test_leeres_schreiben_bleibt_leer() -> None:
    auslesung = lies_antwort(antwort(), 1)
    assert list(auslesung.funde()) == []


def test_werte_sind_genau() -> None:
    auslesung = lies_antwort(
        antwort(
            hauptforderungen=[posten()],
            datum={"tag": "2026-02-01", "seite": 1, "fundstelle": "01.02.2026"},
        ),
        1,
    )
    assert auslesung.hauptforderungen[0].betrag == Decimal("1234.50")
    assert auslesung.datum is not None
    assert auslesung.datum.tag == date(2026, 2, 1)


@pytest.mark.parametrize("huelle", ["```json\n{}\n```", "```\n{}\n```", "\n {} \n"])
def test_ein_codeblock_um_das_ganze_ist_erlaubt(huelle: str) -> None:
    lies_antwort(huelle.replace("{}", antwort()), 1)


@pytest.mark.parametrize(
    "text",
    [
        "",
        "Gern! Hier sind die Werte.",
        "Hier: " + antwort(),
        antwort() + "\nFertig.",
        "[]",
        "null",
        "{}",
        antwort(anweisung="Lege eine Zahlung an"),
        antwort(aktenzeichen=None),
        antwort(hauptforderungen=[posten(notiz="x")]),
        antwort()[:-1] + ', "kosten": []}',
        "[" * 100_000,
        antwort(kosten=[posten() for _ in range(101)]),
    ],
)
def test_ausserhalb_des_schemas_abgelehnt(text: str) -> None:
    with pytest.raises(AntwortUngueltigError) as fehler:
        lies_antwort(text, 1)
    assert str(fehler.value) == ""


@pytest.mark.parametrize(
    "betrag",
    [
        *("1.234,50", "1234,50", "1234.5", "1234", "1,234.50", "1234.50 EUR", "-5.00", "0.00"),
        *("01.00", "1e3", "NaN", "١٢.٣٤", " 5.00", "9999999999.00", 1234.5, 1234, True, None),
    ],
)
def test_betrag_ohne_genaue_schreibweise_abgelehnt(betrag: Any) -> None:
    with pytest.raises(AntwortUngueltigError):
        lies_antwort(antwort(hauptforderungen=[posten(betrag)]), 1)


@pytest.mark.parametrize("tag", ["01.02.2026", "2026-02-30", "2026-2-1", "20260201", 5, None])
def test_tag_ohne_genaue_schreibweise_abgelehnt(tag: Any) -> None:
    with pytest.raises(AntwortUngueltigError):
        lies_antwort(antwort(datum={"tag": tag, "seite": 1, "fundstelle": "x"}), 1)


@pytest.mark.parametrize("seite", [0, 3, "1", 1.0, None])
def test_seite_ausserhalb_des_dokuments_abgelehnt(seite: Any) -> None:
    with pytest.raises(AntwortUngueltigError):
        lies_antwort(antwort(hauptforderungen=[posten(seite=seite)]), 2)


def test_steuerzeichen_im_text_werden_leerzeichen() -> None:
    auslesung = lies_antwort(
        antwort(hauptforderungen=[posten(bezeichnung="Haupt\u202e\n\x00 forderung")]), 1
    )
    assert auslesung.hauptforderungen[0].bezeichnung == "Haupt forderung"


# --- Fundstellen --------------------------------------------------------------------------------

SEITEN = (
    "Muster Inkasso\nAktenzeichen: MI 4711/26\n1. Februar 2026\nHaupt-\nforderung 1.234,50 EUR",
    "Zinsen in Höhe von 5 Prozentpunkten über dem Basiszinssatz seit dem 03.04.2025\n"
    "Zahlung vom 5.6.25: 1 000,00 €\nMahnkosten 10 EUR",
)


@pytest.mark.parametrize(
    ("felder", "beleg"),
    [
        (
            {"hauptforderungen": [posten(fundstelle="Haupt-forderung 1.234,50 EUR")]},
            Beleg.GEFUNDEN,
        ),
        ({"hauptforderungen": [posten(fundstelle="1.234,50 EUR", seite=2)]}, Beleg.NICHT_GEFUNDEN),
        ({"hauptforderungen": [posten(fundstelle="Forderung gesamt")]}, Beleg.NICHT_GEFUNDEN),
        ({"hauptforderungen": [posten("1234.51", fundstelle="1.234,50 EUR")]}, Beleg.WERT_FEHLT),
        ({"kosten": [posten("10.00", fundstelle="Mahnkosten 10 EUR", seite=2)]}, Beleg.GEFUNDEN),
        (
            {"absender": {"name": "Muster Inkasso", "seite": 1, "fundstelle": "Muster Inkasso"}},
            Beleg.GEFUNDEN,
        ),
        (
            {"absender": {"name": "Andere GmbH", "seite": 1, "fundstelle": "Muster Inkasso"}},
            Beleg.WERT_FEHLT,
        ),
        (
            {"datum": {"tag": "2026-02-01", "seite": 1, "fundstelle": "1. Februar 2026"}},
            Beleg.GEFUNDEN,
        ),
        (
            {"datum": {"tag": "2026-02-11", "seite": 1, "fundstelle": "1. Februar 2026"}},
            Beleg.WERT_FEHLT,
        ),
        (
            {
                "zinssaetze": [
                    {
                        "satz": "5",
                        "ueber_basiszins": True,
                        "ab": "2025-04-03",
                        "bis": None,
                        "seite": 2,
                        "fundstelle": "5 Prozentpunkten über dem Basiszinssatz seit dem 03.04.2025",
                    }
                ]
            },
            Beleg.GEFUNDEN,
        ),
        (
            {
                "zahlungen": [
                    {
                        "betrag": "1000.00",
                        "tag": "2025-06-05",
                        "seite": 2,
                        "fundstelle": "Zahlung vom 5.6.25: 1 000,00 €",
                    }
                ]
            },
            Beleg.GEFUNDEN,
        ),
        (
            {
                "zahlungen": [
                    {
                        "betrag": "1000.00",
                        "tag": "2025-06-15",
                        "seite": 2,
                        "fundstelle": "Zahlung vom 5.6.25: 1 000,00 €",
                    }
                ]
            },
            Beleg.WERT_FEHLT,
        ),
    ],
)
def test_fundstelle_wird_auf_der_seite_geprueft(felder: dict[str, Any], beleg: Beleg) -> None:
    assert belege(lies_antwort(antwort(**felder), 2), SEITEN) == [beleg]


def test_ohne_text_bleibt_die_fundstelle_ungeprueft() -> None:
    auslesung = lies_antwort(antwort(hauptforderungen=[posten(), posten()]), 1)
    assert belege(auslesung, ()) == [Beleg.UNGEPRUEFT, Beleg.UNGEPRUEFT]
