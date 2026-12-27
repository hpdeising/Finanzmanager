# SPDX-License-Identifier: AGPL-3.0-or-later
"""Kursabruf ohne Datenbank und ohne Netz: Adressen, Fundstellen, Zahlen, Prüfung der Kurse
(Fachkonzept Kap. 5.7, 11.1; E-73). Alle Daten sind erfunden."""

from contextlib import suppress
from datetime import date
from decimal import Decimal
from typing import Any

import pytest
from hypothesis import given
from hypothesis import strategies as st

from app.module.depot.bestand import ist_sprung
from app.module.depot.db import Quellenart
from app.module.depot.kursabruf.eigene import deute, pruefe_fundstelle, pruefe_vorlage
from app.module.depot.kursabruf.fehler import MELDUNGEN, Abrufart, KursabrufError
from app.module.depot.kursabruf.lauf import letzter_werktag, pruefe_kurse
from app.module.depot.kursabruf.quelle import (
    Fundstellen,
    Quellenzugang,
    Tageskurs,
    als_dezimalzahl,
    als_tag,
)

TAG = date(2025, 6, 11)
VON = date(2025, 6, 1)


# --- Adresse und Fundstellen --------------------------------------------------------------------


@pytest.mark.parametrize(
    "vorlage",
    [
        "https://kurse.example/{isin}",
        "https://kurse.example:8443/tag?papier={kennung}&key={schluessel}",
        "http://dienst.example?isin={isin}",
    ],
)
def test_vorlage_passt(vorlage: str) -> None:
    assert pruefe_vorlage(f" {vorlage} ") == vorlage


@pytest.mark.parametrize(
    "vorlage",
    [
        "",
        "https://kurse.example/fest",
        "https://{isin}.example/kurs",
        "https://kurse.example{isin}/kurs",
        "https://kurse.example/{isin}/{name}",
        "https://kurse.example/{isin}/{",
        "https://kurse.example/{schluessel}",
        "https://a:b@kurse.example/{isin}",
        "https://kurse.example/{isin}#oben",
        "https://kurse.example/{isin} x",
        "ftp://kurse.example/{isin}",
        "kurse.example/{isin}",
        "https://kurse.example/{isin}" + "x" * 1000,
    ],
)
def test_vorlage_abgelehnt(vorlage: str) -> None:
    with pytest.raises(ValueError, match=r".") as fehler:
        pruefe_vorlage(vorlage)
    assert "kurse.example" not in str(fehler.value)


@pytest.mark.parametrize("pfad", ["", " ", "a..b", ".a", "a.", "*.a.*", "x" * 201, "a\nb"])
def test_fundstelle_abgelehnt(pfad: str) -> None:
    with pytest.raises(ValueError, match="Kurs"):
        pruefe_fundstelle(pfad, "Kurs")


def deutung(antwort: object, tag: str, kurs: str, waehrung: str) -> list[Tageskurs]:
    return deute(
        antwort, Quellenzugang(Quellenart.EIGENE, "", None, Fundstellen(tag, kurs, waehrung))
    )


def test_ein_kurs() -> None:
    antwort = {"stand": {"datum": "2025-06-10T17:30:00Z", "werte": [Decimal("12.5"), "EUR"]}}
    assert deutung(antwort, "stand.datum", "stand.werte.0", "stand.werte.1") == [
        Tageskurs(date(2025, 6, 10), Decimal("12.5"), "EUR")
    ]


def test_mehrere_kurse_mit_einer_waehrung() -> None:
    antwort = {
        "waehrung": "EUR",
        "tage": [{"d": "2025-06-09", "k": "1.10"}, {"d": "2025-06-10", "k": 2}],
    }
    kurse = deutung(antwort, "tage.*.d", "tage.*.k", "waehrung")
    assert [(k.tag.day, k.kurs) for k in kurse] == [(9, Decimal("1.10")), (10, Decimal(2))]
    assert deutung([], "*.d", "*.k", "*.w") == []


@pytest.mark.parametrize(
    "antwort",
    [
        None,
        [],
        {},
        {"d": "2025-06-10", "k": "1"},  # keine Währung
        {"d": "10.06.2025", "k": "1", "w": "EUR"},
        {"d": "2025-02-30", "k": "1", "w": "EUR"},
        {"d": "20250610xx", "k": "1", "w": "EUR"},
        {"d": "2025-06-10", "k": "1,5", "w": "EUR"},
        {"d": "2025-06-10", "k": True, "w": "EUR"},
        {"d": "2025-06-10", "k": None, "w": "EUR"},
        {"d": "2025-06-10", "k": "1e5", "w": "EUR"},
        {"d": "2025-06-10", "k": {"x": 1}, "w": "EUR"},
    ],
)
def test_kaputte_antwort(antwort: Any) -> None:
    with pytest.raises(KursabrufError) as fehler:
        deutung(antwort, "d", "k", "w")
    assert fehler.value.art is Abrufart.ANTWORT


def test_doppelter_tag_und_ungleiche_listen() -> None:
    doppelt = {"t": ["2025-06-10", "2025-06-10"], "k": [1, 2], "w": "EUR"}
    ungleich = {"t": ["2025-06-09", "2025-06-10"], "k": [1], "w": "EUR"}
    for antwort in (doppelt, ungleich):
        with pytest.raises(KursabrufError):
            deutung(antwort, "t.*", "k.*", "w")


@given(st.recursive(st.none() | st.booleans() | st.integers() | st.text(), st.lists, max_leaves=5))
def test_jeder_wert_ergibt_zahl_oder_fehler(wert: Any) -> None:
    for lies in (als_dezimalzahl, als_tag):
        with suppress(KursabrufError):
            lies(wert)


# --- Regeln für Kurse ---------------------------------------------------------------------------


def pruefe(*kurse: Tageskurs) -> tuple[dict[date, Decimal], int]:
    return pruefe_kurse(kurse, von=VON, bis=TAG, tag=TAG)


def test_zukunft_null_und_negativ_zaehlen_als_verworfen() -> None:
    gut, verworfen = pruefe(
        Tageskurs(TAG, Decimal("12.123456789")),
        Tageskurs(date(2025, 6, 12), Decimal(12)),
        Tageskurs(date(2025, 6, 10), Decimal(0)),
        Tageskurs(date(2025, 6, 9), Decimal(-1)),
        Tageskurs(date(2025, 6, 8), Decimal("0.000000001")),
        Tageskurs(date(2025, 6, 7), Decimal(10) ** 11),
        Tageskurs(date(2025, 5, 31), Decimal(5)),  # nicht gefragt
    )
    assert (gut, verworfen) == ({TAG: Decimal("12.12345679")}, 5)


def test_andere_waehrung_wird_benannt() -> None:
    with pytest.raises(KursabrufError, match="nennt Kurse in USD"):
        pruefe(Tageskurs(TAG, Decimal(1), "USD"))
    with pytest.raises(KursabrufError) as fehler:
        pruefe(Tageskurs(TAG, Decimal(1), "<b>x"))
    assert str(fehler.value) == MELDUNGEN[Abrufart.WAEHRUNG]


@pytest.mark.parametrize(
    ("voriger", "kurs", "auffaellig"),
    [
        ("100", "125", True),
        ("100", "124.99", False),
        ("100", "75", True),
        ("100", "75.01", False),
        ("0", "5", False),
    ],
)
def test_sprung_ab_einem_viertel(voriger: str, kurs: str, auffaellig: bool) -> None:
    assert ist_sprung(Decimal(voriger), Decimal(kurs)) is auffaellig


def test_letzter_werktag() -> None:
    assert letzter_werktag(TAG) == TAG
    assert letzter_werktag(date(2025, 6, 8)) == date(2025, 6, 6)  # Sonntag
    assert letzter_werktag(date(2025, 6, 7)) == date(2025, 6, 6)
