# SPDX-License-Identifier: AGPL-3.0-or-later
"""Einladung über die Schnittstelle (Fachkonzept 11.1, E-51, E-53).

Jeder Test läuft in einer äußeren Transaktion, die am Ende zurückgerollt wird. Alle Namen sind
erfunden.
"""

import re
import uuid
from collections.abc import Iterator
from typing import Any, cast

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import Engine, func, select, text
from sqlalchemy.orm import Session, sessionmaker

from app.api import erzeuge_app
from app.kern.audit import BENUTZER_EINSTELLUNG, AuditEintrag
from app.kern.haushalt import Haushalt
from app.kern.sicherheit import Benutzer
from app.kern.sicherung import Sicherungsauftrag
from app.kern.web.abhaengigkeiten import CSRF_HEADER
from app.kern.web.einladung import CODE_FALSCH
from tests.anmeldung import ANMELDENAME, GUENSTIG, melde_an, richte_ein

E = "/api/einladungen"
ANNAHME = "/api/einladung/annahme"
GAST = "jonas"
GAST_PASSWORT = "Gurkensalat-mit-Dill"
CODEFORM = re.compile(r"^[A-HJ-NP-Z2-9]{4}-[A-HJ-NP-Z2-9]{4}-[A-HJ-NP-Z2-9]{4}$")


@pytest.fixture
def client(app_engine: Engine) -> Iterator[TestClient]:
    with app_engine.connect() as verbindung:
        transaktion = verbindung.begin()
        fabrik = sessionmaker(
            bind=verbindung, join_transaction_mode="create_savepoint", expire_on_commit=False
        )
        try:
            with TestClient(erzeuge_app(fabrik, passwort_hasher=GUENSTIG)) as testclient:
                yield testclient
        finally:
            transaktion.rollback()


def datenbank(client: TestClient) -> Session:
    fabrik = cast("sessionmaker[Session]", cast(FastAPI, client.app).state.sitzungen)
    return fabrik()


def lade_ein(client: TestClient, betriebsart: str | None = "haushalt_gemeinsam") -> dict[str, Any]:
    antwort = client.post(E, json={} if betriebsart is None else {"betriebsart": betriebsart})
    assert antwort.status_code == 201, antwort.text
    return antwort.json()


def nimm_an(
    client: TestClient, code: str, anmeldename: str = GAST, passwort: str = GAST_PASSWORT
) -> Any:
    """Annahme ohne Sitzung, wie auf einem anderen Gerät."""
    client.cookies.clear()
    client.headers.pop(CSRF_HEADER, None)
    return client.post(
        ANNAHME, json={"einladungscode": code, "anmeldename": anmeldename, "passwort": passwort}
    )


@pytest.fixture
def eingerichtet(client: TestClient) -> TestClient:
    richte_ein(client)
    return client


# --- Einladen ------------------------------------------------------------------------------------


def test_verwalter_laedt_ein(eingerichtet: TestClient) -> None:
    daten = lade_ein(eingerichtet)
    assert CODEFORM.match(daten["einladungscode"])
    assert daten["betriebsart"] == "haushalt_gemeinsam"
    liste = eingerichtet.get(E)
    assert liste.status_code == 200
    assert [e["id"] for e in liste.json()] == [daten["id"]]
    # Der Code steht nur in der Antwort, die ihn erzeugt hat.
    assert "einladungscode" not in liste.json()[0]
    assert daten["einladungscode"] not in liste.text


@pytest.mark.parametrize("betriebsart", [None, "einzel", "irgendwas"])
def test_zweite_person_braucht_eine_betriebsart(
    eingerichtet: TestClient, betriebsart: str | None
) -> None:
    antwort = eingerichtet.post(E, json={"betriebsart": betriebsart})
    assert antwort.status_code == 422
    assert eingerichtet.get(E).json() == []


def test_einladen_braucht_eine_sitzung(client: TestClient) -> None:
    richte_ein(client)
    client.cookies.clear()
    assert client.post(E, json={"betriebsart": "haushalt_gemeinsam"}).status_code == 401
    assert client.get(E).status_code == 401


# --- Annehmen ------------------------------------------------------------------------------------


def test_annahme_meldet_an(eingerichtet: TestClient) -> None:
    code = lade_ein(eingerichtet, "haushalt_getrennt")["einladungscode"]
    antwort = nimm_an(eingerichtet, code.lower())
    assert antwort.status_code == 201, antwort.text
    daten = antwort.json()
    assert daten["angemeldet"]
    assert daten["anmeldename"] == GAST
    assert daten["wiederherstellungsschluessel"]
    assert not daten["wiederherstellung_bestaetigt"]
    assert daten["sicherungsauftrag"] is not None
    eingerichtet.headers[CSRF_HEADER] = daten["csrf_token"]
    sitzung = eingerichtet.get("/api/sitzung").json()
    assert sitzung["anmeldename"] == GAST
    assert sitzung["wiederherstellungsschluessel"] is None
    with datenbank(eingerichtet) as session:
        auftrag = session.get_one(Sicherungsauftrag, uuid.UUID(daten["sicherungsauftrag"]))
        assert auftrag.anlass == "einladung_angenommen"
        assert session.scalars(select(Haushalt.betriebsart)).all() == ["haushalt_getrennt"]
        gast = session.scalars(select(Benutzer).where(Benutzer.anmeldename == GAST)).one()
        assert not gast.verwalter


def test_gast_ist_kein_verwalter(eingerichtet: TestClient) -> None:
    code = lade_ein(eingerichtet)["einladungscode"]
    eingerichtet.headers[CSRF_HEADER] = nimm_an(eingerichtet, code).json()["csrf_token"]
    assert eingerichtet.post(E, json={}).status_code == 403
    assert eingerichtet.get(E).status_code == 403
    assert eingerichtet.delete(f"{E}/{uuid.uuid4()}").status_code == 403


def test_danach_meldet_sich_der_gast_an(eingerichtet: TestClient) -> None:
    code = lade_ein(eingerichtet)["einladungscode"]
    nimm_an(eingerichtet, code)
    eingerichtet.cookies.clear()
    melde_an(eingerichtet, anmeldename=GAST, passwort=GAST_PASSWORT)
    assert eingerichtet.get("/api/sitzung").json()["anmeldename"] == GAST


def test_falscher_code_antwortet_gleich(eingerichtet: TestClient) -> None:
    daten = lade_ein(eingerichtet)
    code = daten["einladungscode"]
    falsch = "AAAA-AAAA-AAAA" if code != "AAAA-AAAA-AAAA" else "BBBB-BBBB-BBBB"
    antwort = nimm_an(eingerichtet, falsch)
    assert antwort.status_code == 403
    assert antwort.json() == {"detail": CODE_FALSCH}
    assert nimm_an(eingerichtet, code).status_code == 201
    # Verbraucht: dieselbe Antwort wie bei einem falschen Code.
    zweite = nimm_an(eingerichtet, code, anmeldename="mila")
    assert zweite.status_code == 403
    assert zweite.json() == antwort.json()


@pytest.mark.parametrize(
    ("anmeldename", "passwort"), [(ANMELDENAME.upper(), GAST_PASSWORT), (GAST, "kurz")]
)
def test_ungueltige_angaben_verbrauchen_nichts(
    eingerichtet: TestClient, anmeldename: str, passwort: str
) -> None:
    code = lade_ein(eingerichtet)["einladungscode"]
    antwort = nimm_an(eingerichtet, code, anmeldename=anmeldename, passwort=passwort)
    assert antwort.status_code == 422
    assert code not in antwort.text
    assert nimm_an(eingerichtet, code).status_code == 201


def test_annahme_verlangt_genau_die_felder(client: TestClient) -> None:
    richte_ein(client)
    antwort = nimm_an(client, "AAAA-AAAA-AAAA")
    assert antwort.status_code == 403
    zuviel = client.post(
        ANNAHME,
        json={
            "einladungscode": "AAAA-AAAA-AAAA",
            "anmeldename": GAST,
            "passwort": GAST_PASSWORT,
            "verwalter": True,
        },
    )
    assert zuviel.status_code == 422


# --- Zurückziehen --------------------------------------------------------------------------------


def test_zurueckziehen(eingerichtet: TestClient) -> None:
    daten = lade_ein(eingerichtet)
    assert eingerichtet.delete(f"{E}/{daten['id']}").status_code == 204
    assert eingerichtet.delete(f"{E}/{daten['id']}").status_code == 404
    assert eingerichtet.get(E).json() == []
    assert nimm_an(eingerichtet, daten["einladungscode"]).status_code == 403


# --- Audit-Log -----------------------------------------------------------------------------------


def protokoll(client: TestClient) -> list[tuple[str, str, str]]:
    """Ausstehende Trigger auslösen und Handelnden zurücknehmen, wie in test_audit_log_api.

    Die Tests laufen in einer äußeren Transaktion; ohne diesen Schritt feuerten alle Trigger
    erst am Ende, mit dem zuletzt gesetzten Handelnden.
    """
    with datenbank(client) as session:
        session.execute(text("SET CONSTRAINTS ALL IMMEDIATE"))
        session.execute(text("SET CONSTRAINTS ALL DEFERRED"))
        session.execute(select(func.set_config(BENUTZER_EINSTELLUNG, "", True)))
        zeilen = session.execute(
            select(Benutzer.anmeldename, AuditEintrag.entitaet_typ, AuditEintrag.aktion)
            .join(Benutzer, Benutzer.id == AuditEintrag.benutzer_id)
            .where(AuditEintrag.entitaet_typ.in_(["einladung", "haushalt"]))
            .order_by(AuditEintrag.id)
        ).all()
        session.commit()
    return [(z[0], z[1], z[2]) for z in zeilen]


def test_audit_log(eingerichtet: TestClient) -> None:
    """Einladen handelt für den Verwalter, die Annahme für die neue Person (E-55)."""
    protokoll(eingerichtet)
    daten = lade_ein(eingerichtet)
    assert protokoll(eingerichtet) == [(ANMELDENAME, "einladung", "anlegen")]
    nimm_an(eingerichtet, daten["einladungscode"])
    assert protokoll(eingerichtet) == [
        (ANMELDENAME, "einladung", "anlegen"),
        (GAST, "einladung", "loeschen"),
        (GAST, "haushalt", "aendern"),
    ]
