# SPDX-License-Identifier: AGPL-3.0-or-later
"""Dubletten beim Einlesen und Kategorien für mehrere Umsätze über die Schnittstelle (Fachkonzept
Kap. 4.5, 8; E-68). Alle Namen und Beträge sind erfunden.
"""

import uuid
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import Engine

from tests.anmeldung import richte_ein
from tests.api.test_kategorien_api import neue_kategorie
from tests.api.test_konten_api import (
    K,
    importiere,
    konto,
    neuer_umsatz,
    neues_konto,
    offene_umgebung,
    umsaetze,
)
from tests.api.test_rechte_api import GAST, als, zu_zweit
from tests.api.test_schluesselwechsel_api import Umgebung
from tests.kern.import_.test_camt053 import auszug, eintrag

OFFEN = ["moegliche_dublette"]


@pytest.fixture
def umgebung(app_engine: Engine, tmp_path: Path) -> Iterator[Umgebung]:
    with offene_umgebung(app_engine, tmp_path) as offen:
        yield offen


@pytest.fixture
def client(umgebung: Umgebung) -> TestClient:
    richte_ein(umgebung.client)
    return umgebung.client


def lies_ein(client: TestClient, konto_id: str, *eintraege: str) -> str:
    antwort = importiere(client, konto_id, auszug(*eintraege))
    assert antwort.status_code == 201, antwort.text
    return antwort.json()["id"]


def lauf(client: TestClient, konto_id: str, import_id: str) -> Any:
    laeufe = client.get(f"{K}/bankkonten/{konto_id}/importe").json()
    return next(i for i in laeufe if i["id"] == import_id)


def entscheide(client: TestClient, umsatz_id: str, *, doppelt: bool) -> None:
    antwort = client.post(f"{K}/umsaetze/{umsatz_id}/dublette", json={"ist_dublette": doppelt})
    assert antwort.status_code == 204, antwort.text


def bestaetige(client: TestClient, import_id: str, anzahl: int) -> Any:
    return client.post(f"{K}/importe/{import_id}/dubletten", json={"anzahl": anzahl})


def test_von_hand_erfasst_und_danach_eingelesen(client: TestClient) -> None:
    """Der Umsatz zählt nur einmal, auch wenn derselbe Tag später noch einmal eingelesen wird."""
    konto_id = neues_konto(client)
    hand = neuer_umsatz(
        client, konto_id, "-150.00", buchungstag="2025-02-01", gegenueber="Beispielmarkt"
    )
    erster = lies_ein(client, konto_id, eintrag(betrag="150.00"), eintrag(betrag="20.00"))
    assert konto(client, konto_id)["stand"] == "830.00"
    [offen] = umsaetze(client, staende=OFFEN)["umsaetze"]
    assert offen["gleicht"] == {
        "id": hand,
        "buchungstag": "2025-02-01",
        "gegenueber": "Beispielmarkt",
        "verwendungszweck": None,
        "herkunft": "hand",
        "stand": "gebucht",
        "selbe_datei": False,
    }
    # Ein ungefährer Treffer bleibt eine einzelne Entscheidung.
    assert lauf(client, konto_id, erster)["aus_frueherem_import"] == 0
    assert bestaetige(client, erster, 1).status_code == 409
    entscheide(client, offen["id"], doppelt=True)

    zweiter = lies_ein(client, konto_id, eintrag(betrag="150.00"), eintrag(betrag="20.00"))
    assert konto(client, konto_id)["stand"] == "830.00"
    assert lauf(client, konto_id, zweiter)["aus_frueherem_import"] == 2


def test_ueberlappende_auszuege_gemeinsam_bestaetigen(client: TestClient) -> None:
    konto_id = neues_konto(client)
    alt = [eintrag(betrag=b) for b in ("10.00", "20.00", "30.00")]
    lies_ein(client, konto_id, *alt)
    neu = [eintrag(betrag="40.00"), eintrag(betrag="40.00")]
    zweiter = lies_ein(client, konto_id, *alt, *neu)
    stand = lauf(client, konto_id, zweiter)
    assert (stand["moegliche_dubletten"], stand["aus_frueherem_import"]) == (4, 3)
    assert bestaetige(client, zweiter, 4).status_code == 409  # nicht die gezeigte Zahl
    assert bestaetige(client, zweiter, 3).status_code == 204
    # Gleiche Zeilen derselben Datei bleiben offen.
    [offen] = umsaetze(client, staende=OFFEN)["umsaetze"]
    assert (offen["betrag"], offen["gleicht"]["selbe_datei"]) == ("-40.00", True)
    assert konto(client, konto_id)["stand"] == "900.00"
    assert bestaetige(client, zweiter, 3).status_code == 409
    # Jede Entscheidung lässt sich einzeln zurücknehmen.
    einer = umsaetze(client, staende=["dublette"])["umsaetze"][0]
    entscheide(client, einer["id"], doppelt=False)
    assert umsaetze(client, staende=["dublette"])["anzahl"] == 2


def test_storno_oeffnet_die_dublette_wieder(client: TestClient) -> None:
    """Sonst zählte nach dem Zurücknehmen des ersten Auszugs keiner der beiden."""
    konto_id = neues_konto(client)
    erster = lies_ein(client, konto_id, eintrag(betrag="10.00"))
    zweiter = lies_ein(client, konto_id, eintrag(betrag="10.00"))
    assert bestaetige(client, zweiter, 1).status_code == 204
    assert client.post(f"{K}/importe/{erster}/storno").status_code == 204
    assert konto(client, konto_id)["moegliche_dubletten"] == 1
    [offen] = umsaetze(client, staende=OFFEN)["umsaetze"]
    assert offen["gleicht"]["stand"] == "storniert"
    assert lauf(client, konto_id, zweiter)["aus_frueherem_import"] == 0
    entscheide(client, offen["id"], doppelt=False)
    assert konto(client, konto_id)["stand"] == "990.00"
    assert umsaetze(client)["umsaetze"][0]["gleicht"] is None


def test_korrektur_behaelt_die_dublette(client: TestClient) -> None:
    konto_id = neues_konto(client)
    hand = neuer_umsatz(client, konto_id, "-10.00")
    lies_ein(client, konto_id, eintrag(betrag="10.00"))
    [offen] = umsaetze(client, staende=OFFEN)["umsaetze"]
    entscheide(client, offen["id"], doppelt=True)
    antwort = client.post(
        f"{K}/umsaetze/{hand}/korrektur",
        json={"buchungstag": "2025-02-02", "betrag": "-10.00", "gegenueber": "Beispielmarkt"},
    )
    assert antwort.status_code == 201, antwort.text
    [dublette] = umsaetze(client, staende=["dublette"])["umsaetze"]
    assert dublette["gleicht"]["id"] == antwort.json()["id"]
    assert konto(client, konto_id)["stand"] == "990.00"


@pytest.mark.parametrize("betriebsart", ["haushalt_gemeinsam", "haushalt_getrennt"])
def test_nur_der_eigentuemer(umgebung: Umgebung, betriebsart: str) -> None:
    client = umgebung.client
    zu_zweit(client, betriebsart)
    konto_id = neues_konto(client, sichtbar=True)
    umsatz_id = neuer_umsatz(client, konto_id, "-5.00")
    lies_ein(client, konto_id, eintrag())
    zweiter = lies_ein(client, konto_id, eintrag())
    assert bestaetige(client, str(uuid.uuid4()), 1).status_code == 404
    als(client, GAST)
    assert bestaetige(client, zweiter, 1).status_code == 403
    antwort = client.put(
        f"{K}/umsaetze/kategorie", json={"umsatz_ids": [umsatz_id], "kategorie_id": None}
    )
    assert antwort.status_code == 403


def test_eine_kategorie_fuer_mehrere(client: TestClient) -> None:
    """Ganz oder gar nicht."""
    konto_id = neues_konto(client)
    ausgaben = [neuer_umsatz(client, konto_id, b) for b in ("-5.00", "-7.50")]
    einnahme = neuer_umsatz(client, konto_id, "9.00")
    strom = neue_kategorie(client, "Beispielstrom")

    def setze(ids: list[str], kategorie_id: str | None) -> Any:
        return client.put(
            f"{K}/umsaetze/kategorie", json={"umsatz_ids": ids, "kategorie_id": kategorie_id}
        )

    assert setze([*ausgaben, einnahme], strom).status_code == 422
    assert umsaetze(client, kategorie_id=strom)["anzahl"] == 0
    assert setze([*ausgaben, ausgaben[0]], strom).status_code == 204
    treffer = umsaetze(client, kategorie_id=strom)["umsaetze"]
    assert sorted(u["kategorien"][0]["betrag"] for u in treffer) == ["-5.00", "-7.50"]
    assert setze(ausgaben, None).status_code == 204
    assert umsaetze(client, ohne_kategorie=True)["anzahl"] == 3
    assert setze([], strom).status_code == 422
