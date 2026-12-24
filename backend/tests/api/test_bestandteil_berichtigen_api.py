# SPDX-License-Identifier: AGPL-3.0-or-later
"""Bestandteil berichtigen und stornieren über die Schnittstelle (Fachkonzept Kap. 4.1, 11.1).

Alle Namen und Beträge sind erfunden.
"""

import uuid
from typing import Any

from fastapi.testclient import TestClient
from sqlalchemy import select

from app.kern.zeit import heute
from app.module.verbindlichkeiten.db import BestandteilZeile
from tests.api.test_api import akte_mit_hauptforderung
from tests.api.test_rechte_api import GAST, als, gib_frei, zu_zweit
from tests.api.test_vertreter_api import Umgebung, audit, client, umgebung

__all__ = ["client", "umgebung"]

V = "/api/verbindlichkeiten"
ANGABEN = {
    "kennung": "hauptforderung",
    "betrag": "1100.00",
    "entstanden_am": "2024-01-15",
    "faellig_am": None,
    "kenntnis_am": None,
}


def sende(client: TestClient, akte_id: str, aktion: str, **werte: object) -> Any:
    return client.post(f"{V}/akten/{akte_id}/bestandteile/{aktion}", json=werte)


def lies(client: TestClient, akte_id: str) -> Any:
    antwort = client.get(f"{V}/akten/{akte_id}")
    assert antwort.status_code == 200, antwort.text
    return antwort.json()


def test_berichtigen_und_stornieren(umgebung: Umgebung, client: TestClient) -> None:
    akte_id = akte_mit_hauptforderung(client)
    antwort = sende(client, akte_id, "berichtigung", **ANGABEN)
    assert antwort.status_code == 204, antwort.text
    (teil,) = lies(client, akte_id)["bestandteile"]
    assert (teil["betrag"], teil["storniert_am"]) == ("1100.00", None)

    assert sende(client, akte_id, "storno", kennung="hauptforderung").status_code == 204
    akte = lies(client, akte_id)
    (teil,) = akte["bestandteile"]
    assert (teil["storniert_am"], teil["aufgeteilt_am"]) == (heute().isoformat(), None)
    # Ohne Forderung ist nichts offen, aber auch nichts ausgeglichen.
    assert akte["berechnung"]["restschuld"] == "0.00"
    assert akte["status"]["status"] == "offen"

    noch_einmal = sende(client, akte_id, "storno", kennung="hauptforderung")
    assert noch_einmal.status_code == 422
    assert "schon storniert" in noch_einmal.json()["detail"]
    with umgebung.fabrik() as session:
        bestandteil_id = session.scalars(
            select(BestandteilZeile.id).where(BestandteilZeile.akte_id == uuid.UUID(akte_id))
        ).one()
    felder = [f for _, f in audit(umgebung, "bestandteil", str(bestandteil_id)) if f is not None]
    assert any("ursprungsbetrag" in f for f in felder)


def test_irrtuemlich_geschlossene_akte_zeigt_ihre_bestandteile(client: TestClient) -> None:
    akte_id = akte_mit_hauptforderung(client)
    assert client.post(f"{V}/akten/{akte_id}/irrtuemlich").status_code == 204
    (teil,) = lies(client, akte_id)["bestandteile"]
    assert teil["storniert_am"] is None
    assert sende(client, akte_id, "berichtigung", **ANGABEN).status_code == 409


def test_nur_ab_bearbeiten(umgebung: Umgebung) -> None:
    client = umgebung.client
    zu_zweit(client, "haushalt_getrennt")
    akte_id = akte_mit_hauptforderung(client)
    assert gib_frei(client, akte_id, "lesen").status_code == 204
    als(client, GAST)
    assert sende(client, akte_id, "berichtigung", **ANGABEN).status_code == 403
    assert sende(client, akte_id, "storno", kennung="hauptforderung").status_code == 403
