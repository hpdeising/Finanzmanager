# SPDX-License-Identifier: AGPL-3.0-or-later
"""Einträge und Dokumente am Gläubiger über die Schnittstelle (Fachkonzept Kap. 4.5, 11.1;
E-54, E-55, E-57, E-62).

Erfundene Personen: ``erika`` richtet den Haushalt ein und lädt ``jonas`` ein. Jeder Test läuft
in einer äußeren Transaktion, die am Ende zurückgerollt wird. Alle Namen, Texte und Dateien
sind erfunden.
"""

import uuid
from collections.abc import Iterator
from pathlib import Path
from typing import Any
from urllib.parse import quote

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import Engine, select, text, update
from sqlalchemy.orm import sessionmaker

from app.api import erzeuge_app
from app.kern.audit import AuditEintrag
from app.kern.dokumente import Ablage
from app.kern.sicherheit import Benutzer
from app.module.verbindlichkeiten.db import EreignisZeile
from app.module.verbindlichkeiten.db.texte import EREIGNIS
from tests.anmeldung import ANMELDENAME, GUENSTIG, richte_ein
from tests.api.test_rechte_api import GAST, als, benutzer_id, gib_frei, neue_akte, zu_zweit
from tests.api.test_schriftverkehr_api import BRIEF, Umgebung
from tests.kern.dokumente.beispiele import PDF, PNG

V = "/api/verbindlichkeiten"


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


def glaeubiger(client: TestClient, name: str = "Beispiel Inkasso") -> str:
    antwort = client.post(f"{V}/glaeubiger", json={"name": name})
    assert antwort.status_code == 201, antwort.text
    return antwort.json()["id"]


def glaeubiger_der_akte(client: TestClient, akte_id: str) -> str:
    return client.get(f"{V}/akten/{akte_id}").json()["glaeubiger_id"]


def erfasse(client: TestClient, glaeubiger_id: str, **angaben: object) -> str:
    antwort = client.post(
        f"{V}/glaeubiger/{glaeubiger_id}/schriftverkehr", json={**BRIEF, **angaben}
    )
    assert antwort.status_code == 201, antwort.text
    return antwort.json()["id"]


def chronik(client: TestClient, glaeubiger_id: str, **abfrage: object) -> Any:
    antwort = client.post(f"{V}/glaeubiger/{glaeubiger_id}/chronik", json=abfrage)
    assert antwort.status_code == 200, antwort.text
    return antwort.json()


def ids(client: TestClient, glaeubiger_id: str, **abfrage: object) -> list[str]:
    return [e["id"] for e in chronik(client, glaeubiger_id, **abfrage)]


def hochladen(client: TestClient, glaeubiger_id: str, daten: bytes = PDF, **parameter: str) -> Any:
    return client.post(
        f"{V}/glaeubiger/{glaeubiger_id}/dokumente",
        content=daten,
        params=parameter,
        headers={
            "Content-Type": "application/octet-stream",
            "X-Dateiname": "UTF-8''" + quote("Brief Seite 1.pdf", safe=""),
        },
    )


def dokumente(client: TestClient, glaeubiger_id: str) -> Any:
    antwort = client.get(f"{V}/glaeubiger/{glaeubiger_id}/dokumente")
    assert antwort.status_code == 200, antwort.text
    return antwort.json()


# --- Schriftverkehr am Gläubiger ----------------------------------------------------------------


def test_erfassen_und_lesen(umgebung: Umgebung, client: TestClient) -> None:
    glaeubiger_id = glaeubiger(client)
    ereignis_id = erfasse(client, glaeubiger_id)
    antwort = client.post(f"{V}/glaeubiger/{glaeubiger_id}/chronik", json={})
    assert antwort.headers["Cache-Control"] == "no-store"
    assert antwort.json() == [
        {
            "id": ereignis_id,
            "typ": "schriftverkehr",
            "datum": "2024-03-05",
            "uhrzeit": "09:30",
            "richtung": "eingehend",
            "art": "Brief vom Inkassobüro",
            "text": BRIEF["text"],
            "nicht_lesbar": False,
            "betrag": None,
            "storniert": False,
        }
    ]
    with umgebung.fabrik() as session:
        zeile = session.get_one(EreignisZeile, uuid.UUID(ereignis_id))
        assert (zeile.akte_id, str(zeile.glaeubiger_id)) == (None, glaeubiger_id)
        assert str(zeile.eigentuemer_id) == benutzer_id(client, ANMELDENAME)
        assert zeile.text is not None
        assert b"Restforderung" not in zeile.text


def test_getrennt_von_den_akten_des_glaeubigers(client: TestClient) -> None:
    """Ein Eintrag am Gläubiger hängt an keiner Akte, auch nicht an „irgendeiner“ (E-57)."""
    akte_id = neue_akte(client)
    glaeubiger_id = glaeubiger_der_akte(client, akte_id)
    am_glaeubiger = erfasse(client, glaeubiger_id, text="am Gläubiger")
    an_der_akte = client.post(
        f"{V}/akten/{akte_id}/schriftverkehr", json={**BRIEF, "text": "an der Akte"}
    ).json()["id"]
    assert ids(client, glaeubiger_id) == [am_glaeubiger]
    akte = client.post(f"{V}/akten/{akte_id}/chronik", json={}).json()
    assert [e["id"] for e in akte] == [an_der_akte]
    assert all(
        e["id"] != am_glaeubiger for e in client.get(f"{V}/akten/{akte_id}").json()["ereignisse"]
    )


def test_aendern_und_loeschen_mit_audit_log(umgebung: Umgebung, client: TestClient) -> None:
    glaeubiger_id = glaeubiger(client)
    ereignis_id = erfasse(client, glaeubiger_id)
    pfad = f"{V}/glaeubiger/{glaeubiger_id}/schriftverkehr/{ereignis_id}"
    neu = {**BRIEF, "richtung": "ausgehend", "uhrzeit": None, "text": "Antwort geschrieben."}
    assert client.put(pfad, json=neu).status_code == 204
    eintrag = chronik(client, glaeubiger_id)[0]
    assert (eintrag["richtung"], eintrag["uhrzeit"], eintrag["text"]) == (
        "ausgehend",
        None,
        "Antwort geschrieben.",
    )
    assert client.delete(pfad).status_code == 204
    assert chronik(client, glaeubiger_id) == []
    assert client.delete(pfad).status_code == 404
    with umgebung.fabrik() as session:
        session.execute(text("SET CONSTRAINTS ALL IMMEDIATE"))
        session.execute(text("SET CONSTRAINTS ALL DEFERRED"))
        eintraege = session.execute(
            select(AuditEintrag.aktion, AuditEintrag.felder)
            .where(AuditEintrag.entitaet_id == uuid.UUID(ereignis_id))
            .order_by(AuditEintrag.id)
        ).all()
    assert [aktion for aktion, _ in eintraege] == ["anlegen", "aendern", "loeschen"]
    assert eintraege[1][1] is not None
    assert "Antwort" not in str(eintraege)


@pytest.mark.parametrize(
    "angaben",
    [{"richtung": "seitwaerts"}, {"text": ""}, {"uhrzeit": "25:00"}, {"text": "x" * 10_001}],
)
def test_ungueltige_angaben(client: TestClient, angaben: dict[str, object]) -> None:
    glaeubiger_id = glaeubiger(client)
    antwort = client.post(
        f"{V}/glaeubiger/{glaeubiger_id}/schriftverkehr", json={**BRIEF, **angaben}
    )
    assert antwort.status_code == 422


def test_unbekannt(client: TestClient) -> None:
    glaeubiger_id = glaeubiger(client)
    anderer = glaeubiger(client, "Zweite Bank")
    ereignis_id = erfasse(client, glaeubiger_id)
    unbekannt = str(uuid.uuid4())
    assert client.post(f"{V}/glaeubiger/{unbekannt}/schriftverkehr", json=BRIEF).status_code == 404
    assert client.post(f"{V}/glaeubiger/{unbekannt}/chronik", json={}).status_code == 404
    # Der Eintrag gehört zu einem anderen Gläubiger: wie nicht vorhanden.
    falsch = f"{V}/glaeubiger/{anderer}/schriftverkehr/{ereignis_id}"
    assert client.put(falsch, json=BRIEF).status_code == 404
    assert client.delete(falsch).status_code == 404
    # Über den Weg der Akte ist ein Eintrag am Gläubiger nicht zu erreichen.
    akte_id = neue_akte(client)
    assert client.delete(f"{V}/akten/{akte_id}/ereignisse/{ereignis_id}").status_code == 404


def test_reihenfolge_filter_und_suche(client: TestClient) -> None:
    glaeubiger_id = glaeubiger(client)
    spaet = erfasse(client, glaeubiger_id, datum="2024-03-06", uhrzeit=None, text="Ratenangebot")
    frueh = erfasse(
        client, glaeubiger_id, uhrzeit="08:00", richtung="ausgehend", text="Bitte um Aufstellung"
    )
    mittag = erfasse(client, glaeubiger_id, uhrzeit="12:00", richtung="intern", art="Telefonat")
    assert ids(client, glaeubiger_id) == [frueh, mittag, spaet]
    assert ids(client, glaeubiger_id, richtungen=["ausgehend", "intern"]) == [frueh, mittag]
    assert ids(client, glaeubiger_id, suche="ratenANGEBOT") == [spaet]
    assert ids(client, glaeubiger_id, suche="telefonat") == [mittag]
    assert ids(client, glaeubiger_id, suche="Bitte Aufstellung", richtungen=["intern"]) == []


def test_text_beim_schluesselwechsel_im_haushalt(umgebung: Umgebung, client: TestClient) -> None:
    """Der Schlüsselwechsel findet den Text über den Gläubiger, ohne Akte (E-52, E-62)."""
    ereignis_id = uuid.UUID(erfasse(client, glaeubiger(client)))
    with umgebung.fabrik() as session:
        haushalt_id = session.scalars(
            select(Benutzer.haushalt_id).where(Benutzer.anmeldename == ANMELDENAME)
        ).one()
        gefunden = session.scalars(
            select(EreignisZeile.id).where(EREIGNIS.haushalt(haushalt_id))
        ).all()
        assert gefunden == [ereignis_id]
        assert (
            session.scalars(select(EreignisZeile.id).where(EREIGNIS.haushalt(uuid.uuid4()))).all()
            == []
        )


# --- Rechte (Kap. 11.1, E-54, E-57) -------------------------------------------------------------


def test_getrennt_sieht_nur_der_eigentuemer_den_eintrag(umgebung: Umgebung) -> None:
    client = umgebung.client
    zu_zweit(client, "haushalt_getrennt")
    akte_id = neue_akte(client)
    glaeubiger_id = glaeubiger_der_akte(client, akte_id)
    von_erika = erfasse(client, glaeubiger_id, text="Erikas Notiz")
    nur_erika = glaeubiger(client, "Nur Erika")
    assert gib_frei(client, akte_id, "lesen").status_code == 204

    als(client, GAST)
    # Den Gläubiger sieht Jonas über die freigegebene Akte, Erikas Eintrag nicht.
    assert chronik(client, glaeubiger_id) == []
    pfad = f"{V}/glaeubiger/{glaeubiger_id}/schriftverkehr/{von_erika}"
    assert client.put(pfad, json=BRIEF).status_code == 404
    assert client.delete(pfad).status_code == 404
    assert client.post(f"{V}/glaeubiger/{nur_erika}/chronik", json={}).status_code == 404
    assert client.post(f"{V}/glaeubiger/{nur_erika}/schriftverkehr", json=BRIEF).status_code == 404
    # Einen eigenen Eintrag legt er an, auch an einem Gläubiger, den er nur über die Akte sieht.
    von_jonas = erfasse(client, glaeubiger_id, text="Jonas' Notiz")
    assert ids(client, glaeubiger_id) == [von_jonas]

    als(client, ANMELDENAME)
    assert ids(client, glaeubiger_id) == [von_erika]


def test_gemeinsam_sehen_alle_solange_der_eigentuemer_aktiv_ist(umgebung: Umgebung) -> None:
    client = umgebung.client
    zu_zweit(client, "haushalt_gemeinsam")
    glaeubiger_id = glaeubiger(client)
    als(client, GAST)
    von_jonas = erfasse(client, glaeubiger_id)

    als(client, ANMELDENAME)
    assert ids(client, glaeubiger_id) == [von_jonas]
    pfad = f"{V}/glaeubiger/{glaeubiger_id}/schriftverkehr/{von_jonas}"
    assert client.put(pfad, json={**BRIEF, "text": "ergänzt"}).status_code == 204
    with umgebung.fabrik() as session:
        session.execute(
            update(Benutzer)
            .where(Benutzer.anmeldename == GAST)
            .values(deaktiviert_am=text("now()"))
        )
        session.commit()
    # Einträge einer entfernten Person werden behandelt wie ihre Akten (E-54).
    assert chronik(client, glaeubiger_id) == []
    assert client.put(pfad, json=BRIEF).status_code == 404


# --- Dokumente am Gläubiger (E-57, ergänzt E-43) -----------------------------------------------


def test_beleg_hochladen_lesen_und_loesen(client: TestClient) -> None:
    glaeubiger_id = glaeubiger(client)
    ereignis_id = erfasse(client, glaeubiger_id)
    antwort = hochladen(client, glaeubiger_id, ereignis_id=ereignis_id)
    assert antwort.status_code == 201, antwort.text
    dokument_id = antwort.json()["id"]
    assert antwort.json()["belegt"] == [ereignis_id]
    zweites = hochladen(client, glaeubiger_id, PNG).json()["id"]
    # Beide entstehen in derselben Transaktion zur selben Zeit; ihre Reihenfolge ist offen.
    assert {d["id"]: d["belegt"] for d in dokumente(client, glaeubiger_id)} == {
        zweites: [],
        dokument_id: [ereignis_id],
    }
    inhalt = client.get(f"{V}/glaeubiger/{glaeubiger_id}/dokumente/{dokument_id}/inhalt")
    assert (inhalt.status_code, inhalt.content) == (200, PDF)
    assert inhalt.headers["Cache-Control"] == "no-store"

    belege = f"{V}/glaeubiger/{glaeubiger_id}/schriftverkehr/{ereignis_id}/belege"
    assert client.post(belege, json={"dokument_id": zweites}).status_code == 204
    assert client.post(belege, json={"dokument_id": zweites}).status_code == 204
    assert client.delete(f"{belege}/{dokument_id}").status_code == 204
    assert {d["id"]: d["belegt"] for d in dokumente(client, glaeubiger_id)} == {
        zweites: [ereignis_id],
        dokument_id: [],
    }
    # Mit dem Eintrag lösen sich seine Belege; das Dokument bleibt am Gläubiger.
    assert (
        client.delete(f"{V}/glaeubiger/{glaeubiger_id}/schriftverkehr/{ereignis_id}").status_code
        == 204
    )
    assert [d["belegt"] for d in dokumente(client, glaeubiger_id)] == [[], []]
    assert client.delete(f"{V}/glaeubiger/{glaeubiger_id}/dokumente/{zweites}").status_code == 204
    assert [d["id"] for d in dokumente(client, glaeubiger_id)] == [dokument_id]


def test_dokumente_von_akte_und_glaeubiger_bleiben_getrennt(client: TestClient) -> None:
    akte_id = neue_akte(client)
    glaeubiger_id = glaeubiger_der_akte(client, akte_id)
    eintrag = erfasse(client, glaeubiger_id)
    am_glaeubiger = hochladen(client, glaeubiger_id).json()["id"]
    an_der_akte = client.post(
        f"{V}/akten/{akte_id}/dokumente",
        content=PDF,
        headers={"Content-Type": "application/octet-stream", "X-Dateiname": "UTF-8''Akte.pdf"},
    ).json()["id"]
    assert [d["id"] for d in client.get(f"{V}/akten/{akte_id}/dokumente").json()] == [an_der_akte]
    assert [d["id"] for d in dokumente(client, glaeubiger_id)] == [am_glaeubiger]
    belege = f"{V}/glaeubiger/{glaeubiger_id}/schriftverkehr/{eintrag}/belege"
    assert client.post(belege, json={"dokument_id": an_der_akte}).status_code == 404
    pfad = f"{V}/glaeubiger/{glaeubiger_id}/dokumente/{an_der_akte}"
    assert client.get(f"{pfad}/inhalt").status_code == 404
    assert client.delete(pfad).status_code == 404
    assert client.get(f"{V}/akten/{akte_id}/dokumente/{am_glaeubiger}/inhalt").status_code == 404


def test_beleg_nur_zu_einem_sichtbaren_eintrag(client: TestClient) -> None:
    glaeubiger_id = glaeubiger(client)
    anderer = glaeubiger(client, "Zweite Bank")
    eintrag = erfasse(client, anderer)
    assert hochladen(client, glaeubiger_id, ereignis_id=eintrag).status_code == 404
    assert dokumente(client, glaeubiger_id) == []
    assert hochladen(client, glaeubiger_id, b"kein Dokument").status_code == 422


def test_getrennt_sieht_nur_der_eigentuemer_die_dokumente(umgebung: Umgebung) -> None:
    client = umgebung.client
    zu_zweit(client, "haushalt_getrennt")
    akte_id = neue_akte(client)
    glaeubiger_id = glaeubiger_der_akte(client, akte_id)
    eintrag = erfasse(client, glaeubiger_id)
    dokument_id = hochladen(client, glaeubiger_id, ereignis_id=eintrag).json()["id"]
    assert gib_frei(client, akte_id, "bearbeiten").status_code == 204

    als(client, GAST)
    assert dokumente(client, glaeubiger_id) == []
    pfad = f"{V}/glaeubiger/{glaeubiger_id}/dokumente/{dokument_id}"
    assert client.get(f"{pfad}/inhalt").status_code == 404
    assert client.delete(pfad).status_code == 404
    eigener = erfasse(client, glaeubiger_id)
    belege = f"{V}/glaeubiger/{glaeubiger_id}/schriftverkehr/{eigener}/belege"
    assert client.post(belege, json={"dokument_id": dokument_id}).status_code == 404


# --- Akte löschen (E-45, E-57) -----------------------------------------------------------------


@pytest.mark.parametrize("was", ["eintrag", "dokument"])
def test_glaeubiger_mit_eintraegen_bleibt_beim_loeschen_der_akte(
    client: TestClient, was: str
) -> None:
    akte_id = neue_akte(client)
    glaeubiger_id = glaeubiger_der_akte(client, akte_id)
    if was == "eintrag":
        erfasse(client, glaeubiger_id)
    else:
        assert hochladen(client, glaeubiger_id).status_code == 201
    assert client.get(f"{V}/akten/{akte_id}").json()["loeschung"]["glaeubiger"] is False
    assert client.delete(f"{V}/akten/{akte_id}").status_code == 204
    assert [g["id"] for g in client.get(f"{V}/glaeubiger").json()] == [glaeubiger_id]


def test_eintraege_einer_anderen_person_halten_den_glaeubiger(umgebung: Umgebung) -> None:
    """Auch Einträge, die die löschende Person nicht sieht, halten den Gläubiger."""
    client = umgebung.client
    zu_zweit(client, "haushalt_getrennt")
    akte_id = neue_akte(client)
    glaeubiger_id = glaeubiger_der_akte(client, akte_id)
    assert gib_frei(client, akte_id, "lesen").status_code == 204
    als(client, GAST)
    erfasse(client, glaeubiger_id)
    als(client, ANMELDENAME)
    assert chronik(client, glaeubiger_id) == []
    assert client.delete(f"{V}/akten/{akte_id}").status_code == 204
    assert [g["id"] for g in client.get(f"{V}/glaeubiger").json()] == [glaeubiger_id]
