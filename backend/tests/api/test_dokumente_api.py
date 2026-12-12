# SPDX-License-Identifier: AGPL-3.0-or-later
"""Dokumente einer Akte und Belege von Ereignissen über die Schnittstelle.

Fachkonzept 4.5 und 11.1, Entscheidung vom 08.12.2026. Jeder Test läuft in einer äußeren
Transaktion, die am Ende zurückgerollt wird. Alle Namen und Dateien sind erfunden.
"""

import uuid
from collections.abc import Iterator
from pathlib import Path
from typing import Any
from urllib.parse import quote

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import Engine
from sqlalchemy.orm import sessionmaker

from app.api import erzeuge_app
from app.kern.dokumente import HOECHSTGROESSE, Ablage
from app.kern.web.abhaengigkeiten import CSRF_HEADER
from tests.anmeldung import GUENSTIG, melde_an, richte_ein
from tests.kern.dokumente.beispiele import JPEG, PDF, PNG

V = "/api/verbindlichkeiten"


@pytest.fixture
def ablage(tmp_path: Path) -> Ablage:
    return Ablage(tmp_path)


def _client(app_engine: Engine, ablage: Ablage | None) -> Iterator[TestClient]:
    with app_engine.connect() as verbindung:
        transaktion = verbindung.begin()
        fabrik = sessionmaker(
            bind=verbindung, join_transaction_mode="create_savepoint", expire_on_commit=False
        )
        try:
            app = erzeuge_app(fabrik, passwort_hasher=GUENSTIG, dokumente=ablage)
            with TestClient(app) as testclient:
                richte_ein(testclient)
                yield testclient
        finally:
            transaktion.rollback()


@pytest.fixture
def client(app_engine: Engine, ablage: Ablage) -> Iterator[TestClient]:
    yield from _client(app_engine, ablage)


@pytest.fixture
def akte(client: TestClient) -> str:
    glaeubiger = client.post(f"{V}/glaeubiger", json={"name": "Muster Inkasso"}).json()["id"]
    antwort = client.post(f"{V}/akten", json={"glaeubiger_id": glaeubiger})
    assert antwort.status_code == 201, antwort.text
    return antwort.json()["id"]


def ereignis(client: TestClient, akte: str) -> str:
    antwort = client.post(
        f"{V}/akten/{akte}/ereignisse", json={"typ": "titel_erhalten", "datum": "2026-12-01"}
    )
    assert antwort.status_code == 201, antwort.text
    return antwort.json()["id"]


def zahlung(client: TestClient, akte: str) -> str:
    antwort = client.post(
        f"{V}/akten/{akte}/zahlungen", json={"datum": "2026-12-01", "betrag": "50.00"}
    )
    assert antwort.status_code == 201, antwort.text
    return antwort.json()["id"]


def kopf(dateiname: str) -> dict[str, str]:
    """Der Dateiname im Header nach RFC 8187, nie in der URL."""
    return {"X-Dateiname": "UTF-8''" + quote(dateiname, safe="")}


def hochladen(
    client: TestClient,
    akte: str,
    daten: bytes = PDF,
    dateiname: str = "Titel.pdf",
    **parameter: str,
) -> Any:
    return client.post(
        f"{V}/akten/{akte}/dokumente",
        params=parameter,
        content=daten,
        headers={"Content-Type": "application/octet-stream", **kopf(dateiname)},
    )


def liste(client: TestClient, akte: str) -> list[dict[str, Any]]:
    antwort = client.get(f"{V}/akten/{akte}/dokumente")
    assert antwort.status_code == 200, antwort.text
    return antwort.json()


def test_hochladen_auflisten_herunterladen(client: TestClient, akte: str, ablage: Ablage) -> None:
    antwort = hochladen(client, akte, PNG, "C:\\Scans\\Überweisung März.png")
    assert antwort.status_code == 201, antwort.text
    neu = antwort.json()
    assert (neu["art"], neu["dateiname"], neu["groesse"], neu["belegt"], neu["entwurf"]) == (
        "png",
        "Überweisung März.png",
        len(PNG),
        [],
        False,
    )
    assert liste(client, akte) == [neu]
    gespeichert = ablage.lies(uuid.UUID(neu["id"]))
    assert gespeichert is not None
    assert PNG not in gespeichert
    datei = client.get(f"{V}/akten/{akte}/dokumente/{neu['id']}/inhalt")
    assert datei.status_code == 200
    assert datei.content == PNG
    assert datei.headers["content-type"] == "image/png"
    assert datei.headers["content-disposition"] == (
        'attachment; filename="_berweisung M_rz.png";'
        " filename*=UTF-8''%C3%9Cberweisung%20M%C3%A4rz.png"
    )
    assert datei.headers["cache-control"] == "no-store"
    assert datei.headers["x-content-type-options"] == "nosniff"


@pytest.mark.parametrize(
    ("daten", "status", "meldung"),
    [
        (b"GIF89a", 422, "Erlaubt sind nur PDF, JPEG und PNG."),
        (b"<html><script>alert(1)</script>", 422, "Erlaubt sind nur PDF, JPEG und PNG."),
        (b"", 422, None),  # ohne Inhalt lehnt schon FastAPI ab (Körper fehlt)
        (PDF + bytes(HOECHSTGROESSE), 413, "Die Datei ist größer als 20 MiB."),
    ],
)
def test_abgelehnt(
    client: TestClient, akte: str, ablage: Ablage, daten: bytes, status: int, meldung: str | None
) -> None:
    antwort = hochladen(client, akte, daten)
    assert antwort.status_code == status
    if meldung is not None:
        assert antwort.json()["detail"] == meldung
    assert liste(client, akte) == []
    assert list(ablage.verzeichnis.iterdir()) == []


def test_dateiname_nicht_in_der_url(client: TestClient, akte: str, ablage: Ablage) -> None:
    """Ein Dateiname in der Query zählt nicht; ohne Header lehnt die Schnittstelle ab."""
    antwort = client.post(
        f"{V}/akten/{akte}/dokumente",
        params={"dateiname": "Mahnung_Mustermann_Az_123.pdf"},
        content=PDF,
        headers={"Content-Type": "application/octet-stream"},
    )
    assert antwort.status_code == 422
    assert liste(client, akte) == []
    assert list(ablage.verzeichnis.iterdir()) == []


@pytest.mark.parametrize("wert", ["Titel.pdf", "UTF-8''Titel 1.pdf", "UTF-8''%FF.pdf"])
def test_dateiname_falsch_kodiert(client: TestClient, akte: str, ablage: Ablage, wert: str) -> None:
    antwort = client.post(
        f"{V}/akten/{akte}/dokumente",
        content=PDF,
        headers={"Content-Type": "application/octet-stream", "X-Dateiname": wert},
    )
    assert antwort.status_code == 422
    assert antwort.json()["detail"] == "Der Dateiname ist nicht nach RFC 8187 kodiert."
    assert liste(client, akte) == []
    assert list(ablage.verzeichnis.iterdir()) == []


def test_art_kommt_aus_dem_inhalt(client: TestClient, akte: str) -> None:
    """Ein JPEG mit der Endung .pdf bleibt ein JPEG; der Name bleibt, wie er war."""
    neu = hochladen(client, akte, JPEG, "Scan.pdf").json()
    assert (neu["art"], neu["dateiname"]) == ("jpeg", "Scan.pdf")
    datei = client.get(f"{V}/akten/{akte}/dokumente/{neu['id']}/inhalt")
    assert datei.headers["content-type"] == "image/jpeg"


def belege(client: TestClient, akte: str) -> dict[str, list[str]]:
    return {d["id"]: sorted(d["belegt"]) for d in liste(client, akte)}


def test_beleg_beim_hochladen_und_nachtraeglich(client: TestClient, akte: str) -> None:
    titel = ereignis(client, akte)
    eingang = zahlung(client, akte)
    erstes = hochladen(client, akte, ereignis_id=titel).json()
    assert erstes["belegt"] == [titel]
    zweites = hochladen(client, akte, PNG, "Kontoauszug.png").json()
    # Auch eine Zahlung, deren Ereignis unveränderlich ist, bekommt Belege.
    pfad = f"{V}/akten/{akte}/ereignisse/{eingang}/belege"
    assert client.post(pfad, json={"dokument_id": zweites["id"]}).status_code == 204
    assert belege(client, akte) == {erstes["id"]: [titel], zweites["id"]: [eingang]}
    # Ein weiterer Beleg kommt dazu und ersetzt keinen (E-43).
    assert client.post(pfad, json={"dokument_id": erstes["id"]}).status_code == 204
    assert belege(client, akte) == {
        erstes["id"]: sorted([titel, eingang]),
        zweites["id"]: [eingang],
    }
    # Noch einmal derselbe Beleg ändert nichts.
    assert client.post(pfad, json={"dokument_id": erstes["id"]}).status_code == 204
    assert client.delete(f"{pfad}/{erstes['id']}").status_code == 204
    assert belege(client, akte) == {erstes["id"]: [titel], zweites["id"]: [eingang]}
    # Ein Beleg, den es nicht gibt, zu entfernen, ändert nichts.
    assert client.delete(f"{pfad}/{erstes['id']}").status_code == 204
    assert belege(client, akte) == {erstes["id"]: [titel], zweites["id"]: [eingang]}


def test_mehrseitiger_brief_als_mehrere_belege(client: TestClient, akte: str) -> None:
    """Ein Brief mit zwei Seiten als zwei Fotos: beide belegen dasselbe Ereignis."""
    brief = ereignis(client, akte)
    seite_1 = hochladen(client, akte, JPEG, "Seite 1.jpg", ereignis_id=brief).json()
    seite_2 = hochladen(client, akte, JPEG, "Seite 2.jpg", ereignis_id=brief).json()
    assert belege(client, akte) == {seite_1["id"]: [brief], seite_2["id"]: [brief]}


def test_loeschen_ist_endgueltig(client: TestClient, akte: str, ablage: Ablage) -> None:
    titel = ereignis(client, akte)
    neu = hochladen(client, akte, ereignis_id=titel).json()
    pfad = f"{V}/akten/{akte}/dokumente/{neu['id']}"
    assert client.delete(pfad).status_code == 204
    assert liste(client, akte) == []
    assert list(ablage.verzeichnis.iterdir()) == []
    assert client.get(f"{pfad}/inhalt").status_code == 404
    assert client.delete(pfad).status_code == 404
    # Das Ereignis bleibt, nur ohne Beleg.
    ereignisse = client.get(f"{V}/akten/{akte}").json()["ereignisse"]
    assert [e["id"] for e in ereignisse] == [titel]


def test_nur_dokumente_und_ereignisse_der_akte(client: TestClient, akte: str) -> None:
    glaeubiger = client.post(f"{V}/glaeubiger", json={"name": "Beispiel Bank"}).json()["id"]
    andere = client.post(f"{V}/akten", json={"glaeubiger_id": glaeubiger}).json()["id"]
    fremdes_ereignis = ereignis(client, andere)
    dokument = hochladen(client, akte).json()["id"]
    assert client.get(f"{V}/akten/{andere}/dokumente/{dokument}/inhalt").status_code == 404
    assert client.delete(f"{V}/akten/{andere}/dokumente/{dokument}").status_code == 404
    pfad = f"{V}/akten/{akte}/ereignisse/{fremdes_ereignis}/belege"
    assert client.post(pfad, json={"dokument_id": dokument}).status_code == 404
    assert client.delete(f"{pfad}/{dokument}").status_code == 404
    pfad = f"{V}/akten/{andere}/ereignisse/{fremdes_ereignis}/belege"
    assert client.post(pfad, json={"dokument_id": dokument}).status_code == 404
    assert client.delete(f"{pfad}/{dokument}").status_code == 404
    assert hochladen(client, akte, ereignis_id=fremdes_ereignis).status_code == 404
    assert liste(client, andere) == []
    assert client.get(f"{V}/akten/{uuid.uuid4()}/dokumente").status_code == 404


def test_beschaedigte_datei(client: TestClient, akte: str, ablage: Ablage) -> None:
    neu = hochladen(client, akte).json()
    (ablage.verzeichnis / neu["id"]).write_bytes(bytes(64))
    antwort = client.get(f"{V}/akten/{akte}/dokumente/{neu['id']}/inhalt")
    assert antwort.status_code == 500
    assert antwort.json() == {"detail": "Das Dokument ist beschädigt oder fehlt in der Ablage."}


def test_nach_neuer_anmeldung_lesbar(client: TestClient, akte: str) -> None:
    """Der DEK kommt aus der jeweiligen Sitzung, nicht aus einer früheren."""
    neu = hochladen(client, akte).json()
    melde_an(client)
    datei = client.get(f"{V}/akten/{akte}/dokumente/{neu['id']}/inhalt")
    assert datei.content == PDF


def test_aendern_braucht_das_csrf_token(client: TestClient, akte: str) -> None:
    neu = hochladen(client, akte).json()
    client.headers.pop(CSRF_HEADER)
    assert hochladen(client, akte).status_code == 403
    assert client.delete(f"{V}/akten/{akte}/dokumente/{neu['id']}").status_code == 403
    assert client.get(f"{V}/akten/{akte}/dokumente/{neu['id']}/inhalt").status_code == 200


def test_ohne_anmeldung_nichts(client: TestClient, akte: str) -> None:
    neu = hochladen(client, akte).json()
    client.cookies.clear()
    assert client.get(f"{V}/akten/{akte}/dokumente").status_code == 401
    assert client.get(f"{V}/akten/{akte}/dokumente/{neu['id']}/inhalt").status_code == 401


def test_ohne_ablage_503(app_engine: Engine) -> None:
    for client in _client(app_engine, None):
        glaeubiger = client.post(f"{V}/glaeubiger", json={"name": "Muster"}).json()["id"]
        akte = client.post(f"{V}/akten", json={"glaeubiger_id": glaeubiger}).json()["id"]
        antwort = hochladen(client, akte)
        assert antwort.status_code == 503
        assert antwort.json() == {"detail": "Für Dokumente ist kein Speicherort eingerichtet."}
        assert liste(client, akte) == []
