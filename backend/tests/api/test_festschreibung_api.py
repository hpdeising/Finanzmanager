# SPDX-License-Identifier: AGPL-3.0-or-later
"""Festschreibung über die Schnittstelle (Fachkonzept Kap. 4.5, 5.2 Schritt 7, 11.1; E-25).

Festschreiben und die Liste der Festschreibungen einer Akte, mit Rechten wie bei anderen
Änderungen an der Akte und einem Eintrag im Audit-Log. Die Beträge prüfen die Tests des Moduls
und das Golden File GK-0002. Alle Namen und Beträge sind erfunden; jeder Test läuft in einer
äußeren Transaktion, die am Ende zurückgerollt wird.
"""

from datetime import timedelta
from decimal import Decimal
from typing import Any

from fastapi.testclient import TestClient

from app.kern.zeit import heute
from tests.anmeldung import ANMELDENAME
from tests.api.test_api import akte_mit_hauptforderung
from tests.api.test_rechte_api import GAST, als, gib_frei, zu_zweit
from tests.api.test_vertreter_api import Umgebung, audit, client, umgebung

__all__ = ["client", "umgebung"]

V = "/api/verbindlichkeiten"


def festschreiben(client: TestClient, akte_id: str, stichtag: str) -> Any:
    return client.post(f"{V}/akten/{akte_id}/festschreibungen", json={"stichtag": stichtag})


def liste(client: TestClient, akte_id: str) -> Any:
    antwort = client.get(f"{V}/akten/{akte_id}/festschreibungen")
    assert antwort.status_code == 200, antwort.text
    return antwort.json()


def zahlung(client: TestClient, akte_id: str, datum: str, betrag: str) -> str:
    antwort = client.post(f"{V}/akten/{akte_id}/zahlungen", json={"datum": datum, "betrag": betrag})
    assert antwort.status_code == 201, antwort.text
    return antwort.json()["id"]


def test_festschreiben_und_liste(client: TestClient) -> None:
    akte_id = akte_mit_hauptforderung(client)
    zahlung_id = zahlung(client, akte_id, "2024-03-15", "200.00")
    assert liste(client, akte_id) == []

    antwort = festschreiben(client, akte_id, "2024-03-31")
    assert antwort.status_code == 201, antwort.text
    (eintrag,) = liste(client, akte_id)
    assert eintrag["id"] == antwort.json()["id"]
    assert (eintrag["stichtag"], eintrag["vorige"]) == ("2024-03-31", None)
    assert [b["art"] for b in eintrag["buchungen"]] == ["zinslauf", "anrechnung"]
    for buchung in eintrag["buchungen"]:
        assert buchung["korrigiert"] is None
        assert "31.03.2024" in buchung["text"]
        # Beträge als Text, je Buchung Summe null (Kap. 4.1).
        assert all(isinstance(p["betrag"], str) for p in buchung["posten"])
        assert sum(Decimal(p["betrag"]) for p in buchung["posten"]) == 0
    anrechnung = eintrag["buchungen"][1]["posten"]
    assert {"konto": "Zahlungen", "betrag": "-200.00"} in anrechnung

    # Ein Storno im festgeschriebenen Zeitraum führt zur Korrekturbuchung der nächsten.
    storno = client.post(f"{V}/akten/{akte_id}/zahlungen/{zahlung_id}/storno")
    assert storno.status_code == 204, storno.text
    assert festschreiben(client, akte_id, "2024-06-30").status_code == 201
    _, zweite = liste(client, akte_id)
    assert zweite["vorige"] == "2024-03-31"
    korrekturen = [b for b in zweite["buchungen"] if b["korrigiert"] == "2024-03-31"]
    assert {b["art"] for b in korrekturen} >= {"anrechnung"}
    assert all("Korrektur" in b["text"] for b in korrekturen)


def test_stichtag_abgelehnt(client: TestClient) -> None:
    akte_id = akte_mit_hauptforderung(client)
    heutiger = heute()
    for stichtag in (heutiger, heutiger + timedelta(days=3)):
        antwort = festschreiben(client, akte_id, stichtag.isoformat())
        assert antwort.status_code == 422, antwort.text
        assert "Vortag" in antwort.json()["detail"]
    assert festschreiben(client, akte_id, "2024-03-31").status_code == 201
    for stichtag in ("2024-03-31", "2024-02-29"):
        antwort = festschreiben(client, akte_id, stichtag)
        assert antwort.status_code == 422, antwort.text
        assert "vorigen" in antwort.json()["detail"]
    assert len(liste(client, akte_id)) == 1


def test_vortag_ist_moeglich(client: TestClient) -> None:
    """Der Stichtag darf auf dem Vortag liegen (E-25)."""
    akte_id = akte_mit_hauptforderung(client)
    vortag = heute() - timedelta(days=1)
    antwort = festschreiben(client, akte_id, vortag.isoformat())
    assert antwort.status_code == 201, antwort.text
    assert [e["stichtag"] for e in liste(client, akte_id)] == [vortag.isoformat()]


def test_audit_log(umgebung: Umgebung, client: TestClient) -> None:
    akte_id = akte_mit_hauptforderung(client)
    festschreibung_id = festschreiben(client, akte_id, "2024-03-31").json()["id"]
    assert ("anlegen", None) in audit(umgebung, "festschreibung", akte_id)
    assert ("anlegen", None) in audit(umgebung, "festschreibung_buchung", festschreibung_id)


def test_rechte_wie_bei_anderen_aenderungen(umgebung: Umgebung) -> None:
    """Lesen ab Stufe ``lesen``, festschreiben ab ``bearbeiten`` (Kap. 11.1, E-54)."""
    client = umgebung.client
    zu_zweit(client, "haushalt_getrennt")
    akte_id = akte_mit_hauptforderung(client)
    assert gib_frei(client, akte_id, "lesen").status_code == 204
    als(client, GAST)
    assert liste(client, akte_id) == []
    assert festschreiben(client, akte_id, "2024-03-31").status_code == 403
    als(client, ANMELDENAME)
    assert gib_frei(client, akte_id, "bearbeiten").status_code == 204
    als(client, GAST)
    assert festschreiben(client, akte_id, "2024-03-31").status_code == 201
    assert len(liste(client, akte_id)) == 1


def test_akte_mit_festschreibung_bleibt(client: TestClient) -> None:
    """Eine Akte mit Festschreibung lässt sich nicht löschen (E-45), auch ohne Bestandteil."""
    glaeubiger = client.post(f"{V}/glaeubiger", json={"name": "Muster Inkasso"}).json()["id"]
    akte_id = client.post(f"{V}/akten", json={"glaeubiger_id": glaeubiger}).json()["id"]
    assert festschreiben(client, akte_id, "2024-03-31").status_code == 201
    assert client.delete(f"{V}/akten/{akte_id}").status_code == 409
    assert len(liste(client, akte_id)) == 1
