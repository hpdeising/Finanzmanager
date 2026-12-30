# SPDX-License-Identifier: AGPL-3.0-or-later
"""Schon vorhandene Konten beim Einlesen erkennen (Fachkonzept Kap. 8 „Mehrere Konten in einer
Datei“, E-78). Alle Namen und Beträge sind erfunden.
"""

from collections.abc import Iterator
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import Engine

from tests.anmeldung import richte_ein
from tests.api.test_konten_api import IBAN, K, konten, konto, neues_konto, offene_umgebung
from tests.api.test_rechte_api import GAST, als, zu_zweit
from tests.api.test_schluesselwechsel_api import Umgebung
from tests.api.test_unterkonten_api import (
    ZWEITE_IBAN,
    anfrage,
    auszuege,
    lies_ein,
    vorschau,
    zahlung,
)
from tests.module.konten.revolutdatei import Auszugsbau

OHNE_STAND: dict[str, Any] = {"iban": None, "bekannter_stand": None, "bekannt_am": None}


@pytest.fixture
def umgebung(app_engine: Engine, tmp_path: Path) -> Iterator[Umgebung]:
    with offene_umgebung(app_engine, tmp_path) as offen:
        yield offen


@pytest.fixture
def client(umgebung: Umgebung) -> TestClient:
    richte_ein(umgebung.client)
    return umgebung.client


def von_hand(client: TestClient, **werte: Any) -> str:
    """Ein Konto ohne IBAN, ohne Stand und ohne Umsätze, wie es jemand vorab anlegt."""
    return neues_konto(client, **{"name": "Mein Giro", "bank": "Revolut", **OHNE_STAND, **werte})


def giroauszug() -> bytes:
    return Auszugsbau(Giro="100.00").zeile("-20.00").daten()


def camt(iban: str = IBAN, bank: str = "Musterbank") -> bytes:
    return auszuege((iban, "EUR", (zahlung("5.00", "DE75512108001245126199"),))).replace(
        b"</Ccy></Acct>",
        f"</Ccy><Svcr><FinInstnId><Nm>{bank}</Nm></FinInstnId></Svcr></Acct>".encode(),
    )


def erstes(plan: Any) -> tuple[str, str, list[str]]:
    k = plan["konten"][0]
    return k["wahl"], k["weg"], k["gleiche_bank"]


@pytest.mark.parametrize("bank", ["Revolut", "  revolut ", "REVOLUT"])
def test_ein_passendes_konto_fragt_und_liest_ohne_antwort_nicht_ein(
    client: TestClient, bank: str
) -> None:
    giro = von_hand(client, bank=bank)
    daten = giroauszug()
    assert erstes(vorschau(client, daten)) == ("neu", "neu", [giro])
    antwort = client.post(f"{K}/auszuege", json=anfrage(daten))
    assert antwort.status_code == 422
    assert "bei dieser Bank" in antwort.json()["detail"]
    assert len(konten(client)) == 1


def test_ja_liest_dorthin_ein_und_gilt_beim_naechsten_mal(client: TestClient) -> None:
    giro = von_hand(client)
    ja = {"nummer": 1, "wahl": "vorhanden", "konto_id": giro}
    # Die Frage bleibt mit ihrer Antwort stehen, bis eingelesen ist.
    assert erstes(vorschau(client, giroauszug(), ja)) == ("vorhanden", "person", [giro])
    lies_ein(client, giroauszug(), ja)
    assert [(k["name"], k["stand"]) for k in konten(client)] == [("Mein Giro", "80.00")]
    danach = Auszugsbau(Giro="100.00").zeile("-20.00").zeile("-5.00").daten()
    assert erstes(vorschau(client, danach)) == ("vorhanden", "bekannt", [])
    lies_ein(client, danach)
    assert [(k["name"], k["stand"]) for k in konten(client)] == [("Mein Giro", "75.00")]


def test_nein_legt_ein_neues_an_und_gilt_beim_naechsten_mal(client: TestClient) -> None:
    giro = von_hand(client)
    nein = {"nummer": 1, "wahl": "neu"}
    assert erstes(vorschau(client, giroauszug(), nein)) == ("neu", "person", [giro])
    lies_ein(client, giroauszug(), nein)
    assert sorted(k["name"] for k in konten(client)) == ["Mein Giro", "Revolut Giro"]
    danach = Auszugsbau(Giro="100.00").zeile("-20.00").zeile("-5.00").daten()
    assert erstes(vorschau(client, danach)) == ("vorhanden", "bekannt", [])
    lies_ein(client, danach)
    assert len(konten(client)) == 2


def test_mehrere_passende_konten_zur_auswahl(client: TestClient) -> None:
    # Die Auswahl steht nach Namen sortiert da.
    zweite, erste = von_hand(client, name="Reisekasse"), von_hand(client)
    assert erstes(vorschau(client, giroauszug())) == ("neu", "neu", [erste, zweite])
    lies_ein(client, giroauszug(), {"nummer": 1, "wahl": "vorhanden", "konto_id": zweite})
    # Das andere bleibt frei, das gewählte ist vergeben.
    neu = Auszugsbau(Giro="7.00").zeile("-1.00").daten()
    assert vorschau(client, neu)["konten"][0]["konto_id"] == zweite


@pytest.mark.parametrize(
    "werte",
    [
        {"bank": "Musterbank"},
        {"bank": None},
        {"art": "sparen"},
        {"waehrung": "USD"},
        {"geschlossen_am": "2025-01-31"},
    ],
    ids=["andere Bank", "ohne Bank", "andere Art", "andere Währung", "geschlossen"],
)
def test_kein_passendes_konto_wird_wie_bisher_neu_vorgeschlagen(
    client: TestClient, werte: dict[str, Any]
) -> None:
    von_hand(client, **werte)
    assert erstes(vorschau(client, giroauszug())) == ("neu", "neu", [])
    lies_ein(client, giroauszug())
    assert len(konten(client)) == 2


def test_topf_und_schon_zugeordnetes_konto_kommen_nicht_infrage(client: TestClient) -> None:
    lies_ein(client, Auszugsbau(Giro="100.00").sparen("5.00", "Urlaub").daten())
    assert len(konten(client)) == 3
    # Mit einer weiteren Währung entsteht ein Konto; das Giro in Euro ist vergeben.
    dollar = Auszugsbau().zeile("4.00", waehrung="USD").daten()
    assert erstes(vorschau(client, dollar)) == ("neu", "neu", [])
    frei = von_hand(client, name="Dollar von Hand", waehrung="USD")
    assert erstes(vorschau(client, dollar)) == ("neu", "neu", [frei])


def test_verschiedene_iban_fragt_nicht(client: TestClient) -> None:
    ohne = von_hand(client, bank="musterbank")
    assert erstes(vorschau(client, camt())) == ("neu", "neu", [ohne])
    assert erstes(vorschau(client, camt(bank="Andere Bank"))) == ("neu", "neu", [])
    neues_konto(client, name="Mit anderer IBAN", iban=ZWEITE_IBAN)
    assert erstes(vorschau(client, camt())) == ("neu", "neu", [ohne])
    # Dieselbe IBAN ist wie bisher ohne Frage bekannt.
    assert erstes(vorschau(client, camt(ZWEITE_IBAN)))[1:] == ("bekannt", [])


def test_zwei_konten_der_datei_teilen_sich_ein_vorhandenes_nicht(client: TestClient) -> None:
    giro = von_hand(client, bank="Musterbank")
    daten = camt().replace(
        b"</Stmt>", b"</Stmt>" + camt(ZWEITE_IBAN).split(b"<BkToCstmrStmt>")[1].split(b"</Bk")[0], 1
    )
    plan = vorschau(client, daten)
    assert [k["gleiche_bank"] for k in plan["konten"]] == [[giro], [giro]]
    ja = {"nummer": 2, "wahl": "vorhanden", "konto_id": giro}
    plan = vorschau(client, daten, ja)
    assert [(k["weg"], k["gleiche_bank"]) for k in plan["konten"]] == [
        ("neu", []),
        ("person", [giro]),
    ]
    lies_ein(client, daten, ja)
    assert len(konten(client)) == 2


def test_angegebener_stand_gilt_weiter_und_der_vergleich_steht_da(client: TestClient) -> None:
    """Regeln für bekannte Stände (E-76): Ein Stand nach dem letzten Umsatz der Datei bleibt."""
    giro = von_hand(client, bekannter_stand="500.00", bekannt_am="2026-01-31")
    plan = vorschau(client, giroauszug(), {"nummer": 1, "wahl": "vorhanden", "konto_id": giro})
    k_plan = plan["konten"][0]["plan"]
    assert (k_plan["uebernimmt_stand"], k_plan["nachher"]["stand_heute"]) == (False, "500.00")
    assert k_plan["abweichung"]["laut_datei"] == "80.00"
    lies_ein(client, giroauszug(), {"nummer": 1, "wahl": "vorhanden", "konto_id": giro})
    assert konto(client, giro)["stand"] == "500.00"


@pytest.mark.parametrize("betriebsart", ["haushalt_gemeinsam", "haushalt_getrennt"])
def test_konten_anderer_personen_verraet_die_vorschau_nicht(
    umgebung: Umgebung, betriebsart: str
) -> None:
    client = umgebung.client
    zu_zweit(client, betriebsart)
    von_hand(client, sichtbar=True)
    als(client, GAST)
    assert erstes(vorschau(client, giroauszug())) == ("neu", "neu", [])
