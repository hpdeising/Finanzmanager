# SPDX-License-Identifier: AGPL-3.0-or-later
"""Akte als irrtümlich angelegt schließen (Fachkonzept Kap. 6, E-46, Entscheidung vom 08.12.2026).

In einer Transaktion werden alle noch nicht stornierten Buchungen der Akte storniert, dann wird
das Ereignis ``akte_irrtuemlich`` erfasst. Danach ist die Akte geschlossen, ohne Aufgaben,
Fristen und Warnungen, und nimmt nichts mehr an. Jeder Test läuft in einer äußeren Transaktion,
die am Ende zurückgerollt wird. Alle Namen und Beträge sind erfunden.
"""

import uuid
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import Engine, text
from sqlalchemy.orm import Session, sessionmaker

from app.api import erzeuge_app
from app.kern.dokumente import Ablage
from app.kern.zeit import heute
from tests.anmeldung import GUENSTIG, richte_ein
from tests.datenbank import roh_sperre
from tests.kern.dokumente.beispiele import PDF
from tests.kern.import_.test_camt053 import auszug, eintrag

V = "/api/verbindlichkeiten"
IBAN = "DE02120300000000202051"


@pytest.fixture
def verbindung(app_engine: Engine) -> Iterator[sessionmaker[Session]]:
    with app_engine.connect() as roh:
        transaktion = roh.begin()
        try:
            yield sessionmaker(
                bind=roh, join_transaction_mode="create_savepoint", expire_on_commit=False
            )
        finally:
            transaktion.rollback()


@pytest.fixture
def client(verbindung: sessionmaker[Session], tmp_path: Path) -> Iterator[TestClient]:
    app = erzeuge_app(verbindung, passwort_hasher=GUENSTIG, dokumente=Ablage(tmp_path))
    with TestClient(app) as testclient:
        richte_ein(testclient)
        yield testclient


def neue_akte(client: TestClient, aktenzeichen: str = "AZ4711") -> str:
    glaeubiger = client.post(f"{V}/glaeubiger", json={"name": "Muster Inkasso", "iban": IBAN})
    assert glaeubiger.status_code == 201, glaeubiger.text
    antwort = client.post(
        f"{V}/akten",
        json={"glaeubiger_id": glaeubiger.json()["id"], "aktenzeichen_glaeubiger": aktenzeichen},
    )
    assert antwort.status_code == 201, antwort.text
    return antwort.json()["id"]


def gebuchte_akte(client: TestClient, aktenzeichen: str = "AZ4711") -> str:
    """Akte mit Bestandteil, Zahlung und Vollstreckungsbescheid: drei Buchungen sind offen."""
    akte = neue_akte(client, aktenzeichen)
    for kennung, art in (("hauptforderung", "hauptforderung"), ("kosten", "kosten_verfahren")):
        antwort = client.post(
            f"{V}/akten/{akte}/bestandteile",
            json={
                "kennung": kennung,
                "art": art,
                "betrag": "100.00",
                "entstanden_am": "2024-01-15",
                "zinsregeln": [{"typ": "fest", "ab": "2024-02-01", "satz": "5"}],
            },
        )
        assert antwort.status_code == 201, antwort.text
    zahlung = client.post(
        f"{V}/akten/{akte}/zahlungen", json={"datum": "2025-03-01", "betrag": "10.00"}
    )
    assert zahlung.status_code == 201, zahlung.text
    ereignis = client.post(
        f"{V}/akten/{akte}/ereignisse",
        json={"typ": "zustellung_vollstreckungsbescheid", "datum": "2025-06-20"},
    )
    assert ereignis.status_code == 201, ereignis.text
    return akte


def detail(client: TestClient, akte: str) -> Any:
    antwort = client.get(f"{V}/akten/{akte}")
    assert antwort.status_code == 200, antwort.text
    return antwort.json()


def schliesse(client: TestClient, akte: str) -> Any:
    return client.post(f"{V}/akten/{akte}/irrtuemlich")


def offene_buchungen(verbindung: sessionmaker[Session], akte: str) -> int:
    with verbindung() as session:
        return int(
            session.execute(
                text(
                    "SELECT count(DISTINCT b.id) FROM akte_konto ak"
                    " JOIN posting p ON p.konto_id = ak.konto_id"
                    " JOIN buchung b ON b.id = p.buchung_id"
                    " WHERE ak.akte_id = :a AND b.storno_von IS NULL"
                    " AND NOT EXISTS (SELECT 1 FROM buchung s WHERE s.storno_von = b.id)"
                ),
                {"a": akte},
            ).scalar_one()
        )


def test_rueckfrage_nennt_die_zahl_der_stornos(client: TestClient) -> None:
    akte = gebuchte_akte(client)
    assert detail(client, akte)["irrtuemlich"] == {
        "geschlossen": False,
        "moeglich": True,
        "stornos": 3,  # zwei Bestandteile, eine Zahlung
        "grund": None,
    }


def test_schliessen_storniert_alles_in_einer_transaktion(
    client: TestClient, verbindung: sessionmaker[Session]
) -> None:
    akte = gebuchte_akte(client)
    assert offene_buchungen(verbindung, akte) == 3

    assert schliesse(client, akte).status_code == 204

    assert offene_buchungen(verbindung, akte) == 0
    inhalt = detail(client, akte)
    assert inhalt["irrtuemlich"] == {
        "geschlossen": True,
        "moeglich": False,
        "stornos": 0,
        "grund": "Die Akte ist schon als irrtümlich angelegt geschlossen.",
    }
    typen = [(e["typ"], e["storniert"]) for e in inhalt["ereignisse"]]
    # Die Buchungen bleiben sichtbar: die Zahlung steht da, storniert.
    assert ("zahlung", True) in typen
    assert ("akte_irrtuemlich", False) in typen
    irrtum = next(e for e in inhalt["ereignisse"] if e["typ"] == "akte_irrtuemlich")
    assert irrtum["datum"] == heute().isoformat()


def test_status_geschlossen_ohne_aufgaben_fristen_warnungen(client: TestClient) -> None:
    akte = gebuchte_akte(client)
    vorher = detail(client, akte)
    assert vorher["fristen"]  # der Vollstreckungsbescheid hat eine Frist ausgelöst

    assert schliesse(client, akte).status_code == 204

    inhalt = detail(client, akte)
    assert inhalt["status"]["status"] == "geschlossen"
    assert inhalt["status"]["aufgaben"] == []
    assert inhalt["status"]["warnungen"] == []
    assert inhalt["status"]["merkmale"] == []
    assert inhalt["fristen"] == []
    assert inhalt["verjaehrung"] == []
    assert inhalt["berechnung"] is None


def test_zweites_schliessen_wird_abgewiesen(client: TestClient) -> None:
    akte = gebuchte_akte(client)
    assert schliesse(client, akte).status_code == 204
    antwort = schliesse(client, akte)
    assert antwort.status_code == 409
    assert antwort.json()["detail"] == "Die Akte ist schon als irrtümlich angelegt geschlossen."


def test_ohne_buchungen_wird_geloescht_nicht_geschlossen(client: TestClient) -> None:
    akte = neue_akte(client)
    grund = "Die Akte hat keine Buchungen; sie lässt sich endgültig löschen (E-45)."
    assert detail(client, akte)["irrtuemlich"] == {
        "geschlossen": False,
        "moeglich": False,
        "stornos": 0,
        "grund": grund,
    }
    antwort = schliesse(client, akte)
    assert antwort.status_code == 409
    assert antwort.json()["detail"] == grund


def test_nicht_mit_festschreibung(client: TestClient, verbindung: sessionmaker[Session]) -> None:
    akte = gebuchte_akte(client)
    with verbindung() as session:
        konto_id = session.execute(
            text("SELECT konto_id FROM akte_konto WHERE akte_id = :a LIMIT 1"), {"a": akte}
        ).scalar_one()
        roh_sperre(session, konto_id, heute().replace(month=1, day=1))
        session.commit()
    grund = "Die Akte hat eine Festschreibung; deren Buchungen werden nie storniert (E-28)."
    assert detail(client, akte)["irrtuemlich"]["grund"] == grund
    antwort = schliesse(client, akte)
    assert antwort.status_code == 409
    assert antwort.json()["detail"] == grund
    assert offene_buchungen(verbindung, akte) == 3


def test_schon_stornierte_buchungen_zaehlen_nicht(client: TestClient) -> None:
    akte = gebuchte_akte(client)
    zahlung = next(e for e in detail(client, akte)["ereignisse"] if e["typ"] == "zahlung")
    storno = client.post(f"{V}/akten/{akte}/zahlungen/{zahlung['id']}/storno")
    assert storno.status_code == 204, storno.text
    assert detail(client, akte)["irrtuemlich"]["stornos"] == 2
    assert schliesse(client, akte).status_code == 204


def test_danach_nimmt_die_akte_nichts_mehr_an(client: TestClient) -> None:
    akte = gebuchte_akte(client)
    ereignisse = detail(client, akte)["ereignisse"]
    assert schliesse(client, akte).status_code == 204
    meldung = "Die Akte ist als irrtümlich angelegt geschlossen; sie nimmt nichts mehr an."

    antworten = [
        client.post(
            f"{V}/akten/{akte}/ereignisse", json={"typ": "anerkenntnis", "datum": "2026-01-02"}
        ),
        client.post(f"{V}/akten/{akte}/zahlungen", json={"datum": "2026-01-02", "betrag": "1.00"}),
        client.post(
            f"{V}/akten/{akte}/bestandteile",
            json={"kennung": "neu", "art": "kosten_vollstreckung", "betrag": "5.00"},
        ),
    ]
    antworten += [client.delete(f"{V}/akten/{akte}/ereignisse/{e['id']}") for e in ereignisse]
    irrtum = next(e for e in detail(client, akte)["ereignisse"] if e["typ"] == "akte_irrtuemlich")
    antworten.append(client.delete(f"{V}/akten/{akte}/ereignisse/{irrtum['id']}"))
    for antwort in antworten:
        assert antwort.status_code == 409, antwort.text
        assert antwort.json()["detail"] == meldung
    assert len(detail(client, akte)["ereignisse"]) == len(ereignisse) + 1


def test_dokumente_bleiben_les_und_loeschbar(client: TestClient) -> None:
    akte = gebuchte_akte(client)
    assert schliesse(client, akte).status_code == 204
    hochgeladen = client.post(
        f"{V}/akten/{akte}/dokumente",
        params={"dateiname": "Brief.pdf"},
        content=PDF,
        headers={"Content-Type": "application/octet-stream"},
    )
    assert hochgeladen.status_code == 201, hochgeladen.text
    dokument = hochgeladen.json()["id"]
    assert client.get(f"{V}/akten/{akte}/dokumente/{dokument}/inhalt").status_code == 200
    assert client.delete(f"{V}/akten/{akte}/dokumente/{dokument}").status_code == 204


def test_akte_mit_buchungen_bleibt_unloeschbar(client: TestClient) -> None:
    akte = gebuchte_akte(client)
    assert schliesse(client, akte).status_code == 204
    assert detail(client, akte)["loeschung"]["moeglich"] is False
    assert client.delete(f"{V}/akten/{akte}").status_code == 409


def test_manuell_nicht_erfassbar(client: TestClient) -> None:
    akte = gebuchte_akte(client)
    antwort = client.post(
        f"{V}/akten/{akte}/ereignisse", json={"typ": "akte_irrtuemlich", "datum": "2026-12-08"}
    )
    assert antwort.status_code == 422, antwort.text
    assert detail(client, akte)["irrtuemlich"]["geschlossen"] is False


def test_unbekannte_akte(client: TestClient) -> None:
    assert schliesse(client, str(uuid.uuid4())).status_code == 404


def test_aktenliste_blendet_sie_aus(client: TestClient) -> None:
    irrtum = gebuchte_akte(client, "AZ-1")
    offen = gebuchte_akte(client, "AZ-2")
    geschlossen = gebuchte_akte(client, "AZ-3")
    antwort = client.post(
        f"{V}/akten/{geschlossen}/ereignisse",
        json={"typ": "akte_geschlossen", "datum": "2026-01-02"},
    )
    assert antwort.status_code == 201, antwort.text
    assert schliesse(client, irrtum).status_code == 204

    standard = client.get(f"{V}/akten").json()
    # Normal geschlossene Akten bleiben sichtbar wie bisher (Kap. 6).
    assert sorted(z["id"] for z in standard) == sorted([offen, geschlossen])
    assert all(z["irrtuemlich"] is False for z in standard)

    alle = client.get(f"{V}/akten", params={"auch_irrtuemliche": "true"}).json()
    assert sorted(z["id"] for z in alle) == sorted([irrtum, offen, geschlossen])
    zeile = next(z for z in alle if z["id"] == irrtum)
    assert zeile["irrtuemlich"] is True
    assert zeile["status"] == "geschlossen"
    assert zeile["restschuld"] is None


def test_dashboard_blendet_sie_aus(client: TestClient) -> None:
    irrtum = gebuchte_akte(client, "AZ-1")
    assert schliesse(client, irrtum).status_code == 204
    status = client.get(f"{V}/dashboard/status").json()
    assert status == {"anzahl": [], "nicht_berechnet": 0}
    assert client.get(f"{V}/dashboard/fristen").json() == []
    restschuld = client.get(f"{V}/dashboard/restschuld").json()
    assert restschuld["hauptforderung"] == "0.00"


def lauf(client: TestClient) -> dict[str, Any]:
    antwort = client.post(
        "/api/import/laeufe",
        content=auszug(eintrag()),  # Verwendungszweck „AZ 4711 Rate 2“
        headers={"content-type": "application/octet-stream"},
        params={"dateiformat": "camt053"},
    )
    assert antwort.status_code == 201, antwort.text
    return antwort.json()


def test_keine_import_zuordnung(client: TestClient) -> None:
    akte = gebuchte_akte(client)
    assert schliesse(client, akte).status_code == 204
    neu = lauf(client)
    zeile_id = neu["zeilen"][0]["id"]
    vorschlaege = client.get(f"{V}/import/laeufe/{neu['id']}/vorschlaege").json()
    assert vorschlaege == [{"zeile_id": zeile_id, "vorgeschlagene_akte_id": None, "treffer": []}]
    antwort = client.post(
        f"{V}/import/zeilen/{zeile_id}/bestaetigung",
        json={"zuordnungen": [{"akte_id": akte, "betrag": "150.00"}]},
    )
    assert antwort.status_code == 409, antwort.text
    zeile = client.get(f"/api/import/laeufe/{neu['id']}").json()["zeilen"][0]
    assert zeile["status"] != "gebucht"
