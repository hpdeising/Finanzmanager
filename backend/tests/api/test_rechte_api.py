# SPDX-License-Identifier: AGPL-3.0-or-later
"""Rechte über die Schnittstelle: Betriebsart, Eigentümer, Freigaben (Fachkonzept 11.1, E-53,
E-54).

Zwei erfundene Personen teilen einen Haushalt: ``erika`` richtet ihn ein und lädt ``jonas`` ein.
Jeder Test läuft in einer äußeren Transaktion, die am Ende zurückgerollt wird.
"""

from collections.abc import Iterator
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import Engine
from sqlalchemy.orm import sessionmaker

from app.api import erzeuge_app
from app.kern.dokumente import Ablage
from app.kern.web.abhaengigkeiten import CSRF_HEADER
from tests.anmeldung import ANMELDENAME, GUENSTIG, PASSWORT, melde_an, richte_ein
from tests.api.test_api import akte_mit_hauptforderung
from tests.api.test_schreiben_api import ABSENDER, EMPFAENGER
from tests.kern.dokumente.beispiele import PDF
from tests.kern.import_.test_camt053 import auszug, eintrag

V = "/api/verbindlichkeiten"
GAST = "jonas"
GAST_PASSWORT = "Gurkensalat-mit-Dill"


@pytest.fixture
def client(app_engine: Engine, tmp_path: Path) -> Iterator[TestClient]:
    with app_engine.connect() as verbindung:
        transaktion = verbindung.begin()
        fabrik = sessionmaker(
            bind=verbindung, join_transaction_mode="create_savepoint", expire_on_commit=False
        )
        try:
            app = erzeuge_app(fabrik, passwort_hasher=GUENSTIG, dokumente=Ablage(tmp_path))
            with TestClient(app) as testclient:
                yield testclient
        finally:
            transaktion.rollback()


def als(client: TestClient, name: str) -> TestClient:
    client.cookies.clear()
    client.headers.pop(CSRF_HEADER, None)
    passwort = PASSWORT if name == ANMELDENAME else GAST_PASSWORT
    melde_an(client, anmeldename=name, passwort=passwort)
    return client


def zu_zweit(client: TestClient, betriebsart: str) -> None:
    """Erika richtet ein und lädt Jonas ein; danach ist Erika angemeldet."""
    richte_ein(client)
    code = client.post("/api/einladungen", json={"betriebsart": betriebsart}).json()[
        "einladungscode"
    ]
    client.cookies.clear()
    angenommen = client.post(
        "/api/einladung/annahme",
        json={"einladungscode": code, "anmeldename": GAST, "passwort": GAST_PASSWORT},
    )
    assert angenommen.status_code == 201, angenommen.text
    als(client, ANMELDENAME)


def benutzer_id(client: TestClient, name: str) -> str:
    return next(b["id"] for b in client.get("/api/benutzer").json() if b["anmeldename"] == name)


def neue_akte(client: TestClient, glaeubiger: str = "Muster Inkasso") -> str:
    glaeubiger_id = client.post(f"{V}/glaeubiger", json={"name": glaeubiger}).json()["id"]
    antwort = client.post(
        f"{V}/akten", json={"glaeubiger_id": glaeubiger_id, "aktenzeichen_glaeubiger": "AZ-7"}
    )
    assert antwort.status_code == 201, antwort.text
    return antwort.json()["id"]


def ereignis(client: TestClient, akte_id: str) -> Any:
    return client.post(
        f"{V}/akten/{akte_id}/ereignisse", json={"typ": "anerkenntnis", "datum": "2025-01-02"}
    )


def gib_frei(client: TestClient, akte_id: str, stufe: str) -> Any:
    return client.put(
        f"{V}/akten/{akte_id}/freigaben/{benutzer_id(client, GAST)}", json={"stufe": stufe}
    )


def ids(client: TestClient) -> list[str]:
    return [a["id"] for a in client.get(f"{V}/akten").json()]


# --- Benutzerliste -------------------------------------------------------------------------------


def test_benutzerliste(client: TestClient) -> None:
    zu_zweit(client, "haushalt_gemeinsam")
    liste = client.get("/api/benutzer").json()
    assert [(b["anmeldename"], b["verwalter"], b["ich"]) for b in liste] == [
        (ANMELDENAME, True, True),
        (GAST, False, False),
    ]


# --- haushalt_gemeinsam --------------------------------------------------------------------------


def test_gemeinsam_bearbeiten_alle_alles(client: TestClient) -> None:
    zu_zweit(client, "haushalt_gemeinsam")
    akte_id = neue_akte(client)
    assert client.get(f"{V}/akten/{akte_id}").json()["stufe"] == "eigentuemer"
    als(client, GAST)
    assert [(a["id"], a["stufe"]) for a in client.get(f"{V}/akten").json()] == [
        (akte_id, "bearbeiten")
    ]
    assert client.get(f"{V}/akten/{akte_id}").json()["stufe"] == "bearbeiten"
    assert ereignis(client, akte_id).status_code == 201
    assert [g["name"] for g in client.get(f"{V}/glaeubiger").json()] == ["Muster Inkasso"]


@pytest.mark.parametrize(
    ("methode", "pfad"),
    [
        ("delete", ""),
        ("post", "/irrtuemlich"),
        ("get", "/freigaben"),
    ],
)
def test_nur_der_eigentuemer(client: TestClient, methode: str, pfad: str) -> None:
    zu_zweit(client, "haushalt_gemeinsam")
    akte_id = neue_akte(client)
    als(client, GAST)
    antwort = client.request(methode.upper(), f"{V}/akten/{akte_id}{pfad}")
    assert antwort.status_code == 403
    assert antwort.json() == {"detail": "Das darf nur, wem die Akte gehört."}


# --- haushalt_getrennt ---------------------------------------------------------------------------


def test_getrennt_fremde_akte_wie_nicht_vorhanden(client: TestClient) -> None:
    zu_zweit(client, "haushalt_getrennt")
    akte_id = akte_mit_hauptforderung(client)
    restschuld = f"{V}/dashboard/restschuld"
    assert client.get(restschuld, params={"stichtag": "2025-06-30"}).json()["gesamt"] != "0.00"
    als(client, GAST)
    assert ids(client) == []
    assert client.get(f"{V}/glaeubiger").json() == []
    for antwort in (
        client.get(f"{V}/akten/{akte_id}"),
        ereignis(client, akte_id),
        client.get(f"{V}/akten/{akte_id}/dokumente"),
        client.get(f"{V}/akten/{akte_id}/schreiben/V-01"),
        client.delete(f"{V}/akten/{akte_id}"),
        client.get(f"{V}/akten/{akte_id}/freigaben"),
    ):
        assert antwort.status_code == 404, antwort.text
    assert client.get(restschuld, params={"stichtag": "2025-06-30"}).json()["gesamt"] == "0.00"
    assert client.get(f"{V}/dashboard/status").json()["anzahl"] == []


def test_getrennt_fremder_glaeubiger_nicht_fuer_neue_akte(client: TestClient) -> None:
    zu_zweit(client, "haushalt_getrennt")
    glaeubiger_id = client.post(f"{V}/glaeubiger", json={"name": "Muster Inkasso"}).json()["id"]
    als(client, GAST)
    antwort = client.post(f"{V}/akten", json={"glaeubiger_id": glaeubiger_id})
    assert antwort.status_code == 404


def test_freigabe_zum_lesen(client: TestClient) -> None:
    zu_zweit(client, "haushalt_getrennt")
    akte_id = neue_akte(client)
    hochgeladen = client.post(
        f"{V}/akten/{akte_id}/dokumente",
        content=PDF,
        headers={"content-type": "application/octet-stream", "X-Dateiname": "UTF-8''Titel.pdf"},
    )
    assert hochgeladen.status_code == 201, hochgeladen.text
    dokument_id = hochgeladen.json()["id"]
    assert gib_frei(client, akte_id, "lesen").status_code == 204
    als(client, GAST)
    assert [(a["id"], a["stufe"]) for a in client.get(f"{V}/akten").json()] == [(akte_id, "lesen")]
    assert client.get(f"{V}/akten/{akte_id}").json()["stufe"] == "lesen"
    assert [g["name"] for g in client.get(f"{V}/glaeubiger").json()] == ["Muster Inkasso"]
    # Lesen: ansehen, herunterladen, Schreiben vorbelegen.
    assert [d["id"] for d in client.get(f"{V}/akten/{akte_id}/dokumente").json()] == [dokument_id]
    inhalt = client.get(f"{V}/akten/{akte_id}/dokumente/{dokument_id}/inhalt")
    assert inhalt.status_code == 200
    assert inhalt.content == PDF
    assert client.get(f"{V}/akten/{akte_id}/schreiben/V-01").status_code == 200
    # Nicht bearbeiten.
    verboten = ereignis(client, akte_id)
    assert verboten.status_code == 403
    assert verboten.json() == {"detail": "Diese Akte ist nur zum Lesen freigegeben."}
    for antwort in (
        client.post(
            f"{V}/akten/{akte_id}/dokumente",
            content=PDF,
            headers={"content-type": "application/octet-stream", "X-Dateiname": "UTF-8''a.pdf"},
        ),
        client.delete(f"{V}/akten/{akte_id}/dokumente/{dokument_id}"),
        client.post(
            f"{V}/akten/{akte_id}/zahlungen", json={"datum": "2025-03-01", "betrag": "10.00"}
        ),
        client.post(
            f"{V}/akten/{akte_id}/schreiben/V-01",
            json={"absender": ABSENDER, "empfaenger": EMPFAENGER},
            params={"format": "pdf", "ablegen": "true"},
        ),
    ):
        assert antwort.status_code == 403, antwort.text


def test_freigabe_zum_bearbeiten_und_entziehen(client: TestClient) -> None:
    zu_zweit(client, "haushalt_getrennt")
    akte_id = neue_akte(client)
    assert gib_frei(client, akte_id, "bearbeiten").status_code == 204
    freigaben = client.get(f"{V}/akten/{akte_id}/freigaben").json()
    assert [(f["anmeldename"], f["stufe"]) for f in freigaben] == [(GAST, "bearbeiten")]
    als(client, GAST)
    assert ereignis(client, akte_id).status_code == 201
    assert client.delete(f"{V}/akten/{akte_id}").status_code == 403
    als(client, ANMELDENAME)
    gast_id = benutzer_id(client, GAST)
    assert client.delete(f"{V}/akten/{akte_id}/freigaben/{gast_id}").status_code == 204
    assert client.delete(f"{V}/akten/{akte_id}/freigaben/{gast_id}").status_code == 404
    als(client, GAST)
    assert client.get(f"{V}/akten/{akte_id}").status_code == 404


def test_stufe_einer_freigabe_aendern(client: TestClient) -> None:
    zu_zweit(client, "haushalt_getrennt")
    akte_id = neue_akte(client)
    gib_frei(client, akte_id, "bearbeiten")
    assert gib_frei(client, akte_id, "lesen").status_code == 204
    freigaben = client.get(f"{V}/akten/{akte_id}/freigaben").json()
    assert [f["stufe"] for f in freigaben] == ["lesen"]


@pytest.mark.parametrize("ziel", ["selbst", "unbekannt"])
def test_freigabe_nur_an_andere_im_haushalt(client: TestClient, ziel: str) -> None:
    zu_zweit(client, "haushalt_getrennt")
    akte_id = neue_akte(client)
    benutzer = (
        benutzer_id(client, ANMELDENAME)
        if ziel == "selbst"
        else "00000000-0000-4000-8000-000000000000"
    )
    antwort = client.put(f"{V}/akten/{akte_id}/freigaben/{benutzer}", json={"stufe": "lesen"})
    assert antwort.status_code == 422


# --- Übertragen ----------------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("eigene_stufe", "danach"),
    [("keine", None), ("lesen", "lesen"), ("bearbeiten", "bearbeiten")],
)
def test_uebertragen(client: TestClient, eigene_stufe: str, danach: str | None) -> None:
    zu_zweit(client, "haushalt_getrennt")
    akte_id = neue_akte(client)
    gib_frei(client, akte_id, "lesen")
    antwort = client.post(
        f"{V}/akten/{akte_id}/uebertragung",
        json={"an": benutzer_id(client, GAST), "eigene_stufe": eigene_stufe},
    )
    assert antwort.status_code == 204, antwort.text
    if danach is None:
        assert client.get(f"{V}/akten/{akte_id}").status_code == 404
    else:
        assert client.get(f"{V}/akten/{akte_id}").json()["stufe"] == danach
    als(client, GAST)
    assert client.get(f"{V}/akten/{akte_id}").json()["stufe"] == "eigentuemer"
    freigaben = client.get(f"{V}/akten/{akte_id}/freigaben").json()
    assert [(f["anmeldename"], f["stufe"]) for f in freigaben] == (
        [] if danach is None else [(ANMELDENAME, danach)]
    )


def test_uebertragen_nur_durch_den_eigentuemer(client: TestClient) -> None:
    zu_zweit(client, "haushalt_gemeinsam")
    akte_id = neue_akte(client)
    erika = benutzer_id(client, ANMELDENAME)
    als(client, GAST)
    antwort = client.post(
        f"{V}/akten/{akte_id}/uebertragung", json={"an": erika, "eigene_stufe": "keine"}
    )
    assert antwort.status_code == 403


# --- Import --------------------------------------------------------------------------------------


def test_getrennt_fremder_importlauf_wie_nicht_vorhanden(client: TestClient) -> None:
    zu_zweit(client, "haushalt_getrennt")
    lauf = client.post(
        "/api/import/laeufe",
        content=auszug(eintrag()),
        headers={"content-type": "application/octet-stream"},
        params={"dateiformat": "camt053"},
    )
    assert lauf.status_code == 201, lauf.text
    lauf_id = lauf.json()["id"]
    zeile_id = lauf.json()["zeilen"][0]["id"]
    als(client, GAST)
    assert client.get("/api/import/laeufe").json() == []
    assert client.get(f"/api/import/laeufe/{lauf_id}").status_code == 404
    assert client.post(f"/api/import/laeufe/{lauf_id}/abschluss").status_code == 404
    assert client.get(f"{V}/import/laeufe/{lauf_id}/vorschlaege").status_code == 404
    akte_id = neue_akte(client)
    bestaetigung = client.post(
        f"{V}/import/zeilen/{zeile_id}/bestaetigung",
        json={"zuordnungen": [{"akte_id": akte_id, "betrag": "150.00"}]},
    )
    assert bestaetigung.status_code == 404


def test_gemeinsam_sehen_alle_importe(client: TestClient) -> None:
    zu_zweit(client, "haushalt_gemeinsam")
    lauf = client.post(
        "/api/import/laeufe",
        content=auszug(eintrag()),
        headers={"content-type": "application/octet-stream"},
        params={"dateiformat": "camt053"},
    )
    als(client, GAST)
    assert [k["id"] for k in client.get("/api/import/laeufe").json()] == [lauf.json()["id"]]


def test_zuordnung_nur_an_akten_zum_bearbeiten(client: TestClient) -> None:
    zu_zweit(client, "haushalt_getrennt")
    akte_id = neue_akte(client)
    gib_frei(client, akte_id, "lesen")
    als(client, GAST)
    lauf = client.post(
        "/api/import/laeufe",
        content=auszug(eintrag()),
        headers={"content-type": "application/octet-stream"},
        params={"dateiformat": "camt053"},
    ).json()
    vorschlaege = client.get(f"{V}/import/laeufe/{lauf['id']}/vorschlaege").json()
    assert all(v["treffer"] == [] for v in vorschlaege)
    antwort = client.post(
        f"{V}/import/zeilen/{lauf['zeilen'][0]['id']}/bestaetigung",
        json={"zuordnungen": [{"akte_id": akte_id, "betrag": "150.00"}]},
    )
    assert antwort.status_code == 403


def test_vergleichsrate_nur_an_sichtbaren_akten(client: TestClient) -> None:
    """Entscheidung vom 17.12.2026: Auch über die Rate eines vereinbarten Vergleichs trifft nur
    eine Akte, die die importierende Person sieht."""
    zu_zweit(client, "haushalt_getrennt")
    glaeubiger_id = client.post(
        f"{V}/glaeubiger", json={"name": "Muster Inkasso", "iban": "DE02120300000000202051"}
    ).json()["id"]
    akte_id = client.post(f"{V}/akten", json={"glaeubiger_id": glaeubiger_id}).json()["id"]
    vereinbart = client.post(
        f"{V}/akten/{akte_id}/ereignisse",
        json={
            "typ": "vergleich_vereinbart",
            "datum": "2025-01-10",
            "betrag": "900.00",
            "zahlbar_bis": "2025-12-31",
            "rate": "150.00",
        },
    )
    assert vereinbart.status_code == 201, vereinbart.text
    zweck = (
        "<TxDtls><RltdPties><Cdtr><Nm>Muster Inkasso GmbH</Nm></Cdtr><CdtrAcct><Id>"
        "<IBAN>DE02120300000000202051</IBAN></Id></CdtrAcct></RltdPties>"
        "<RmtInf><Ustrd>Rate Februar</Ustrd></RmtInf></TxDtls>"
    )

    def vorschlaege(buchung: str) -> list[Any]:
        lauf = client.post(
            "/api/import/laeufe",
            content=auszug(eintrag(buchung=buchung, details=zweck)),
            headers={"content-type": "application/octet-stream"},
            params={"dateiformat": "camt053"},
        )
        assert lauf.status_code == 201, lauf.text
        antwort = client.get(f"{V}/import/laeufe/{lauf.json()['id']}/vorschlaege")
        assert antwort.status_code == 200, antwort.text
        return antwort.json()

    (eigener,) = vorschlaege("2025-02-03")
    assert eigener["vorgeschlagene_akte_id"] == akte_id
    assert eigener["treffer"] == [{"akte_id": akte_id, "gruende": ["gegen_iban", "rate"]}]
    als(client, GAST)
    (fremder,) = vorschlaege("2025-03-03")
    assert fremder["vorgeschlagene_akte_id"] is None
    assert fremder["treffer"] == []
