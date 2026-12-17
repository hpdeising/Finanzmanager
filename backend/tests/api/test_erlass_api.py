# SPDX-License-Identifier: AGPL-3.0-or-later
"""Erlass über die Schnittstelle (Fachkonzept Kap. 4.5, Kap. 5.2, Kap. 6, E-58, P-27).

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


def akte(client: TestClient) -> str:
    glaeubiger = client.post(f"{V}/glaeubiger", json={"name": "Muster Inkasso"}).json()["id"]
    akte_id = client.post(
        f"{V}/akten", json={"glaeubiger_id": glaeubiger, "aktenzeichen_glaeubiger": "AZ-9"}
    ).json()["id"]
    for kennung, art, betrag, regeln in [
        (
            "hauptforderung",
            "hauptforderung",
            "1000.00",
            [{"typ": "fest", "ab": "2024-02-01", "satz": "5"}],
        ),
        ("kosten", "kosten_vorgerichtlich", "80.00", []),
    ]:
        antwort = client.post(
            f"{V}/akten/{akte_id}/bestandteile",
            json={
                "kennung": kennung,
                "art": art,
                "betrag": betrag,
                "entstanden_am": "2024-01-15",
                "zinsregeln": regeln,
            },
        )
        assert antwort.status_code == 201, antwort.text
    return akte_id


def ereignis(client: TestClient, akte_id: str, typ: str, datum: str, **angaben: object) -> Any:
    return client.post(
        f"{V}/akten/{akte_id}/ereignisse", json={"typ": typ, "datum": datum, **angaben}
    )


def erfasse(client: TestClient, akte_id: str, typ: str, datum: str, **angaben: object) -> None:
    antwort = ereignis(client, akte_id, typ, datum, **angaben)
    assert antwort.status_code == 201, antwort.text


def zahle(client: TestClient, akte_id: str, datum: str, betrag: str) -> None:
    antwort = client.post(f"{V}/akten/{akte_id}/zahlungen", json={"datum": datum, "betrag": betrag})
    assert antwort.status_code == 201, antwort.text


def detail(client: TestClient, akte_id: str, stichtag: str = STICHTAG) -> Any:
    antwort = client.get(f"{V}/akten/{akte_id}", params={"stichtag": stichtag})
    assert antwort.status_code == 200, antwort.text
    return antwort.json()


def test_erlass_des_rests_gleicht_die_akte_aus(client: TestClient) -> None:
    akte_id = akte(client)
    erfasse(client, akte_id, "erlass", "2025-03-01", umfang="rest")
    akte_jetzt = detail(client, akte_id)
    assert akte_jetzt["berechnung"]["restschuld"] == "0.00"
    assert akte_jetzt["berechnung"]["ueberzahlung"] == "0.00"
    assert akte_jetzt["status"]["ausgeglichen_am"] == "2025-03-01"
    (eintrag,) = akte_jetzt["ereignisse"]
    assert (eintrag["typ"], eintrag["umfang"], eintrag["betrag"], eintrag["bestandteile"]) == (
        "erlass",
        "rest",
        None,
        [],
    )
    # Vor dem Erlass ist nichts erlassen.
    assert detail(client, akte_id, "2025-02-28")["berechnung"]["restschuld"] != "0.00"


def test_teilerlass_auf_genannten_bestandteil(client: TestClient) -> None:
    akte_id = akte(client)
    vorher = detail(client, akte_id, "2025-03-01")["berechnung"]
    erfasse(
        client,
        akte_id,
        "erlass",
        "2025-03-01",
        umfang="betrag",
        betrag="50.00",
        bestandteile=["kosten"],
    )
    nachher = detail(client, akte_id, "2025-03-01")
    assert nachher["berechnung"]["kosten"] == "30.00"
    assert nachher["berechnung"]["hauptforderung"] == vorher["hauptforderung"]
    assert nachher["berechnung"]["zinsen"] == vorher["zinsen"]
    assert nachher["status"]["ausgeglichen_am"] is None
    (eintrag,) = nachher["ereignisse"]
    assert (eintrag["umfang"], eintrag["betrag"], eintrag["bestandteile"]) == (
        "betrag",
        "50.00",
        ["kosten"],
    )


@pytest.mark.parametrize(
    ("angaben", "meldung"),
    [
        ({}, "Beim Erlass fehlt der Umfang: der ganze Rest oder ein Betrag."),
        ({"umfang": "ganz"}, "Ein Erlass hat den Umfang rest oder betrag."),
        ({"umfang": "betrag"}, "Beim Erlass eines Betrags fehlt der Betrag."),
        (
            {"umfang": "rest", "betrag": "10.00"},
            "Beim Erlass des ganzen Rests gibt es keinen Betrag.",
        ),
        (
            {"umfang": "betrag", "betrag": "10.00", "bestandteile": ["unbekannt"]},
            "Ein Bestandteil des Erlasses gehört nicht zur Akte.",
        ),
        (
            {"umfang": "betrag", "betrag": "-1.00"},
            "Der erlassene Betrag muss positiv sein.",
        ),
    ],
)
def test_ungueltiger_erlass_abgelehnt(
    client: TestClient, angaben: dict[str, object], meldung: str
) -> None:
    akte_id = akte(client)
    antwort = ereignis(client, akte_id, "erlass", "2025-03-01", **angaben)
    assert antwort.status_code == 422, antwort.text
    assert antwort.json()["detail"] == meldung
    assert detail(client, akte_id)["ereignisse"] == []


def test_bestandteile_nur_beim_erlass(client: TestClient) -> None:
    akte_id = akte(client)
    antwort = ereignis(client, akte_id, "anerkenntnis", "2025-03-01", bestandteile=["kosten"])
    assert antwort.status_code == 422, antwort.text
    assert antwort.json()["detail"] == "bestandteile gibt es nur bei erlass."


def test_vorschlag_rest_erlassen_und_ende_der_vereinbarung(client: TestClient) -> None:
    """Kap. 6: Ist der Vergleichsbetrag bezahlt, schlägt das Programm den Erlass des Rests vor.

    Gebucht wird er erst mit der Erfassung; ein Erlass auf 0,00 € beendet die Vereinbarung.
    """
    akte_id = akte(client)
    erfasse(
        client,
        akte_id,
        "vergleich_vereinbart",
        "2025-04-01",
        betrag="600.00",
        zahlbar_bis="2025-12-31",
    )
    zahle(client, akte_id, "2025-04-15", "400.00")
    assert detail(client, akte_id)["status"]["vergleich"]["rest_erlassen"] is False
    zahle(client, akte_id, "2025-05-15", "200.00")
    bezahlt = detail(client, akte_id)
    assert bezahlt["status"]["vergleich"]["rest_erlassen"] is True
    assert bezahlt["berechnung"]["restschuld"] != "0.00"
    assert "erlass" not in [e["typ"] for e in bezahlt["ereignisse"]]

    erfasse(client, akte_id, "erlass", "2025-05-20", umfang="rest")
    erlassen = detail(client, akte_id)
    assert erlassen["berechnung"]["restschuld"] == "0.00"
    assert erlassen["status"]["vergleich"] is None
    assert "vergleich_vereinbart" not in erlassen["status"]["merkmale"]
    assert erlassen["status"]["ausgeglichen_am"] == "2025-05-20"
