# SPDX-License-Identifier: AGPL-3.0-or-later
"""Art, Kontaktangaben und Notiz am Gläubiger über die Schnittstelle (Fachkonzept Kap. 4.5,
11.1; E-55, E-57, E-62) und der Übertrag der freien Felder aus der Zeit vor M9b.

Erfundene Personen: ``erika`` richtet den Haushalt ein und lädt ``jonas`` ein. Jeder Test läuft
in einer äußeren Transaktion, die am Ende zurückgerollt wird. Alle Angaben sind erfunden.
"""

import uuid
from collections.abc import Iterator
from dataclasses import dataclass
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import Engine, select, text, update
from sqlalchemy.orm import Session, sessionmaker

from app.api import erzeuge_app
from app.kern.audit import AuditEintrag
from app.kern.dokumente import Ablage
from app.module.verbindlichkeiten.db import Glaeubiger
from tests.anmeldung import ANMELDENAME, GUENSTIG, richte_ein
from tests.api.test_rechte_api import GAST, als, gib_frei, zu_zweit

V = "/api/verbindlichkeiten"
ANGABEN: dict[str, object] = {
    "name": "Muster Inkasso GmbH",
    "art": "inkasso",
    "anschrift": "Postfach 12 34\n12345 Beispielstadt",
    "iban": "DE02120300000000202051",
    "ansprechpartner": "Frau Beispiel",
    "telefon": "0123 4567890",
    "email": "forderungen@inkasso.example",
    "notiz": "Schreibt nur per Brief.\n\nAntwortet langsam.",
}
LEER: dict[str, object] = {
    "art": None,
    "anschrift": None,
    "iban": None,
    "ansprechpartner": None,
    "telefon": None,
    "email": None,
    "notiz": None,
    "notiz_nicht_lesbar": False,
    "bearbeiten": True,
}
VERTRETER = "Rechtsanwältin Muster, Testgasse 3"
KONTAKT = "Sachbearbeitung: Herr Beispiel, Durchwahl 17"


@dataclass
class Umgebung:
    client: TestClient
    fabrik: sessionmaker[Session]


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


def pfad(glaeubiger_id: str) -> str:
    return f"{V}/glaeubiger/{glaeubiger_id}"


def neuer_glaeubiger(client: TestClient, **angaben: object) -> str:
    antwort = client.post(f"{V}/glaeubiger", json={"name": "Muster Inkasso GmbH", **angaben})
    assert antwort.status_code == 201, antwort.text
    return antwort.json()["id"]


def neue_akte(client: TestClient, glaeubiger_id: str) -> str:
    antwort = client.post(f"{V}/akten", json={"glaeubiger_id": glaeubiger_id})
    assert antwort.status_code == 201, antwort.text
    return antwort.json()["id"]


def zeile(umgebung: Umgebung, glaeubiger_id: str) -> Glaeubiger:
    with umgebung.fabrik() as session:
        return session.get_one(Glaeubiger, uuid.UUID(glaeubiger_id))


def setze(umgebung: Umgebung, glaeubiger_id: str, **werte: object) -> None:
    """Spalten direkt setzen, etwa die freien Felder, wie sie nach dem Update dastehen."""
    with umgebung.fabrik() as session:
        session.execute(
            update(Glaeubiger).where(Glaeubiger.id == uuid.UUID(glaeubiger_id)).values(**werte)
        )
        session.commit()


def geaenderte_felder(umgebung: Umgebung, glaeubiger_id: str) -> list[list[str] | None]:
    """Felder der Änderungen am Gläubiger im Audit-Log (Trigger vorher auslösen, wie in
    ``test_aktentexte_api``)."""
    with umgebung.fabrik() as session:
        session.execute(text("SET CONSTRAINTS ALL IMMEDIATE"))
        session.execute(text("SET CONSTRAINTS ALL DEFERRED"))
        return list(
            session.scalars(
                select(AuditEintrag.felder)
                .where(
                    AuditEintrag.entitaet_typ == "glaeubiger",
                    AuditEintrag.entitaet_id == uuid.UUID(glaeubiger_id),
                    AuditEintrag.aktion == "aendern",
                )
                .order_by(AuditEintrag.id)
            )
        )


# --- Anlegen, lesen, ändern ---------------------------------------------------------------------


def test_neuer_glaeubiger_nur_mit_namen(client: TestClient) -> None:
    glaeubiger_id = neuer_glaeubiger(client)
    antwort = client.get(pfad(glaeubiger_id))
    assert antwort.status_code == 200, antwort.text
    assert antwort.json() == {"id": glaeubiger_id, "name": "Muster Inkasso GmbH", **LEER}
    assert antwort.headers["Cache-Control"] == "no-store"


def test_anlegen_mit_art_und_kontakt(client: TestClient) -> None:
    ohne_notiz = {k: v for k, v in ANGABEN.items() if k != "notiz"}
    glaeubiger_id = neuer_glaeubiger(client, **ohne_notiz)
    assert client.get(pfad(glaeubiger_id)).json() == {
        "id": glaeubiger_id,
        **LEER,
        **ohne_notiz,
    }


def test_freie_felder_nimmt_die_schnittstelle_nicht_mehr_an(client: TestClient) -> None:
    for feld in ("vertreter", "kontakt"):
        antwort = client.post(f"{V}/glaeubiger", json={"name": "X", feld: "y"})
        assert antwort.status_code == 422


def test_aendern_und_lesen(umgebung: Umgebung, client: TestClient) -> None:
    glaeubiger_id = neuer_glaeubiger(client)
    assert client.put(pfad(glaeubiger_id), json=ANGABEN).status_code == 204
    assert client.get(pfad(glaeubiger_id)).json() == {"id": glaeubiger_id, **LEER, **ANGABEN}
    assert client.get(f"{V}/glaeubiger").json() == [
        {"id": glaeubiger_id, "name": "Muster Inkasso GmbH"}
    ]


def test_notiz_in_der_datenbank_nur_verschluesselt(umgebung: Umgebung, client: TestClient) -> None:
    glaeubiger_id = neuer_glaeubiger(client)
    client.put(pfad(glaeubiger_id), json=ANGABEN)
    roh = zeile(umgebung, glaeubiger_id)
    assert roh.schluesselversion == 1
    assert isinstance(roh.notiz, bytes)
    assert b"Brief" not in roh.notiz


def test_aenderung_ersetzt_alle_angaben(umgebung: Umgebung, client: TestClient) -> None:
    """Fehlende und leere Angaben heißen „keine Angabe“, auch bei der Notiz."""
    glaeubiger_id = neuer_glaeubiger(client)
    client.put(pfad(glaeubiger_id), json=ANGABEN)
    neu = {"name": "  Muster Erwerber AG  ", "telefon": "  ", "notiz": " \n "}
    assert client.put(pfad(glaeubiger_id), json=neu).status_code == 204
    assert client.get(pfad(glaeubiger_id)).json() == {
        "id": glaeubiger_id,
        **LEER,
        "name": "Muster Erwerber AG",
    }
    roh = zeile(umgebung, glaeubiger_id)
    assert (roh.notiz, roh.schluesselversion) == (None, None)


@pytest.mark.parametrize(
    "eingabe",
    [
        {"name": ""},
        {"name": "   "},
        {"name": "X", "art": "behoerde"},
        {"name": "X", "telefon": "0123\n456"},
        {"name": "X", "ansprechpartner": "A\tB"},
        {"name": "X", "email": "e" * 301},
        {"name": "X", "notiz": "n" * 20_001},
        {"name": "X", "bemerkung": "unbekanntes Feld"},
    ],
)
def test_ungueltige_angaben(client: TestClient, eingabe: dict[str, object]) -> None:
    glaeubiger_id = neuer_glaeubiger(client)
    antwort = client.put(pfad(glaeubiger_id), json=eingabe)
    assert antwort.status_code == 422
    assert client.get(pfad(glaeubiger_id)).json()["name"] == "Muster Inkasso GmbH"


def test_laengste_angaben_passen(client: TestClient) -> None:
    """Die Grenzen zählen Zeichen; auch Zeichen mit 4 Byte in UTF-8 passen in die Spalten."""
    glaeubiger_id = neuer_glaeubiger(client)
    zeile_ = "\N{GRINNING FACE}" * 300
    lang = {
        "name": "X",
        "ansprechpartner": zeile_,
        "telefon": zeile_,
        "email": zeile_,
        "notiz": "\N{GRINNING FACE}" * 20_000,
    }
    assert client.put(pfad(glaeubiger_id), json=lang).status_code == 204
    assert client.get(pfad(glaeubiger_id)).json() == {"id": glaeubiger_id, **LEER, **lang}


def test_zu_lange_notiz_steht_nicht_in_der_meldung(client: TestClient) -> None:
    glaeubiger_id = neuer_glaeubiger(client)
    antwort = client.put(pfad(glaeubiger_id), json={"name": "X", "notiz": "Wort " * 4_001})
    assert antwort.status_code == 422
    assert "Wort" not in antwort.text


def test_unbekannter_glaeubiger(client: TestClient) -> None:
    unbekannt = str(uuid.UUID(int=7))
    assert client.get(pfad(unbekannt)).status_code == 404
    assert client.put(pfad(unbekannt), json={"name": "X"}).status_code == 404


def test_audit_log_nennt_nur_geaenderte_felder(umgebung: Umgebung, client: TestClient) -> None:
    """Eine unveränderte Notiz behält ihr Chiffrat; das Log nennt Felder, nie Werte (E-55)."""
    glaeubiger_id = neuer_glaeubiger(client)
    client.put(pfad(glaeubiger_id), json=ANGABEN)
    vorher = zeile(umgebung, glaeubiger_id).notiz
    client.put(pfad(glaeubiger_id), json={**ANGABEN, "telefon": "0123 999"})
    assert zeile(umgebung, glaeubiger_id).notiz == vorher
    felder = geaenderte_felder(umgebung, glaeubiger_id)
    assert felder[-1] == ["telefon"]
    assert "notiz" in (felder[0] or [])


def test_nicht_lesbare_notiz(umgebung: Umgebung, client: TestClient) -> None:
    """Eine beschädigte Notiz bricht nichts ab; Speichern ersetzt sie (Kap. 11.1)."""
    glaeubiger_id = neuer_glaeubiger(client)
    client.put(pfad(glaeubiger_id), json=ANGABEN)
    roh = zeile(umgebung, glaeubiger_id).notiz
    assert roh is not None
    setze(umgebung, glaeubiger_id, notiz=roh[:-1] + bytes([roh[-1] ^ 1]))
    antwort = client.get(pfad(glaeubiger_id))
    assert antwort.status_code == 200
    assert antwort.json() == {
        "id": glaeubiger_id,
        **LEER,
        **ANGABEN,
        "notiz": None,
        "notiz_nicht_lesbar": True,
    }
    assert client.put(pfad(glaeubiger_id), json={**ANGABEN, "notiz": "neu"}).status_code == 204
    assert client.get(pfad(glaeubiger_id)).json()["notiz"] == "neu"


# --- Rechte -------------------------------------------------------------------------------------


def test_gemeinsam_aendern_alle(umgebung: Umgebung) -> None:
    client = umgebung.client
    zu_zweit(client, "haushalt_gemeinsam")
    glaeubiger_id = neuer_glaeubiger(client)
    als(client, GAST)
    assert client.get(pfad(glaeubiger_id)).json()["bearbeiten"] is True
    assert client.put(pfad(glaeubiger_id), json=ANGABEN).status_code == 204
    als(client, ANMELDENAME)
    assert client.get(pfad(glaeubiger_id)).json()["notiz"] == ANGABEN["notiz"]


def test_getrennt_ueber_eine_akte_nur_lesen(umgebung: Umgebung) -> None:
    """Wer einen Gläubiger nur über eine freigegebene Akte sieht, liest ihn nur (Annahme M9b)."""
    client = umgebung.client
    zu_zweit(client, "haushalt_getrennt")
    glaeubiger_id = neuer_glaeubiger(client)
    client.put(pfad(glaeubiger_id), json=ANGABEN)
    akte_id = neue_akte(client, glaeubiger_id)
    assert gib_frei(client, akte_id, "bearbeiten").status_code == 204
    als(client, GAST)
    gelesen = client.get(pfad(glaeubiger_id)).json()
    assert gelesen == {"id": glaeubiger_id, **LEER, **ANGABEN, "bearbeiten": False}
    antwort = client.put(pfad(glaeubiger_id), json=ANGABEN)
    assert antwort.status_code == 403
    assert antwort.json()["detail"] == "Diesen Gläubiger kann nur ändern, wer ihn angelegt hat."


def test_getrennt_fremder_glaeubiger_wie_nicht_vorhanden(umgebung: Umgebung) -> None:
    client = umgebung.client
    zu_zweit(client, "haushalt_getrennt")
    glaeubiger_id = neuer_glaeubiger(client)
    als(client, GAST)
    assert client.get(pfad(glaeubiger_id)).status_code == 404
    assert client.put(pfad(glaeubiger_id), json=ANGABEN).status_code == 404


# --- Freie Felder aus der Zeit vor M9b ----------------------------------------------------------


def test_anmeldung_uebertraegt_die_freien_felder(umgebung: Umgebung, client: TestClient) -> None:
    """Ergänzung B, Test a: Nach dem Update stehen beide Felder im Klartext; die nächste
    Anmeldung schreibt sie in die Notiz und leert sie in derselben Transaktion."""
    glaeubiger_id = neuer_glaeubiger(client)
    setze(umgebung, glaeubiger_id, vertreter=VERTRETER, kontakt=KONTAKT)
    als(client, ANMELDENAME)
    roh = zeile(umgebung, glaeubiger_id)
    assert (roh.vertreter, roh.kontakt, roh.schluesselversion) == (None, None, 1)
    assert roh.notiz is not None
    assert b"Muster" not in roh.notiz
    assert client.get(pfad(glaeubiger_id)).json()["notiz"] == (
        f"Vertreter: {VERTRETER}\nKontakt: {KONTAKT}"
    )


def test_vorhandene_notiz_bleibt_oben(umgebung: Umgebung, client: TestClient) -> None:
    """Steht schon eine Notiz da, kommt der alte Text nach einer Leerzeile darunter."""
    glaeubiger_id = neuer_glaeubiger(client)
    client.put(pfad(glaeubiger_id), json={"name": "X", "notiz": "Erste Zeile"})
    setze(umgebung, glaeubiger_id, vertreter=VERTRETER)
    als(client, ANMELDENAME)
    assert client.get(pfad(glaeubiger_id)).json()["notiz"] == (
        f"Erste Zeile\n\nVertreter: {VERTRETER}"
    )


def test_sitzung_ueber_das_update_hinweg(umgebung: Umgebung, client: TestClient) -> None:
    """Ohne neue Anmeldung überträgt der nächste Zugriff auf den Gläubiger."""
    glaeubiger_id = neuer_glaeubiger(client)
    setze(umgebung, glaeubiger_id, kontakt=KONTAKT)
    assert client.get(pfad(glaeubiger_id)).json()["notiz"] == f"Kontakt: {KONTAKT}"
    assert zeile(umgebung, glaeubiger_id).kontakt is None


def test_aenderung_vor_der_anmeldung_verliert_nichts(
    umgebung: Umgebung, client: TestClient
) -> None:
    """Wer vor dem Übertrag ändert, sieht danach den übertragenen Text in der Notiz."""
    glaeubiger_id = neuer_glaeubiger(client)
    setze(umgebung, glaeubiger_id, vertreter=VERTRETER)
    client.put(pfad(glaeubiger_id), json={"name": "X", "notiz": "neu"})
    roh = zeile(umgebung, glaeubiger_id)
    assert (roh.vertreter, roh.kontakt) == (None, None)
    assert client.get(pfad(glaeubiger_id)).json()["notiz"] == "neu"


def test_nur_leerraum_wird_nur_geleert(umgebung: Umgebung, client: TestClient) -> None:
    glaeubiger_id = neuer_glaeubiger(client)
    setze(umgebung, glaeubiger_id, vertreter="  ", kontakt="\n")
    als(client, ANMELDENAME)
    roh = zeile(umgebung, glaeubiger_id)
    assert (roh.vertreter, roh.kontakt, roh.notiz, roh.schluesselversion) == (
        None,
        None,
        None,
        None,
    )


def test_unlesbare_notiz_haelt_den_uebertrag_an(umgebung: Umgebung, client: TestClient) -> None:
    """Nichts geht verloren: Die Felder bleiben im Klartext, bis die Notiz ersetzt ist."""
    glaeubiger_id = neuer_glaeubiger(client)
    client.put(pfad(glaeubiger_id), json={"name": "X", "notiz": "alt"})
    roh = zeile(umgebung, glaeubiger_id).notiz
    assert roh is not None
    kaputt = roh[:-1] + bytes([roh[-1] ^ 1])
    setze(umgebung, glaeubiger_id, notiz=kaputt, vertreter=VERTRETER)
    als(client, ANMELDENAME)
    assert zeile(umgebung, glaeubiger_id).vertreter == VERTRETER
    assert client.get(pfad(glaeubiger_id)).json()["notiz_nicht_lesbar"] is True
    assert zeile(umgebung, glaeubiger_id).notiz == kaputt


def test_zu_lange_notiz_haelt_den_uebertrag_an(umgebung: Umgebung, client: TestClient) -> None:
    glaeubiger_id = neuer_glaeubiger(client)
    client.put(pfad(glaeubiger_id), json={"name": "X", "notiz": "n" * 20_000})
    setze(umgebung, glaeubiger_id, kontakt=KONTAKT)
    als(client, ANMELDENAME)
    assert zeile(umgebung, glaeubiger_id).kontakt == KONTAKT
    assert client.get(pfad(glaeubiger_id)).json()["notiz"] == "n" * 20_000


def test_uebertrag_fuer_alle_im_haushalt(umgebung: Umgebung) -> None:
    """Der DEK gehört dem Haushalt: Die Anmeldung von Jonas überträgt auch Gläubiger, die er in
    ``haushalt_getrennt`` nicht sieht; das Audit-Log nennt ihn."""
    client = umgebung.client
    zu_zweit(client, "haushalt_getrennt")
    glaeubiger_id = neuer_glaeubiger(client)
    setze(umgebung, glaeubiger_id, vertreter=VERTRETER)
    als(client, GAST)
    assert zeile(umgebung, glaeubiger_id).vertreter is None
    assert geaenderte_felder(umgebung, glaeubiger_id)[-1] == [
        "notiz",
        "schluesselversion",
        "vertreter",
    ]
    als(client, ANMELDENAME)
    assert client.get(pfad(glaeubiger_id)).json()["notiz"] == f"Vertreter: {VERTRETER}"
