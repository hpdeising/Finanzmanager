# SPDX-License-Identifier: AGPL-3.0-or-later
"""Betriebsart wechseln (Fachkonzept 11.1, Rechte; E-53, E-55, P-22).

Erfundene Personen: ``erika`` richtet den Haushalt ein und lädt ``jonas`` ein. Jeder Test läuft
in einer äußeren Transaktion, die am Ende zurückgerollt wird.
"""

import uuid
from typing import Any

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import func, select, text

from app.kern.audit import BENUTZER_EINSTELLUNG, AuditEintrag
from app.kern.haushalt import Haushalt
from tests.anmeldung import ANMELDENAME, richte_ein
from tests.api.test_schluesselwechsel_api import (
    Umgebung,
    V,
    als,
    benutzer_id,
    entferne,
    lade_ein,
    neue_akte,
)
from tests.api.test_schluesselwechsel_api import umgebung as _umgebung
from tests.kern.import_.test_camt053 import auszug, eintrag

umgebung = _umgebung  # Fixture aus test_schluesselwechsel_api
GETRENNT = {"betriebsart": "haushalt_getrennt"}
GEMEINSAM = {"betriebsart": "haushalt_gemeinsam"}


def wechsle(client: TestClient, eingabe: dict[str, str]) -> Any:
    return client.put("/api/haushalt/betriebsart", json=eingabe)


def betriebsart(client: TestClient) -> str:
    return client.get("/api/haushalt").json()["betriebsart"]


def zu_zweit(umgebung: Umgebung, betriebsart_: str = "haushalt_gemeinsam") -> TestClient:
    """Erika richtet ein und lädt Jonas ein; danach ist Erika angemeldet."""
    client = umgebung.client
    richte_ein(client)
    lade_ein(client, "jonas", betriebsart_)
    return client


def lauf(client: TestClient) -> str:
    antwort = client.post(
        "/api/import/laeufe",
        content=auszug(eintrag()),
        headers={"content-type": "application/octet-stream"},
        params={"dateiformat": "camt053"},
    )
    assert antwort.status_code == 201, antwort.text
    return antwort.json()["id"]


def akten(client: TestClient) -> dict[str, str]:
    return {a["id"]: a["stufe"] for a in client.get(f"{V}/akten").json()}


def protokoll(umgebung: Umgebung) -> list[tuple[str, list[str] | None, uuid.UUID]]:
    """Änderungen am Haushalt im Audit-Log; die erste kommt von der Annahme der Einladung.

    Ausstehende Trigger auslösen, wie in test_einladung_api: Die Tests laufen in einer
    äußeren Transaktion, und das Audit-Log schreibt erst beim Festschreiben."""
    with umgebung.fabrik() as session:
        session.execute(text("SET CONSTRAINTS ALL IMMEDIATE"))
        session.execute(text("SET CONSTRAINTS ALL DEFERRED"))
        session.execute(select(func.set_config(BENUTZER_EINSTELLUNG, "", True)))
        zeilen = session.execute(
            select(AuditEintrag.aktion, AuditEintrag.felder, AuditEintrag.benutzer_id)
            .where(AuditEintrag.entitaet_typ == "haushalt", AuditEintrag.aktion == "aendern")
            .order_by(AuditEintrag.id)
        ).all()
        session.commit()
    return [(a, f, b) for a, f, b in zeilen]


def test_gemeinsam_nach_getrennt(umgebung: Umgebung) -> None:
    """Nach dem Wechsel gelten Eigentum und Freigaben; bestehende Freigaben wirken sofort."""
    client = zu_zweit(umgebung)
    jonas = benutzer_id(client, "jonas")
    freigegeben = neue_akte(client)
    eigene = neue_akte(client)
    antwort = client.put(f"{V}/akten/{freigegeben}/freigaben/{jonas}", json={"stufe": "lesen"})
    assert antwort.status_code in {200, 204}, antwort.text
    als(client, "jonas")
    akte_jonas = neue_akte(client)
    lauf_jonas = lauf(client)
    assert akten(client) == {
        freigegeben: "bearbeiten",
        eigene: "bearbeiten",
        akte_jonas: "eigentuemer",
    }
    als(client, ANMELDENAME)
    assert lauf_jonas in [g["id"] for g in client.get("/api/import/laeufe").json()]
    vorher = protokoll(umgebung)

    antwort = wechsle(client, GETRENNT)

    assert antwort.status_code == 200, antwort.text
    erika = uuid.UUID(benutzer_id(client, ANMELDENAME))
    assert protokoll(umgebung) == [*vorher, ("aendern", ["betriebsart"], erika)]
    assert antwort.json()["betriebsart"] == "haushalt_getrennt"
    assert betriebsart(client) == "haushalt_getrennt"
    assert akten(client) == {freigegeben: "eigentuemer", eigene: "eigentuemer"}
    assert client.get(f"{V}/akten/{akte_jonas}").status_code == 404
    assert client.get("/api/import/laeufe").json() == []
    assert client.get(f"/api/import/laeufe/{lauf_jonas}").status_code == 404
    als(client, "jonas")
    assert akten(client) == {freigegeben: "lesen", akte_jonas: "eigentuemer"}
    assert client.get(f"{V}/akten/{eigene}").status_code == 404
    assert [g["id"] for g in client.get("/api/import/laeufe").json()] == [lauf_jonas]


def test_schon_getrennt_aendert_nichts(umgebung: Umgebung) -> None:
    client = zu_zweit(umgebung, "haushalt_getrennt")
    vorher = protokoll(umgebung)
    antwort = wechsle(client, GETRENNT)
    assert antwort.status_code == 200, antwort.text
    assert antwort.json()["betriebsart"] == "haushalt_getrennt"
    assert protokoll(umgebung) == vorher


def test_kein_weg_zurueck(umgebung: Umgebung) -> None:
    """P-22: Bis zur Klärung öffnet niemand einen getrennten Haushalt wieder für alle."""
    client = zu_zweit(umgebung, "haushalt_getrennt")
    vorher = protokoll(umgebung)
    antwort = wechsle(client, GEMEINSAM)
    assert antwort.status_code == 409, antwort.text
    # Texte für Benutzer nennen keine internen Kürzel (Vorgabe vom 14.12.2026).
    assert antwort.json()["detail"] == (
        "Ein getrennter Haushalt lässt sich nicht wieder für alle öffnen."
    )
    assert betriebsart(client) == "haushalt_getrennt"
    assert protokoll(umgebung) == vorher


def test_nur_ein_verwalter(umgebung: Umgebung) -> None:
    client = zu_zweit(umgebung)
    als(client, "jonas")
    antwort = wechsle(client, GETRENNT)
    assert antwort.status_code == 403, antwort.text
    assert betriebsart(client) == "haushalt_gemeinsam"


def test_in_einzel_nicht(umgebung: Umgebung) -> None:
    client = umgebung.client
    richte_ein(client)
    for eingabe in (GETRENNT, GEMEINSAM):
        antwort = wechsle(client, eingabe)
        assert antwort.status_code == 409, antwort.text
    assert betriebsart(client) == "einzel"


def test_nach_dem_entfernen_wieder_einzel(umgebung: Umgebung) -> None:
    """Ist nur noch ein Benutzer aktiv, gilt einzel (E-52); wechseln lässt sich dann nichts."""
    client = zu_zweit(umgebung)
    assert entferne(client, "jonas").status_code == 200
    assert client.post("/api/schluesselwechsel/abschnitt").json()["laeuft"] is False
    assert wechsle(client, GETRENNT).status_code == 409
    with umgebung.fabrik() as session:
        assert session.scalars(select(Haushalt.betriebsart)).one() == "einzel"


@pytest.mark.parametrize(
    "eingabe", [{"betriebsart": "einzel"}, {"betriebsart": "irgendwas"}, {}, {**GETRENNT, "x": 1}]
)
def test_ungueltige_eingabe(umgebung: Umgebung, eingabe: dict[str, object]) -> None:
    client = zu_zweit(umgebung)
    antwort = client.put("/api/haushalt/betriebsart", json=eingabe)
    assert antwort.status_code == 422, antwort.text
    assert betriebsart(client) == "haushalt_gemeinsam"
