# SPDX-License-Identifier: AGPL-3.0-or-later
"""Audit-Log über die Schnittstelle: Wer angemeldet ist, handelt (Fachkonzept 11.1, E-55).

Die Trigger des Audit-Logs sind zurückgestellt und feuern erst beim COMMIT; die Tests laufen
aber in einer äußeren Transaktion, die zurückgerollt wird. ``protokoll()`` löst die Trigger
deshalb aus und nimmt danach den Handelnden zurück. So prüft jede folgende Anfrage, dass sie
den Handelnden selbst setzt. Alle Namen sind erfunden.
"""

from collections.abc import Iterator
from typing import cast

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import Engine, func, select, text
from sqlalchemy.orm import Session, sessionmaker

from app.api import erzeuge_app
from app.kern.audit import BENUTZER_EINSTELLUNG, AuditEintrag
from app.kern.sicherheit import Benutzer
from tests.anmeldung import GUENSTIG, melde_an, richte_ein

V = "/api/verbindlichkeiten"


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


def protokoll(client: TestClient) -> list[tuple[str, str, str]]:
    """Ausstehende Trigger auslösen, Handelnden zurücknehmen und alle Einträge lesen.

    Jeder Eintrag als (Anmeldename, Entität, Aktion), in der Reihenfolge des Schreibens.
    """
    fabrik = cast("sessionmaker[Session]", cast(FastAPI, client.app).state.sitzungen)
    with fabrik() as session:
        session.execute(text("SET CONSTRAINTS ALL IMMEDIATE"))
        session.execute(text("SET CONSTRAINTS ALL DEFERRED"))
        session.execute(select(func.set_config(BENUTZER_EINSTELLUNG, "", True)))
        zeilen = session.execute(
            select(Benutzer.anmeldename, AuditEintrag.entitaet_typ, AuditEintrag.aktion)
            .join(Benutzer, Benutzer.id == AuditEintrag.benutzer_id)
            .order_by(AuditEintrag.id)
        ).all()
        session.commit()
    return [(z[0], z[1], z[2]) for z in zeilen]


def test_einrichtung_handelt_fuer_den_ersten_benutzer(client: TestClient) -> None:
    richte_ein(client, anmeldename="Erika")
    eintraege = protokoll(client)
    assert ("Erika", "benutzer", "anlegen") in eintraege
    assert ("Erika", "schluessel_umschlag", "anlegen") in eintraege
    assert {name for name, _, _ in eintraege} == {"Erika"}


def test_jede_angemeldete_anfrage_setzt_den_handelnden(client: TestClient) -> None:
    richte_ein(client, anmeldename="Erika")
    vorher = protokoll(client)
    antwort = client.post(f"{V}/glaeubiger", json={"name": "Muster Inkasso"})
    assert antwort.status_code == 201, antwort.text
    assert protokoll(client) == [*vorher, ("Erika", "glaeubiger", "anlegen")]


def test_anmeldung_selbst_ist_kein_eintrag(client: TestClient) -> None:
    """P-24: Anmeldungen und Fehlversuche stehen nicht im Audit-Log."""
    richte_ein(client, anmeldename="Erika")
    vorher = protokoll(client)
    client.cookies.clear()
    fehlschlag = client.post("/api/anmeldung", json={"anmeldename": "Erika", "passwort": "falsch"})
    assert fehlschlag.status_code == 401
    melde_an(client, anmeldename="Erika")
    assert protokoll(client) == vorher
