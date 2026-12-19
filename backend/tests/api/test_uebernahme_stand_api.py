# SPDX-License-Identifier: AGPL-3.0-or-later
"""Übernahme mit Stand über die Schnittstelle (Fachkonzept Kap. 4.5, 5.3, 5.5, 6; E-65).

Nebenforderung als Summe, Aufteilen, „Als vollständig markieren“, die Liste der fehlenden
Angaben, Titel ohne Stelle und Aktenzeichen, Verjährung „erst nach Aufteilung“, die Summe im
Dashboard und die Sperre der Festschreibung. Das Zeichen „Stand übernommen“ setzt nur die
Übernahme; die Tests setzen es über dieselbe Funktion auf derselben Verbindung. Jeder Test läuft
in einer äußeren Transaktion, die am Ende zurückgerollt wird. Alle Namen und Beträge sind erfunden.
"""

import uuid
from collections.abc import Iterator
from dataclasses import dataclass
from datetime import date, timedelta
from typing import Any

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import Connection, Engine
from sqlalchemy.orm import Session, sessionmaker

from app.api import erzeuge_app
from app.kern.zeit import heute
from app.module.verbindlichkeiten.akten import markiere_stand_uebernommen
from tests.anmeldung import GUENSTIG, richte_ein

V = "/api/verbindlichkeiten"
STICHTAG = "2027-06-30"


@dataclass
class Umgebung:
    client: TestClient
    verbindung: Connection


@pytest.fixture
def umgebung(app_engine: Engine) -> Iterator[Umgebung]:
    with app_engine.connect() as verbindung:
        transaktion = verbindung.begin()
        fabrik = sessionmaker(
            bind=verbindung, join_transaction_mode="create_savepoint", expire_on_commit=False
        )
        try:
            with TestClient(erzeuge_app(fabrik, passwort_hasher=GUENSTIG)) as testclient:
                richte_ein(testclient)
                yield Umgebung(testclient, verbindung)
        finally:
            transaktion.rollback()


def bestandteil(client: TestClient, akte_id: str, **werte: object) -> Any:
    return client.post(f"{V}/akten/{akte_id}/bestandteile", json=werte)


def akte(u: Umgebung, *, anrechnung: str = "bgb_367", stand: bool = True) -> str:
    client = u.client
    glaeubiger = client.post(f"{V}/glaeubiger", json={"name": "Muster Inkasso"}).json()["id"]
    akte_id: str = client.post(
        f"{V}/akten",
        json={"glaeubiger_id": glaeubiger, "parameter": {"anrechnung": anrechnung}},
    ).json()["id"]
    antwort = bestandteil(
        client, akte_id, kennung="hauptforderung", art="hauptforderung", betrag="1000.00"
    )
    assert antwort.status_code == 201, antwort.text
    if stand:
        with Session(bind=u.verbindung, join_transaction_mode="create_savepoint") as session:
            markiere_stand_uebernommen(session, akte_id=uuid.UUID(akte_id), tag=date(2026, 12, 19))
            session.commit()
    return akte_id


def nebenforderung(client: TestClient, akte_id: str) -> Any:
    return bestandteil(
        client,
        akte_id,
        kennung="nebenforderung",
        art="nebenforderung_unaufgeteilt",
        betrag="250.00",
    )


def detail(client: TestClient, akte_id: str, stichtag: str = STICHTAG) -> Any:
    antwort = client.get(f"{V}/akten/{akte_id}", params={"stichtag": stichtag})
    assert antwort.status_code == 200, antwort.text
    return antwort.json()


def test_nebenforderung_zuerst_angerechnet(umgebung: Umgebung) -> None:
    """bgb_367: Die Nebenforderung steht vor der Hauptforderung (E-65)."""
    client = umgebung.client
    akte_id = akte(umgebung)
    assert nebenforderung(client, akte_id).status_code == 201
    antwort = client.post(
        f"{V}/akten/{akte_id}/zahlungen", json={"datum": "2027-01-15", "betrag": "300.00"}
    )
    assert antwort.status_code == 201, antwort.text
    berechnung = detail(client, akte_id)["berechnung"]
    assert (berechnung["nebenforderung"], berechnung["hauptforderung"]) == ("0.00", "950.00")
    assert berechnung["restschuld"] == "950.00"


def test_bgb_497_lehnt_nebenforderung_ab(umgebung: Umgebung) -> None:
    client = umgebung.client
    akte_id = akte(umgebung, anrechnung="bgb_497")
    antwort = nebenforderung(client, akte_id)
    assert antwort.status_code == 422, antwort.text
    assert "497" in antwort.json()["detail"]


def test_verjaehrung_erst_nach_aufteilung(umgebung: Umgebung) -> None:
    client = umgebung.client
    akte_id = akte(umgebung)
    nebenforderung(client, akte_id)
    eintraege = {v["bestandteil"]: v for v in detail(client, akte_id)["verjaehrung"]}
    assert eintraege["nebenforderung"]["fehlt"] == "aufteilung"
    assert eintraege["nebenforderung"]["ende"] is None


def test_aufteilen_und_fehlende_angaben(umgebung: Umgebung) -> None:
    client = umgebung.client
    akte_id = akte(umgebung)
    nebenforderung(client, akte_id)
    vorher = detail(client, akte_id)
    assert {(f["angabe"], f["bestandteil"]) for f in vorher["fehlende_angaben"]} >= {
        ("aufteilung", "nebenforderung"),
        ("zinsregel", "hauptforderung"),
    }
    antwort = client.post(
        f"{V}/akten/{akte_id}/nebenforderung-aufteilung",
        json={
            "kennung": "nebenforderung",
            "teile": [
                {
                    "kennung": "zinsen",
                    "art": "zinsen",
                    "betrag": "180.00",
                    "entstanden_am": "2023-12-31",
                },
                {"kennung": "kosten", "art": "kosten_vorgerichtlich", "betrag": "70.00"},
            ],
        },
    )
    assert antwort.status_code == 201, antwort.text
    nachher = detail(client, akte_id)
    assert nachher["berechnung"]["restschuld"] == vorher["berechnung"]["restschuld"] == "1250.00"
    assert nachher["berechnung"]["nebenforderung"] == "0.00"
    aufgeteilt = {b["kennung"]: b["aufgeteilt_am"] for b in nachher["bestandteile"]}
    assert aufgeteilt["nebenforderung"] is not None
    assert aufgeteilt["zinsen"] is None
    assert "aufteilung" not in {f["angabe"] for f in nachher["fehlende_angaben"]}
    typen = [e["typ"] for e in nachher["ereignisse"]]
    assert "nebenforderung_aufgeteilt" in typen


def test_aufteilen_mit_anderer_summe_abgelehnt(umgebung: Umgebung) -> None:
    client = umgebung.client
    akte_id = akte(umgebung)
    nebenforderung(client, akte_id)
    antwort = client.post(
        f"{V}/akten/{akte_id}/nebenforderung-aufteilung",
        json={
            "kennung": "nebenforderung",
            "teile": [{"kennung": "zinsen", "art": "zinsen", "betrag": "200.00"}],
        },
    )
    assert antwort.status_code == 422, antwort.text


def test_als_vollstaendig_markieren(umgebung: Umgebung) -> None:
    client = umgebung.client
    akte_id = akte(umgebung)
    vorher = detail(client, akte_id)
    assert "stand_uebernommen" in vorher["status"]["merkmale"]
    assert vorher["fehlende_angaben"] is not None
    antwort = client.post(f"{V}/akten/{akte_id}/vollstaendig")
    assert antwort.status_code == 201, antwort.text
    nachher = detail(client, akte_id)
    assert "stand_uebernommen" not in nachher["status"]["merkmale"]
    assert nachher["fehlende_angaben"] is None
    # Ein zweites Mal geht nicht, und das Ereignis bleibt.
    assert client.post(f"{V}/akten/{akte_id}/vollstaendig").status_code == 422
    loeschen = client.delete(f"{V}/akten/{akte_id}/ereignisse/{antwort.json()['id']}")
    assert loeschen.status_code == 422, loeschen.text


def test_ohne_zeichen_keine_liste(umgebung: Umgebung) -> None:
    client = umgebung.client
    akte_id = akte(umgebung, stand=False)
    assert detail(client, akte_id)["fehlende_angaben"] is None


def test_stand_uebernommen_nicht_ueber_das_formular(umgebung: Umgebung) -> None:
    client = umgebung.client
    akte_id = akte(umgebung, stand=False)
    antwort = client.post(
        f"{V}/akten/{akte_id}/ereignisse", json={"typ": "stand_uebernommen", "datum": "2026-12-19"}
    )
    assert antwort.status_code == 422, antwort.text


def test_titel_ohne_stelle_und_aktenzeichen(umgebung: Umgebung) -> None:
    client = umgebung.client
    akte_id = akte(umgebung)
    antwort = client.post(
        f"{V}/akten/{akte_id}/titel",
        json={"art": "vollstreckungsbescheid", "nachweis": "liegt_vor", "stelle": ""},
    )
    assert antwort.status_code == 201, antwort.text
    jetzt = detail(client, akte_id)
    (titel,) = jetzt["titel"]
    assert (titel["stelle"], titel["aktenzeichen"]) == (None, None)
    fehlend = {(f["angabe"], f["titel_id"]) for f in jetzt["fehlende_angaben"]}
    assert {("titel_stelle", titel["id"]), ("titel_aktenzeichen", titel["id"])} <= fehlend


def test_dashboard_zaehlt_nebenforderung(umgebung: Umgebung) -> None:
    client = umgebung.client
    akte_id = akte(umgebung)
    nebenforderung(client, akte_id)
    antwort = client.get(f"{V}/dashboard/restschuld", params={"stichtag": STICHTAG})
    assert antwort.status_code == 200, antwort.text
    widget = antwort.json()
    assert (widget["nebenforderung"], widget["gesamt"]) == ("250.00", "1250.00")


def test_festschreibung_gesperrt(umgebung: Umgebung) -> None:
    """Keine Festschreibung, solange das Zeichen gilt oder die Nebenforderung nicht aufgeteilt
    ist (E-65); die Schnittstelle antwortet mit 409 und nennt den Grund."""
    client = umgebung.client
    akte_id = akte(umgebung)
    assert nebenforderung(client, akte_id).status_code == 201
    vortag = (heute() - timedelta(days=1)).isoformat()

    def festschreiben() -> Any:
        return client.post(f"{V}/akten/{akte_id}/festschreibungen", json={"stichtag": vortag})

    antwort = festschreiben()
    assert antwort.status_code == 409, antwort.text
    assert "als vollständig markiert" in antwort.json()["detail"]
    assert client.post(f"{V}/akten/{akte_id}/vollstaendig").status_code == 201
    antwort = festschreiben()
    assert antwort.status_code == 409, antwort.text
    assert "nach der Aufteilung" in antwort.json()["detail"]
    assert client.get(f"{V}/akten/{akte_id}/festschreibungen").json() == []
