# SPDX-License-Identifier: AGPL-3.0-or-later
"""Öffentlich-rechtliche Forderungen über die Schnittstelle (Fachkonzept Kap. 5.4, 5.5; E-59).

Bis zur Klärung von P-26 berechnet das Programm für eine Akte mit diesem Kennzeichen weder
Fristen noch Verjährung, sondern zeigt einen Hinweis; Zinsen, Anrechnung und Restschuld rechnet
es wie bei jeder Akte. Erfundene Personen wie in ``test_titel_api``; alle Angaben sind erfunden.
"""

from collections.abc import Iterator
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import Engine
from sqlalchemy.orm import sessionmaker

from app.api import erzeuge_app
from app.kern.dokumente import Ablage
from app.module.verbindlichkeiten.domain import HINWEIS_OEFFENTLICH_RECHTLICH
from tests.anmeldung import GUENSTIG, richte_ein
from tests.api.test_rechte_api import GAST, als, gib_frei, zu_zweit
from tests.api.test_vertreter_api import Umgebung, audit, detail

V = "/api/verbindlichkeiten"
STICHTAG = "2025-06-30"


@pytest.fixture
def umgebung(app_engine: Engine, tmp_path: Path) -> Iterator[Umgebung]:
    with app_engine.connect() as verbindung:
        transaktion = verbindung.begin()
        fabrik = sessionmaker(
            bind=verbindung, join_transaction_mode="create_savepoint", expire_on_commit=False
        )
        try:
            app = erzeuge_app(fabrik, passwort_hasher=GUENSTIG, dokumente=Ablage(tmp_path))
            with TestClient(app) as testclient:
                yield Umgebung(testclient, fabrik)
        finally:
            transaktion.rollback()


@pytest.fixture
def client(umgebung: Umgebung) -> TestClient:
    richte_ein(umgebung.client)
    return umgebung.client


def akte(client: TestClient, **angaben: object) -> str:
    """Akte mit Hauptforderung, Zahlung und zugestelltem Vollstreckungsbescheid."""
    glaeubiger = client.post(f"{V}/glaeubiger", json={"name": "Muster Stadtkasse"}).json()["id"]
    antwort = client.post(f"{V}/akten", json={"glaeubiger_id": glaeubiger, **angaben})
    assert antwort.status_code == 201, antwort.text
    akte_id = antwort.json()["id"]
    for pfad, eingabe in (
        (
            "bestandteile",
            {
                "kennung": "hauptforderung",
                "art": "hauptforderung",
                "betrag": "1000.00",
                "entstanden_am": "2024-01-15",
                "faellig_am": "2024-01-15",
                "zinsregeln": [{"typ": "fest", "ab": "2024-02-01", "satz": "5"}],
            },
        ),
        ("zahlungen", {"datum": "2025-03-01", "betrag": "100.00"}),
        ("ereignisse", {"typ": "zustellung_vollstreckungsbescheid", "datum": "2025-06-20"}),
    ):
        antwort = client.post(f"{V}/akten/{akte_id}/{pfad}", json=eingabe)
        assert antwort.status_code == 201, antwort.text
    return akte_id


def kennzeichne(client: TestClient, akte_id: str, wert: bool) -> Any:
    return client.put(
        f"{V}/akten/{akte_id}/oeffentlich-rechtlich", json={"oeffentlich_rechtlich": wert}
    )


def test_ohne_kennzeichen_wie_bisher(client: TestClient) -> None:
    inhalt = detail(client, akte(client), STICHTAG)
    assert inhalt["oeffentlich_rechtlich"] is False
    assert inhalt["hinweis_oeffentlich_rechtlich"] is None
    assert inhalt["fristen"]
    assert inhalt["verjaehrung"]


def test_keine_fristen_und_keine_verjaehrung_nur_der_hinweis(client: TestClient) -> None:
    inhalt = detail(client, akte(client, oeffentlich_rechtlich=True), STICHTAG)
    assert inhalt["oeffentlich_rechtlich"] is True
    assert inhalt["hinweis_oeffentlich_rechtlich"] == HINWEIS_OEFFENTLICH_RECHTLICH
    assert inhalt["fristen"] is None
    assert inhalt["verjaehrung"] is None
    assert inhalt["verjaehrung_ohne_behauptete_titel"] is None
    assert HINWEIS_OEFFENTLICH_RECHTLICH not in inhalt["hinweise"]


def test_restschuld_und_status_wie_bei_jeder_akte(client: TestClient) -> None:
    zivil = detail(client, akte(client), STICHTAG)
    oeffentlich = detail(client, akte(client, oeffentlich_rechtlich=True), STICHTAG)
    assert oeffentlich["berechnung"] == zivil["berechnung"]
    assert oeffentlich["status"] == zivil["status"]


def test_kennzeichen_aendern_mit_audit(umgebung: Umgebung, client: TestClient) -> None:
    akte_id = akte(client)
    assert kennzeichne(client, akte_id, True).status_code == 204
    assert detail(client, akte_id, STICHTAG)["fristen"] is None
    assert kennzeichne(client, akte_id, True).status_code == 204  # unverändert
    assert kennzeichne(client, akte_id, False).status_code == 204
    assert detail(client, akte_id, STICHTAG)["fristen"]
    aenderungen = [a for a in audit(umgebung, "akte", akte_id) if a[0] == "aendern"]
    assert aenderungen == [
        ("aendern", ["oeffentlich_rechtlich"]),
        ("aendern", ["oeffentlich_rechtlich"]),
    ]


def test_ungueltige_eingabe(client: TestClient) -> None:
    akte_id = akte(client)
    pfad = f"{V}/akten/{akte_id}/oeffentlich-rechtlich"
    assert client.put(pfad, json={}).status_code == 422
    assert client.put(pfad, json={"oeffentlich_rechtlich": "vielleicht"}).status_code == 422
    unbekannt = "00000000-0000-0000-0000-000000000001"
    assert kennzeichne(client, unbekannt, True).status_code == 404


def test_irrtuemlich_geschlossene_akte_nimmt_das_kennzeichen_an(client: TestClient) -> None:
    akte_id = akte(client)
    assert client.post(f"{V}/akten/{akte_id}/irrtuemlich").status_code == 204
    assert kennzeichne(client, akte_id, True).status_code == 204
    assert detail(client, akte_id)["oeffentlich_rechtlich"] is True


def test_lesende_aendern_das_kennzeichen_nicht(umgebung: Umgebung) -> None:
    client = umgebung.client
    zu_zweit(client, "haushalt_getrennt")
    akte_id = akte(client)
    assert gib_frei(client, akte_id, "lesen").status_code == 204
    als(client, GAST)
    assert kennzeichne(client, akte_id, True).status_code == 403


def test_ohne_freigabe_unsichtbar(umgebung: Umgebung) -> None:
    client = umgebung.client
    zu_zweit(client, "haushalt_getrennt")
    akte_id = akte(client)
    als(client, GAST)
    assert kennzeichne(client, akte_id, True).status_code == 404


def test_dashboard_ohne_fristen_der_akte(client: TestClient) -> None:
    zivil = akte(client)
    akte(client, oeffentlich_rechtlich=True)
    antwort = client.get(f"{V}/dashboard/fristen", params={"stichtag": STICHTAG})
    assert antwort.status_code == 200, antwort.text
    assert {f["akte"]["id"] for f in antwort.json()} == {zivil}
