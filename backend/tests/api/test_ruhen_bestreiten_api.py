# SPDX-License-Identifier: AGPL-3.0-or-later
"""Ruhen und Bestreiten mit Umfang über die Schnittstelle (Fachkonzept Kap. 4.5, Kap. 6, E-57).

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


def test_bestreiten_teilweise_mit_betrag(client: TestClient) -> None:
    akte_id = akte(client)
    vorher = detail(client, akte_id)
    ereignis_id = erfasse(
        client,
        akte_id,
        "forderung_bestritten",
        "2025-03-01",
        umfang="teilweise",
        bestritten_betrag="250.50",
    )
    nachher = detail(client, akte_id)
    (gelesen,) = [e for e in nachher["ereignisse"] if e["id"] == ereignis_id]
    assert gelesen["umfang"] == "teilweise"
    assert gelesen["bestritten_betrag"] == "250.50"
    assert "bestritten" in nachher["status"]["merkmale"]
    assert nachher["status"]["bestreiten"] == {
        "seit": "2025-03-01",
        "umfang": "teilweise",
        "betrag": "250.50",
    }
    # Angabe, keine Rechengröße: die Berechnung bleibt gleich (E-57).
    assert nachher["berechnung"] == vorher["berechnung"]


def test_bestreiten_ganz_ohne_betrag(client: TestClient) -> None:
    akte_id = akte(client)
    erfasse(client, akte_id, "forderung_bestritten", "2025-03-01", umfang="ganz")
    assert detail(client, akte_id)["status"]["bestreiten"] == {
        "seit": "2025-03-01",
        "umfang": "ganz",
        "betrag": None,
    }


def test_bestreiten_ohne_umfang_abgelehnt(client: TestClient) -> None:
    akte_id = akte(client)
    antwort = ereignis(client, akte_id, "forderung_bestritten", "2025-03-01")
    assert antwort.status_code == 422
    assert antwort.json()["detail"] == "Beim Bestreiten fehlt der Umfang: ganz oder teilweise."
    assert detail(client, akte_id)["ereignisse"] == []


@pytest.mark.parametrize(
    ("typ", "angaben"),
    [
        ("anerkenntnis", {"umfang": "ganz"}),
        ("forderung_bestritten", {"umfang": "ganz", "bestritten_betrag": "10.00"}),
        ("forderung_bestritten", {"umfang": "teilweise", "bestritten_betrag": "0.00"}),
        ("forderung_bestritten", {"umfang": "teilweise", "bestritten_betrag": "1.00001"}),
        ("forderung_bestritten", {"umfang": "zum_teil"}),
    ],
)
def test_ungueltige_angaben_abgelehnt(
    client: TestClient, typ: str, angaben: dict[str, object]
) -> None:
    akte_id = akte(client)
    assert ereignis(client, akte_id, typ, "2025-03-01", **angaben).status_code == 422
    assert detail(client, akte_id)["ereignisse"] == []


@pytest.mark.parametrize("typ", ["akte_ruht", "akte_wieder_aufgenommen"])
def test_ruhen_ohne_datum_abgelehnt(client: TestClient, typ: str) -> None:
    akte_id = akte(client)
    antwort = client.post(f"{V}/akten/{akte_id}/ereignisse", json={"typ": typ, "datum": None})
    assert antwort.status_code == 422
    assert antwort.json()["detail"] == "Ruhen und Wiederaufnahme brauchen ein Datum."


def test_bestreiten_beendet_entfernt_die_angabe(client: TestClient) -> None:
    akte_id = akte(client)
    erfasse(client, akte_id, "forderung_bestritten", "2025-03-01", umfang="ganz")
    erfasse(client, akte_id, "bestreiten_beendet", "2025-04-01")
    status = detail(client, akte_id)["status"]
    assert "bestritten" not in status["merkmale"]
    assert status["bestreiten"] is None
    # Vor dem Ende galt es noch.
    assert detail(client, akte_id, "2025-03-15")["status"]["bestreiten"]["umfang"] == "ganz"


def test_ruhende_akte_am_ende_der_liste(client: TestClient) -> None:
    akte(client, "AZ-1")
    akte(client, "AZ-2")
    # Die Akte, die vorne steht, ruht und rückt ans Ende; die übrigen behalten ihre Folge.
    erste, zweite = [z["id"] for z in liste(client)]
    erfasse(client, erste, "akte_ruht", "2025-03-01")
    zeilen = liste(client)
    assert [z["id"] for z in zeilen] == [zweite, erste]
    ruhend = {z["id"]: z["ruhend"] for z in zeilen}
    assert ruhend[erste] is True
    assert ruhend[zweite] is False
    # Vor dem Ruhen steht sie noch an ihrem Platz.
    assert {z["id"]: z["ruhend"] for z in liste(client, "2025-02-28")}[erste] is False


def test_ruhen_ist_merkmal_und_aendert_den_status_nicht(client: TestClient) -> None:
    akte_id = akte(client)
    vorher = detail(client, akte_id)
    erfasse(client, akte_id, "akte_ruht", "2025-03-01")
    nachher = detail(client, akte_id)
    assert "ruhend" in nachher["status"]["merkmale"]
    assert nachher["status"]["status"] == vorher["status"]["status"]
    assert nachher["status"]["aufgaben"] == vorher["status"]["aufgaben"]
    assert nachher["fristen"] == vorher["fristen"]
    assert nachher["berechnung"] == vorher["berechnung"]


def test_wiederaufnahme_beendet_das_ruhen(client: TestClient) -> None:
    akte_id = akte(client)
    erfasse(client, akte_id, "akte_ruht", "2025-03-01")
    erfasse(client, akte_id, "akte_wieder_aufgenommen", "2025-05-01")
    assert "ruhend" not in detail(client, akte_id)["status"]["merkmale"]
    assert {z["id"]: z["ruhend"] for z in liste(client)}[akte_id] is False
    assert "ruhend" in detail(client, akte_id, "2025-04-01")["status"]["merkmale"]


def test_ruhende_akte_im_dashboard_am_ende(client: TestClient) -> None:
    for aktenzeichen in ("AZ-1", "AZ-2"):
        akte_id = akte(client, aktenzeichen)
        erfasse(client, akte_id, "ratenplan_vereinbart", "2025-02-01", rate="10.00")

    def raten() -> list[str]:
        antwort = client.get(f"{V}/dashboard/raten", params={"stichtag": STICHTAG})
        assert antwort.status_code == 200, antwort.text
        return [r["akte"]["id"] for r in antwort.json()]

    erste, zweite = raten()
    erfasse(client, erste, "akte_ruht", "2025-03-01")
    # Ruhen beendet keinen Ratenplan; die Akte bleibt im Widget, nur am Ende (E-57).
    assert raten() == [zweite, erste]
