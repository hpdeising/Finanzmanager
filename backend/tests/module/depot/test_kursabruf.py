# SPDX-License-Identifier: AGPL-3.0-or-later
"""Kursabruf ohne Datenbank und ohne Netz: Adressen, Fundstellen, Zahlen, Prüfung der Kurse
(Fachkonzept Kap. 5.7, 11.1; E-73). Alle Daten sind erfunden."""

from contextlib import suppress
from datetime import date
from decimal import Decimal
from typing import Any
from uuid import uuid4

import pytest
from hypothesis import given
from hypothesis import strategies as st

from app.module.depot.bestand import ist_sprung
from app.module.depot.db import Quellenart
from app.module.depot.kursabruf import eodhd, gemerkt
from app.module.depot.kursabruf.eigene import deute, pruefe_fundstelle, pruefe_vorlage
from app.module.depot.kursabruf.fehler import Abrufart, KursabrufError
from app.module.depot.kursabruf.lauf import Geprueft, letzter_werktag, pruefe_kurse
from app.module.depot.kursabruf.quelle import (
    Fundstellen,
    Quellenzugang,
    Tageskurs,
    Treffer,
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
        "https://kurse.example/{isin}?ab={von}&bis={bis}",
        "https://kurse.example/{kennung}?p1={von_unix}&p2={bis_unix}",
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
        "https://kurse.example/{von}/{bis}",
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
        {"d": None, "k": "1", "w": "EUR"},
        {"d": 20250610, "k": "1", "w": "EUR"},  # kein Zeitpunkt, sondern ein Datum ohne Striche
        {"d": "20250610", "k": "1", "w": "EUR"},
        {"d": 1749556800000, "k": "1", "w": "EUR"},  # Millisekunden
        {"d": True, "k": "1", "w": "EUR"},
        {"d": "2025-06-10", "k": "1e5", "w": "EUR"},
        {"d": "2025-06-10", "k": {"x": 1}, "w": "EUR"},
    ],
)
def test_kaputte_antwort(antwort: Any) -> None:
    with pytest.raises(KursabrufError) as fehler:
        deutung(antwort, "d", "k", "w")
    assert fehler.value.art is Abrufart.ANTWORT


@pytest.mark.parametrize(
    ("sekunden", "tag"),
    [
        (1749506399, date(2025, 6, 9)),  # 23:59:59 Uhr Sommerzeit
        (1749506400, date(2025, 6, 10)),  # 0 Uhr Sommerzeit, in UTC noch der Vortag
        (1736463599, date(2025, 1, 9)),  # 23:59:59 Uhr Winterzeit
        (1736463600, date(2025, 1, 10)),
        ("1749506400", date(2025, 6, 10)),
        (Decimal("1749506400.75"), date(2025, 6, 10)),
    ],
)
def test_unix_zeit_zaehlt_in_der_zeitzone_der_installation(sekunden: object, tag: date) -> None:
    assert als_tag(sekunden) == tag


def test_null_als_kurs_wird_uebergangen() -> None:
    """Auch, wenn derselbe Tag sonst doppelt wäre oder das Datum fehlt."""
    antwort = {
        "zeit": [1749506400, 1749592800, 1749596400, None],
        "schluss": [Decimal("1.5"), None, 2, None],
        "waehrung": "EUR",
    }
    assert deutung(antwort, "zeit.*", "schluss.*", "waehrung") == [
        Tageskurs(date(2025, 6, 10), Decimal("1.5"), "EUR"),
        Tageskurs(date(2025, 6, 11), Decimal(2), "EUR"),
    ]
    assert deutung({"d": "2025-06-10", "k": None, "w": "EUR"}, "d", "k", "w") == []


def test_eodhd_ueberspringt_und_zaehlt_einzelne_eintraege() -> None:
    """Ein Hinweis neben den Kursen verwirft sie nicht; ohne lesbaren Kurs ist es ein Fehler."""
    gut = {"date": "2025-06-10", "close": Decimal("9.5")}
    rest: list[Any] = [
        {"hinweis": "erfunden"},
        {"date": "2025-06-09"},
        {"date": "2025-06-09", "close": None},
        {"date": None, "close": 1},
        "Text",
    ]
    antwort = eodhd.deute([*rest, gut])
    assert antwort.kurse == [Tageskurs(date(2025, 6, 10), Decimal("9.5"))]
    assert antwort.unlesbar == len(rest)
    assert eodhd.deute([]).kurse == []
    with pytest.raises(KursabrufError) as fehler:
        eodhd.deute(rest)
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


def pruefe(*kurse: Tageskurs, erwartet: str | None = "EUR") -> Geprueft:
    return pruefe_kurse(kurse, von=VON, bis=TAG, tag=TAG, erwartet=erwartet)


def test_zukunft_null_und_negativ_zaehlen_als_verworfen() -> None:
    geprueft = pruefe(
        Tageskurs(TAG, Decimal("12.123456789")),
        Tageskurs(date(2025, 6, 12), Decimal(12)),
        Tageskurs(date(2025, 6, 10), Decimal(0)),
        Tageskurs(date(2025, 6, 9), Decimal(-1)),
        Tageskurs(date(2025, 6, 8), Decimal("0.000000001")),
        Tageskurs(date(2025, 6, 7), Decimal(10) ** 11),
        Tageskurs(date(2025, 5, 31), Decimal(5)),  # nicht gefragt
    )
    assert geprueft == Geprueft({TAG: Decimal("12.12345679")}, "EUR", 5)


def test_fremde_waehrung_bleibt_ungerundet() -> None:
    """Gerundet wird erst in Euro; was die Datenbank nicht genau aufnimmt, zählt als verworfen."""
    genau = Decimal("141.12345678901234567")
    geprueft = pruefe(
        Tageskurs(TAG, genau, "usd"),
        Tageskurs(VON, Decimal("1E-21"), "USD"),
        erwartet=None,
    )
    assert geprueft == Geprueft({TAG: genau}, "USD", 1)
    # Nennt die Antwort keine Währung, gilt die der Kennung.
    assert pruefe(Tageskurs(TAG, genau), erwartet="USD").waehrung == "USD"


def test_andere_waehrung_als_erwartet() -> None:
    with pytest.raises(KursabrufError) as fehler:
        pruefe(Tageskurs(TAG, Decimal(1), "USD"))
    assert fehler.value.art is Abrufart.WAEHRUNG_ANDERS
    assert "Kurse in US-Dollar (USD), erwartet ist Euro (EUR)" in str(fehler.value)
    with pytest.raises(KursabrufError) as fehler:  # zwei in einer Antwort
        pruefe(Tageskurs(TAG, Decimal(1), "USD"), Tageskurs(VON, Decimal(1), "EUR"), erwartet=None)
    assert fehler.value.art is Abrufart.WAEHRUNG_ANDERS


@pytest.mark.parametrize("kuerzel", ["ZAC", "ILA", "GBp", "GBP ", "Eur", "XXX", "<b>x", ""])
def test_unbekanntes_kuerzel(kuerzel: str) -> None:
    """``GBp`` heißt mancherorts Pence; als Pfund wäre der Kurs hundertmal zu hoch."""
    with pytest.raises(KursabrufError) as fehler:
        pruefe(Tageskurs(TAG, Decimal(1), kuerzel), erwartet=None)
    assert fehler.value.art is Abrufart.WAEHRUNG
    assert "<" not in str(fehler.value)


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


# --- Gemerkte Treffer ---------------------------------------------------------------------------


def test_treffer_gelten_kurz_je_person_und_quelle(monkeypatch: pytest.MonkeyPatch) -> None:
    uhr = [1000]
    monkeypatch.setattr(gemerkt, "_jetzt", lambda: uhr[0])
    erika, max_ = uuid4(), uuid4()
    treffer = Treffer("TESTW.XX", "Welt", "XX", "EUR")
    gemerkt.merke(erika, Quellenart.EODHD, [treffer])
    assert gemerkt.gemerkter(erika, Quellenart.EODHD, "TESTW.XX") == treffer
    assert gemerkt.gemerkter(erika, Quellenart.EIGENE, "TESTW.XX") is None
    assert gemerkt.gemerkter(erika, Quellenart.EODHD, "TESTW.YY") is None
    assert gemerkt.gemerkter(erika, Quellenart.EODHD, None) is None
    assert gemerkt.gemerkter(max_, Quellenart.EODHD, "TESTW.XX") is None
    uhr[0] += gemerkt.GILT_SEKUNDEN
    assert gemerkt.gemerkter(max_, Quellenart.EODHD, "TESTW.XX") is None
    assert erika not in gemerkt._GEMERKT  # pyright: ignore[reportPrivateUsage]


def test_es_bleiben_nur_die_neuesten_treffer() -> None:
    erika = uuid4()
    viele = [Treffer(f"T{n}.XX", None, "XX", "EUR") for n in range(gemerkt.HOECHSTENS + 1)]
    try:
        gemerkt.merke(erika, Quellenart.EODHD, viele)
        assert gemerkt.gemerkter(erika, Quellenart.EODHD, "T0.XX") is None
        assert gemerkt.gemerkter(erika, Quellenart.EODHD, viele[-1].kennung) == viele[-1]
    finally:
        gemerkt.vergiss(erika)
    assert gemerkt.gemerkter(erika, Quellenart.EODHD, viele[-1].kennung) is None
