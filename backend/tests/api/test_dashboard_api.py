# SPDX-License-Identifier: AGPL-3.0-or-later
"""Schnittstelle des Dashboards (Fachkonzept Kap. 10): Widgets des Kerns und des Moduls.

Jeder Test läuft in einer äußeren Transaktion, die am Ende zurückgerollt wird. Alle Namen und
Beträge sind erfunden.
"""

from collections.abc import Iterator
from importlib import import_module
from typing import Any

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import Engine
from sqlalchemy.orm import sessionmaker

from app.api import erzeuge_app
from app.kern.austausch import Blick
from app.kern.dashboard import REGISTER, Bereich, Widget, Widgetregister
from tests.anmeldung import GUENSTIG, richte_ein

V = "/api/verbindlichkeiten"
# Bereich, Kennung und Pfad in der Reihenfolge der Übersicht (Kap. 10, Festlegung vom
# 22.12.2026).
WIDGETS = [
    ("aufgaben", "verbindlichkeiten.fristen", f"{V}/dashboard/fristen"),
    ("aufgaben", "verbindlichkeiten.wiedervorlagen", f"{V}/dashboard/wiedervorlagen"),
    ("aufgaben", "verbindlichkeiten.nachwirkung", f"{V}/dashboard/nachwirkung"),
    ("tabelle", "verbindlichkeiten.raten", f"{V}/dashboard/raten"),
    ("lage", "kern.vermoegen", "/api/vermoegen"),
    ("lage", "liquiditaet.stand", "/api/liquiditaet/dashboard/stand"),
    ("modul", "verbindlichkeiten.restschuld", f"{V}/dashboard/restschuld"),
    ("modul", "verbindlichkeiten.zinszuwachs", f"{V}/dashboard/zinszuwachs"),
    ("modul", "verbindlichkeiten.status", f"{V}/dashboard/status"),
    ("system", "kern.sicherung", "/api/sicherungsstand"),
]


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
        f"{V}/akten", json={"glaeubiger_id": glaeubiger, "aktenzeichen_glaeubiger": "AZ-7"}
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


def lies(client: TestClient, pfad: str, **parameter: str) -> Any:
    antwort = client.get(pfad, params=parameter)
    assert antwort.status_code == 200, antwort.text
    return antwort.json()


def test_widgets_sind_beim_kern_angemeldet(client: TestClient) -> None:
    """Links Aufgaben und Tabellen, rechts Lage, Gruppe je Modul und zuletzt die Sicherung."""
    widgets = lies(client, "/api/dashboard")
    assert [(w["bereich"], w["kennung"], w["pfad"]) for w in widgets] == WIDGETS
    assert widgets[-1]["titel"] == "Sicherung"
    for widget in widgets:
        erwartet = "Verbindlichkeiten" if widget["bereich"] == "modul" else None
        assert widget["modulname"] == erwartet
        lies(client, widget["pfad"])


def test_neues_modul_braucht_keine_aenderung_am_kern(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Ein erfundenes Modul erscheint allein durch seine Anmeldung in der Übersicht."""
    register = Widgetregister()
    for vorhanden in REGISTER.widgets():
        register.melde_an(vorhanden)
    register.melde_an(
        Widget("sparziele.stand", "Stand", "/api/sparziele/stand", 200, Bereich.MODUL, "Sparziele")
    )
    # app.kern.web führt unter dem Namen „router“ den APIRouter; hier zählt das Python-Modul.
    monkeypatch.setattr(import_module("app.kern.web.router"), "REGISTER", register)
    widgets = lies(client, "/api/dashboard")
    assert [w["kennung"] for w in widgets if w["bereich"] in ("modul", "system")] == [
        "verbindlichkeiten.restschuld",
        "verbindlichkeiten.zinszuwachs",
        "verbindlichkeiten.status",
        "sparziele.stand",
        "kern.sicherung",
    ]
    assert widgets[-2]["modulname"] == "Sparziele"


@pytest.mark.parametrize("erscheint", [True, False])
def test_widget_kann_eine_bedingung_nennen(
    client: TestClient, monkeypatch: pytest.MonkeyPatch, erscheint: bool
) -> None:
    """Das Modul entscheidet je Person, ob sein Widget erscheint; der Kern fragt nur (E-83)."""
    gefragt: list[Blick] = []

    def bedingung(blick: Blick) -> bool:
        gefragt.append(blick)
        return erscheint

    register = Widgetregister()
    register.melde_an(Widget("test.a", "A", "/api/test/a", 1, Bereich.VERLAUF, erscheint=bedingung))
    monkeypatch.setattr(import_module("app.kern.web.router"), "REGISTER", register)
    assert [w["kennung"] for w in lies(client, "/api/dashboard")] == ["test.a"] * erscheint
    assert len(gefragt) == 1


def test_restschuld_und_status(client: TestClient) -> None:
    akte(client)
    summe = lies(client, f"{V}/dashboard/restschuld", stichtag="2025-06-30")
    assert summe["hauptforderung"] == "1000.00"
    assert isinstance(summe["zinsen"], str)
    assert summe["nicht_berechnet"] == 0
    status = lies(client, f"{V}/dashboard/status", stichtag="2025-06-30")
    assert status == {"anzahl": [{"status": "offen", "anzahl": 1}], "nicht_berechnet": 0}


def test_zinszuwachs_und_raten(client: TestClient) -> None:
    akte_id = akte(client)
    client.post(f"{V}/akten/{akte_id}/zahlungen", json={"datum": "2025-03-01", "betrag": "10.00"})
    client.post(f"{V}/akten/{akte_id}/zahlungen", json={"datum": "2025-06-01", "betrag": "10.00"})
    client.post(
        f"{V}/akten/{akte_id}/ereignisse",
        json={"typ": "ratenplan_vereinbart", "datum": "2025-02-01", "rate": "10.00"},
    )
    zuwachs = lies(client, f"{V}/dashboard/zinszuwachs", stichtag="2025-06-30")
    assert zuwachs["gesamt"] == "4.11"
    assert zuwachs["je_akte"][0]["akte"]["id"] == akte_id
    assert zuwachs["nicht_berechnet"] == 0
    (rate,) = lies(client, f"{V}/dashboard/raten", stichtag="2025-06-30")
    assert rate["gezahlt"] == "20.00"
    assert rate["laufende_rate"] == "10.00"
    assert rate["deckt_zinszuwachs_nicht"] is True


def test_zinszuwachs_ohne_zinsen(client: TestClient) -> None:
    """Eine Akte ohne Zinsregel fehlt in der Liste je Akte; die Summe bleibt 0,00 €."""
    glaeubiger = client.post(f"{V}/glaeubiger", json={"name": "Muster Inkasso"}).json()["id"]
    akte_id = client.post(f"{V}/akten", json={"glaeubiger_id": glaeubiger}).json()["id"]
    antwort = client.post(
        f"{V}/akten/{akte_id}/bestandteile",
        json={"kennung": "hauptforderung", "art": "hauptforderung", "betrag": "500.00"},
    )
    assert antwort.status_code == 201, antwort.text
    zuwachs = lies(client, f"{V}/dashboard/zinszuwachs", stichtag="2025-06-30")
    assert zuwachs == {"gesamt": "0.00", "je_akte": [], "nicht_berechnet": 0}


def test_fristen_mit_ampel(client: TestClient) -> None:
    akte_id = akte(client)
    client.post(
        f"{V}/akten/{akte_id}/ereignisse",
        json={"typ": "zustellung_vollstreckungsbescheid", "datum": "2025-06-20"},
    )
    fristen = lies(client, f"{V}/dashboard/fristen", stichtag="2025-06-30")
    assert fristen[0]["frist"]["art"] == "notfrist"
    assert fristen[0]["ampel"] in {"gruen", "gelb", "rot"}
    assert fristen[0]["akte"]["aktenzeichen"] == "AZ-7"


def test_ohne_anmeldung(app_engine: Engine) -> None:
    """Ohne Haushalt gibt es keinen Benutzer und damit keine Anmeldung (Fachkonzept 11.1)."""
    with app_engine.connect() as verbindung:
        transaktion = verbindung.begin()
        fabrik = sessionmaker(bind=verbindung, join_transaction_mode="create_savepoint")
        try:
            with TestClient(erzeuge_app(fabrik, passwort_hasher=GUENSTIG)) as testclient:
                assert testclient.get("/api/dashboard").status_code == 401
                assert testclient.get(f"{V}/dashboard/restschuld").status_code == 401
        finally:
            transaktion.rollback()
