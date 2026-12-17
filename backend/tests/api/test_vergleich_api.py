# SPDX-License-Identifier: AGPL-3.0-or-later
"""Außergerichtlicher Vergleich über die Schnittstelle (Fachkonzept Kap. 4.5, Kap. 6, E-58).

Jeder Test läuft in einer äußeren Transaktion, die am Ende zurückgerollt wird. Alle Namen und
Beträge sind erfunden.
"""

from collections.abc import Iterator
from typing import Any

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import Engine
from sqlalchemy.orm import sessionmaker

from app.api import erzeuge_app
from tests.anmeldung import GUENSTIG, richte_ein

V = "/api/verbindlichkeiten"
STICHTAG = "2025-06-30"


@pytest.fixture
def client(app_engine: Engine) -> Iterator[TestClient]:
    with app_engine.connect() as verbindung:
        transaktion = verbindung.begin()
        fabrik = sessionmaker(
            bind=verbindung, join_transaction_mode="create_savepoint", expire_on_commit=False
        )
        try:
            with TestClient(erzeuge_app(fabrik, passwort_hasher=GUENSTIG)) as testclient:
                richte_ein(testclient)
                yield testclient
        finally:
            transaktion.rollback()


def akte(client: TestClient, aktenzeichen: str = "AZ-7") -> str:
    glaeubiger = client.post(f"{V}/glaeubiger", json={"name": "Muster Inkasso"}).json()["id"]
    akte_id = client.post(
        f"{V}/akten", json={"glaeubiger_id": glaeubiger, "aktenzeichen_glaeubiger": aktenzeichen}
    ).json()["id"]
    antwort = client.post(
        f"{V}/akten/{akte_id}/bestandteile",
        json={
            "kennung": "hauptforderung",
            "art": "hauptforderung",
            "betrag": "1000.00",
            "entstanden_am": "2024-01-15",
            "zinsregeln": [{"typ": "fest", "ab": "2024-02-01", "satz": "5"}],
        },
    )
    assert antwort.status_code == 201, antwort.text
    return akte_id


def ereignis(client: TestClient, akte_id: str, typ: str, datum: str, **angaben: object) -> Any:
    return client.post(
        f"{V}/akten/{akte_id}/ereignisse", json={"typ": typ, "datum": datum, **angaben}
    )


def erfasse(client: TestClient, akte_id: str, typ: str, datum: str, **angaben: object) -> str:
    antwort = ereignis(client, akte_id, typ, datum, **angaben)
    assert antwort.status_code == 201, antwort.text
    return antwort.json()["id"]


def detail(client: TestClient, akte_id: str, stichtag: str = STICHTAG) -> Any:
    antwort = client.get(f"{V}/akten/{akte_id}", params={"stichtag": stichtag})
    assert antwort.status_code == 200, antwort.text
    return antwort.json()


def liste(client: TestClient, stichtag: str = STICHTAG) -> Any:
    antwort = client.get(f"{V}/akten", params={"stichtag": stichtag})
    assert antwort.status_code == 200, antwort.text
    return antwort.json()


def test_angebot_ist_merkmal_mit_angaben(client: TestClient) -> None:
    akte_id = akte(client)
    vorher = detail(client, akte_id)
    erfasse(
        client,
        akte_id,
        "vergleich_angeboten",
        "2025-03-01",
        von="glaeubiger",
        betrag="600.00",
        gueltig_bis="2025-07-31",
    )
    nachher = detail(client, akte_id)
    assert "vergleich_offen" in nachher["status"]["merkmale"]
    assert nachher["status"]["status"] == vorher["status"]["status"]
    assert nachher["status"]["vergleichsangebot"] == {
        "seit": "2025-03-01",
        "von": "glaeubiger",
        "betrag": "600.00",
        "gueltig_bis": "2025-07-31",
    }
    assert nachher["status"]["vergleich"] is None
    # Angabe, keine Rechengröße: die Berechnung bleibt gleich.
    assert nachher["berechnung"] == vorher["berechnung"]
    (eintrag,) = nachher["ereignisse"]
    assert eintrag["von"] == "glaeubiger"
    assert eintrag["betrag"] == "600.00"
    assert eintrag["gueltig_bis"] == "2025-07-31"
    assert eintrag["zahlbar_bis"] is None


def test_angebot_endet_mit_ablauf_von_gueltig_bis(client: TestClient) -> None:
    akte_id = akte(client)
    erfasse(
        client,
        akte_id,
        "vergleich_angeboten",
        "2025-03-01",
        von="schuldner",
        betrag="500.00",
        gueltig_bis="2025-04-30",
    )
    assert "vergleich_offen" in detail(client, akte_id, "2025-04-30")["status"]["merkmale"]
    spaeter = detail(client, akte_id, "2025-05-01")["status"]
    assert "vergleich_offen" not in spaeter["merkmale"]
    assert spaeter["vergleichsangebot"] is None


def test_vereinbarung_beendet_das_angebot(client: TestClient) -> None:
    akte_id = akte(client)
    erfasse(client, akte_id, "vergleich_angeboten", "2025-03-01", von="schuldner", betrag="500.00")
    erfasse(
        client,
        akte_id,
        "vergleich_vereinbart",
        "2025-04-01",
        betrag="550.00",
        zahlbar_bis="2025-12-31",
        rate="50.00",
    )
    status = detail(client, akte_id)["status"]
    assert "vergleich_offen" not in status["merkmale"]
    assert "vergleich_vereinbart" in status["merkmale"]
    assert status["vergleichsangebot"] is None
    assert status["vergleich"] == {
        "seit": "2025-04-01",
        "betrag": "550.00",
        "zahlbar_bis": "2025-12-31",
        "rate": "50.00",
        "rest_erlassen": False,
    }


def test_gescheitert_beendet_den_vergleich(client: TestClient) -> None:
    akte_id = akte(client)
    erfasse(
        client,
        akte_id,
        "vergleich_vereinbart",
        "2025-04-01",
        betrag="550.00",
        zahlbar_bis="2025-12-31",
    )
    erfasse(client, akte_id, "vergleich_gescheitert", "2025-05-01")
    status = detail(client, akte_id)["status"]
    assert "vergleich_vereinbart" not in status["merkmale"]
    assert status["vergleich"] is None
    assert detail(client, akte_id, "2025-04-15")["status"]["vergleich"]["rate"] is None


@pytest.mark.parametrize(
    ("typ", "angaben", "meldung"),
    [
        (
            "vergleich_angeboten",
            {"betrag": "500.00"},
            "Beim Vergleichsangebot fehlt, wer es macht: Gläubiger oder Schuldner.",
        ),
        ("vergleich_angeboten", {"von": "schuldner"}, "Beim Vergleich fehlt der Betrag."),
        (
            "vergleich_vereinbart",
            {"betrag": "500.00"},
            "Beim vereinbarten Vergleich fehlt, bis wann er zu zahlen ist.",
        ),
        (
            "vergleich_vereinbart",
            {"betrag": "0.00", "zahlbar_bis": "2025-12-31"},
            "Der Betrag des Vergleichs muss positiv sein.",
        ),
        (
            "vergleich_gescheitert",
            {"betrag": "500.00"},
            "betrag gibt es nur bei vergleich_angeboten, vergleich_vereinbart und erlass.",
        ),
        ("anerkenntnis", {"von": "schuldner"}, "von gibt es nur bei vergleich_angeboten."),
    ],
)
def test_ungueltige_angaben_abgelehnt(
    client: TestClient, typ: str, angaben: dict[str, object], meldung: str
) -> None:
    akte_id = akte(client)
    antwort = ereignis(client, akte_id, typ, "2025-03-01", **angaben)
    assert antwort.status_code == 422, antwort.text
    assert antwort.json()["detail"] == meldung
    assert detail(client, akte_id)["ereignisse"] == []


def test_unbekannte_partei_abgelehnt(client: TestClient) -> None:
    akte_id = akte(client)
    antwort = ereignis(
        client, akte_id, "vergleich_angeboten", "2025-03-01", von="dritter", betrag="1.00"
    )
    assert antwort.status_code == 422
    assert detail(client, akte_id)["ereignisse"] == []


def test_chronik_nennt_den_betrag_des_vergleichs(client: TestClient) -> None:
    akte_id = akte(client)
    erfasse(client, akte_id, "vergleich_angeboten", "2025-03-01", von="schuldner", betrag="480.00")
    erfasse(client, akte_id, "vergleich_gescheitert", "2025-04-01")
    antwort = client.post(f"{V}/akten/{akte_id}/chronik", json={})
    assert antwort.status_code == 200, antwort.text
    assert [(e["typ"], e["betrag"]) for e in antwort.json()] == [
        ("vergleich_angeboten", "480.00"),
        ("vergleich_gescheitert", None),
    ]


def test_vergleichsrate_im_raten_widget(client: TestClient) -> None:
    """Kap. 10: Das Raten-Widget zeigt auch Akten mit vereinbartem Vergleich mit Rate."""
    akte_id = akte(client)
    erfasse(
        client,
        akte_id,
        "vergleich_vereinbart",
        "2025-04-01",
        betrag="550.00",
        zahlbar_bis="2025-12-31",
        rate="50.00",
    )
    antwort = client.get(f"{V}/dashboard/raten", params={"stichtag": STICHTAG})
    assert antwort.status_code == 200, antwort.text
    (zeile,) = antwort.json()
    assert zeile["akte"]["id"] == akte_id
    assert zeile["vergleichsrate"] == "50.00"
    assert zeile["laufende_rate"] is None
