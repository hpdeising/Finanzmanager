# SPDX-License-Identifier: AGPL-3.0-or-later
"""Schnittstelle der Schreiben V-01 bis V-06 (Fachkonzept Kap. 9).

Jeder Test läuft in einer äußeren Transaktion, die am Ende zurückgerollt wird. Das PDF macht
ein echtes Gotenberg (``FINANZMANAGER_TEST_GOTENBERG_URL``). Alle Namen und Anschriften sind
erfunden.
"""

import io
from collections.abc import Callable, Iterator
from datetime import date
from pathlib import Path
from typing import Any

import pytest
from docx import Document
from fastapi.testclient import TestClient
from sqlalchemy import Engine
from sqlalchemy.orm import sessionmaker

from app.api import erzeuge_app
from app.kern.dokumente import Ablage, Gotenberg
from app.module.verbindlichkeiten.api import schreiben as schreiben_api
from app.module.verbindlichkeiten.schreiben import V06_HINWEIS
from tests.anmeldung import GUENSTIG, richte_ein

V = "/api/verbindlichkeiten"
DOCX_TYP = "application/vnd.openxmlformats-officedocument.wordprocessingml.document"

ABSENDER = {
    "name": "Erika Beispiel",
    "zeilen": ["Testweg 1"],
    "plz": "12345",
    "ort": "Beispielstadt",
}
EMPFAENGER = {
    "name": "Muster Inkasso GmbH",
    "zeilen": ["Postfach 1"],
    "plz": "54321",
    "ort": "Musterort",
}

Fabrik = Callable[[Gotenberg | None], TestClient]


@pytest.fixture
def neuer_client(
    app_engine: Engine, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> Iterator[Fabrik]:
    """Client mit oder ohne PDF-Dienst; Haushalt in Schleswig-Holstein, heute 08.12.2026."""
    monkeypatch.setattr(schreiben_api, "heute", lambda: date(2026, 12, 8))
    with app_engine.connect() as verbindung:
        transaktion = verbindung.begin()
        fabrik = sessionmaker(
            bind=verbindung, join_transaction_mode="create_savepoint", expire_on_commit=False
        )
        offen: list[TestClient] = []

        def erzeuge(pdf: Gotenberg | None) -> TestClient:
            app = erzeuge_app(fabrik, pdf=pdf, passwort_hasher=GUENSTIG, dokumente=Ablage(tmp_path))
            testclient = TestClient(app).__enter__()
            offen.append(testclient)
            richte_ein(testclient)
            return testclient

        try:
            yield erzeuge
        finally:
            for testclient in offen:
                testclient.__exit__(None, None, None)
            transaktion.rollback()


@pytest.fixture
def client(neuer_client: Fabrik) -> TestClient:
    return neuer_client(None)


def akte(client: TestClient, *, anschrift: str | None = "Postfach 1\n54321 Musterort") -> str:
    glaeubiger = client.post(
        f"{V}/glaeubiger", json={"name": "Muster Inkasso GmbH", "anschrift": anschrift}
    )
    assert glaeubiger.status_code == 201, glaeubiger.text
    antwort = client.post(
        f"{V}/akten",
        json={"glaeubiger_id": glaeubiger.json()["id"], "aktenzeichen_glaeubiger": "AZ-7"},
    )
    assert antwort.status_code == 201, antwort.text
    return antwort.json()["id"]


def ereignis(client: TestClient, akte_id: str, **body: Any) -> None:
    antwort = client.post(f"{V}/akten/{akte_id}/ereignisse", json=body)
    assert antwort.status_code == 201, antwort.text


def erzeuge(
    client: TestClient,
    akte_id: str,
    nummer: str,
    *,
    dateiformat: str = "docx",
    ablegen: bool | None = None,
    **body: Any,
) -> Any:
    eingabe = {"absender": ABSENDER, "empfaenger": EMPFAENGER, **body}
    parameter: dict[str, str] = {"format": dateiformat}
    if ablegen is not None:
        parameter["ablegen"] = "true" if ablegen else "false"
    return client.post(f"{V}/akten/{akte_id}/schreiben/{nummer}", json=eingabe, params=parameter)


def text(docx: bytes) -> str:
    return "\n".join(a.text for a in Document(io.BytesIO(docx)).paragraphs)


def test_katalog(client: TestClient) -> None:
    antwort = client.get(f"{V}/schreiben")
    assert antwort.status_code == 200, antwort.text
    katalog = {s["nummer"]: s for s in antwort.json()}
    assert list(katalog) == ["V-01", "V-02", "V-03", "V-04", "V-05", "V-06"]
    assert katalog["V-04"]["empfaenger"] == "vollstreckungsgericht"
    assert katalog["V-04"]["mindestens_eins"] == ["nachweis_quittung", "nachweis_titel"]
    assert katalog["V-05"]["empfaenger"] == "auskunftei"
    assert katalog["V-06"]["bestaetigung"] == V06_HINWEIS
    assert [f["name"] for f in katalog["V-02"]["felder"]] == ["rate", "beginn"]


def test_vorbelegung_glaeubiger(client: TestClient) -> None:
    akte_id = akte(client)
    ereignis(client, akte_id, typ="ratenplan_vereinbart", datum="2025-01-10", rate="75.00")
    antwort = client.get(f"{V}/akten/{akte_id}/schreiben/V-02")
    assert antwort.status_code == 200, antwort.text
    assert antwort.json() == {
        "empfaenger": [
            {
                "kennung": "glaeubiger",
                "anschrift": {
                    "name": "Muster Inkasso GmbH",
                    "zeilen": ["Postfach 1"],
                    "plz": "54321",
                    "ort": "Musterort",
                },
                "vorausgewaehlt": True,
                "zeichen": "AZ-7",
            }
        ],
        "felder": {"rate": "75.00"},
    }


def vertreter(client: TestClient, akte_id: str, *, zeichen: str | None = "INK-99/25") -> str:
    """Vertreter anlegen, ab 01.03.2025 an der Akte, auf Wunsch mit eigenem Aktenzeichen."""
    antwort = client.post(
        f"{V}/vertreter",
        json={
            "name": "Beispiel Forderungsmanagement",
            "art": "inkasso",
            "anschrift": "Weg 2\n11111 Beispielburg",
        },
    )
    assert antwort.status_code == 201, antwort.text
    vertreter_id = antwort.json()["id"]
    ereignis(client, akte_id, typ="vertreterwechsel", datum="2025-03-01", vertreter_id=vertreter_id)
    if zeichen is not None:
        z = client.post(
            f"{V}/akten/{akte_id}/aktenzeichen",
            json={"stelle": "vertreter", "aktenzeichen": zeichen, "vertreter_id": vertreter_id},
        )
        assert z.status_code == 201, z.text
    return vertreter_id


def test_vorbelegung_schlaegt_den_vertreter_mit_seinem_zeichen_vor(client: TestClient) -> None:
    """Kap. 9, E-59: der Vertreter am Tag des Schreibens, mit dessen Aktenzeichen; der
    Gläubiger bleibt zur Auswahl."""
    akte_id = akte(client)
    vertreter(client, akte_id)
    antwort = client.get(f"{V}/akten/{akte_id}/schreiben/V-01")
    assert antwort.status_code == 200, antwort.text
    assert [
        (e["kennung"], e["anschrift"]["name"], e["vorausgewaehlt"], e["zeichen"])
        for e in antwort.json()["empfaenger"]
    ] == [
        ("vertreter", "Beispiel Forderungsmanagement", True, "INK-99/25"),
        ("glaeubiger", "Muster Inkasso GmbH", False, "AZ-7"),
    ]
    assert antwort.json()["empfaenger"][0]["anschrift"]["plz"] == "11111"


def test_vorbelegung_vertreter_ohne_eigenes_zeichen(client: TestClient) -> None:
    akte_id = akte(client)
    vertreter(client, akte_id, zeichen=None)
    empfaenger = client.get(f"{V}/akten/{akte_id}/schreiben/V-01").json()["empfaenger"]
    assert [(e["kennung"], e["zeichen"]) for e in empfaenger] == [
        ("vertreter", None),
        ("glaeubiger", "AZ-7"),
    ]


def test_vorbelegung_nach_wechsel_zu_kein_vertreter(client: TestClient) -> None:
    """„Kein Vertreter“ heißt, der Gläubiger schreibt wieder selbst (E-59)."""
    akte_id = akte(client)
    vertreter(client, akte_id)
    ereignis(client, akte_id, typ="vertreterwechsel", datum="2025-06-01", vertreter_id=None)
    empfaenger = client.get(f"{V}/akten/{akte_id}/schreiben/V-01").json()["empfaenger"]
    assert [(e["kennung"], e["vorausgewaehlt"], e["zeichen"]) for e in empfaenger] == [
        ("glaeubiger", True, "AZ-7")
    ]


def test_vertreter_erst_ab_dem_tag_des_wechsels(client: TestClient) -> None:
    """Maßgeblich ist der Tag des Schreibens (heute 08.12.2026); ein späterer Wechsel zählt
    noch nicht."""
    akte_id = akte(client)
    antwort = client.post(
        f"{V}/vertreter", json={"name": "Kanzlei Beispiel", "art": "rechtsanwalt"}
    )
    ereignis(
        client,
        akte_id,
        typ="vertreterwechsel",
        datum="2027-01-01",
        vertreter_id=antwort.json()["id"],
    )
    empfaenger = client.get(f"{V}/akten/{akte_id}/schreiben/V-01").json()["empfaenger"]
    assert [e["kennung"] for e in empfaenger] == ["glaeubiger"]


def test_schreiben_nimmt_das_zeichen_des_vorausgewaehlten_empfaengers(client: TestClient) -> None:
    akte_id = akte(client)
    vertreter(client, akte_id)
    inhalt = text(erzeuge(client, akte_id, "V-01").content)
    assert "INK-99/25" in inhalt
    assert "AZ-7" not in inhalt


@pytest.mark.parametrize(("zeichen", "erwartet"), [("Eigenes 1", "Eigenes 1"), ("", None)])
def test_schreiben_mit_geaendertem_zeichen(
    client: TestClient, zeichen: str, erwartet: str | None
) -> None:
    """Der Vorschlag bleibt änderbar (E-59); leer heißt kein Zeichen."""
    akte_id = akte(client)
    vertreter(client, akte_id)
    antwort = erzeuge(client, akte_id, "V-01", zeichen=zeichen)
    assert antwort.status_code == 200, antwort.text
    inhalt = text(antwort.content)
    assert "INK-99/25" not in inhalt
    assert "AZ-7" not in inhalt
    if erwartet is not None:
        assert erwartet in inhalt


def test_schreiben_zeichen_einzeilig(client: TestClient) -> None:
    akte_id = akte(client)
    antwort = erzeuge(client, akte_id, "V-01", zeichen="A\nB")
    assert antwort.status_code == 422
    assert "Ihr Zeichen" in antwort.text


def test_vorbelegung_gericht_nach_land_des_haushalts(client: TestClient) -> None:
    akte_id = akte(client)
    ereignis(
        client,
        akte_id,
        typ="eintragungsanordnung",
        datum="2025-03-01",
        dr_aktenzeichen="DR II 123/26",
        gerichtsvollzieher="Gerichtsvollzieherin Beispiel",
    )
    antwort = client.get(f"{V}/akten/{akte_id}/schreiben/V-04")
    assert antwort.status_code == 200, antwort.text
    vorschlaege = antwort.json()["empfaenger"]
    assert len(vorschlaege) == 16
    gewaehlt = [v for v in vorschlaege if v["vorausgewaehlt"]]
    assert [v["kennung"] for v in gewaehlt] == ["vollstreckungsgericht.SH"]
    assert gewaehlt[0]["anschrift"]["ort"] == "Schleswig"
    assert antwort.json()["felder"] == {
        "eintragungsanordnung_am": "2025-03-01",
        "dr_aktenzeichen": "DR II 123/26",
        "gerichtsvollzieher": "Gerichtsvollzieherin Beispiel",
        "glaeubiger": "Muster Inkasso GmbH",
    }


def test_vorbelegung_auskunfteien(client: TestClient) -> None:
    akte_id = akte(client, anschrift=None)
    vorschlaege = client.get(f"{V}/akten/{akte_id}/schreiben/V-05").json()["empfaenger"]
    assert [v["kennung"] for v in vorschlaege] == [
        "auskunftei.schufa",
        "auskunftei.infoscore",
        "auskunftei.crif",
    ]
    assert not any(v["vorausgewaehlt"] for v in vorschlaege)


def test_word_dokument(client: TestClient) -> None:
    akte_id = akte(client)
    antwort = erzeuge(client, akte_id, "V-01")
    assert antwort.status_code == 200, antwort.text
    assert antwort.headers["content-type"] == DOCX_TYP
    assert antwort.headers["content-disposition"] == 'attachment; filename="V-01.docx"'
    assert antwort.headers["cache-control"] == "no-store"
    inhalt = text(antwort.content)
    assert "Vor Versand prüfen" in inhalt
    assert "Beispielstadt, 08.12.2026" in inhalt
    assert "AZ-7" in inhalt


@pytest.mark.parametrize(
    ("nachweis", "erwartet"), [(None, False), ("liegt_vor", False), ("behauptet", True)]
)
def test_v01_bittet_bei_behauptetem_titel_um_eine_kopie(
    client: TestClient, nachweis: str | None, erwartet: bool
) -> None:
    """Entscheidung vom 18.12.2026 (Kap. 5.5, E-59): Der Satz steht in V-01 nur, wenn die Akte
    einen Titel hat, den der Gläubiger nur behauptet."""
    akte_id = akte(client)
    if nachweis is not None:
        antwort = client.post(
            f"{V}/akten/{akte_id}/titel",
            json={
                "art": "vollstreckungsbescheid",
                "stelle": "Amtsgericht Beispielstadt",
                "aktenzeichen": "25-0000001-0-1",
                "nachweis": nachweis,
            },
        )
        assert antwort.status_code == 201, antwort.text
    antwort = erzeuge(client, akte_id, "V-01")
    assert antwort.status_code == 200, antwort.text
    assert (
        "Bitte senden Sie mir außerdem eine Kopie des Titels, auf den Sie die Forderung stützen."
        in text(antwort.content)
    ) is erwartet


def test_pdf(neuer_client: Fabrik, gotenberg: Gotenberg) -> None:
    client = neuer_client(gotenberg)
    akte_id = akte(client)
    antwort = erzeuge(client, akte_id, "V-01", dateiformat="pdf")
    assert antwort.status_code == 200, antwort.text
    assert antwort.headers["content-type"] == "application/pdf"
    assert antwort.headers["content-disposition"] == 'attachment; filename="V-01.pdf"'
    assert antwort.content.startswith(b"%PDF-")


def test_ablegen_als_entwurf(neuer_client: Fabrik, gotenberg: Gotenberg, tmp_path: Path) -> None:
    """Auf Wunsch liegt das PDF als Entwurf bei den Dokumenten der Akte; kein Ereignis."""
    client = neuer_client(gotenberg)
    akte_id = akte(client)
    antwort = erzeuge(client, akte_id, "V-01", dateiformat="pdf", ablegen=True)
    assert antwort.status_code == 200, antwort.text
    dokument_id = antwort.headers["x-dokument-id"]

    dokumente = client.get(f"{V}/akten/{akte_id}/dokumente").json()
    assert [(d["id"], d["art"], d["dateiname"], d["entwurf"], d["belegt"]) for d in dokumente] == [
        (dokument_id, "pdf", "V-01 Entwurf 2026-12-08.pdf", True, [])
    ]
    inhalt = client.get(f"{V}/akten/{akte_id}/dokumente/{dokument_id}/inhalt")
    assert inhalt.content == antwort.content
    assert len(list(tmp_path.iterdir())) == 1
    assert client.get(f"{V}/akten/{akte_id}").json()["ereignisse"] == []


def test_ohne_kaestchen_wird_nichts_abgelegt(client: TestClient, tmp_path: Path) -> None:
    akte_id = akte(client)
    for ablegen in (None, False):
        antwort = erzeuge(client, akte_id, "V-01", ablegen=ablegen)
        assert antwort.status_code == 200, antwort.text
        assert "x-dokument-id" not in antwort.headers
    assert client.get(f"{V}/akten/{akte_id}/dokumente").json() == []
    assert list(tmp_path.iterdir()) == []


def test_abgelegt_wird_nur_das_pdf(client: TestClient, tmp_path: Path) -> None:
    """Dokumente sind PDF, JPEG oder PNG (E-43); ein Word-Dokument wird nicht abgelegt."""
    akte_id = akte(client)
    antwort = erzeuge(client, akte_id, "V-01", ablegen=True)
    assert antwort.status_code == 422
    assert "PDF" in antwort.json()["detail"]
    assert client.get(f"{V}/akten/{akte_id}/dokumente").json() == []
    assert list(tmp_path.iterdir()) == []


def test_ablegen_ohne_ablage(app_engine: Engine, gotenberg: Gotenberg) -> None:
    with app_engine.connect() as verbindung:
        transaktion = verbindung.begin()
        fabrik = sessionmaker(
            bind=verbindung, join_transaction_mode="create_savepoint", expire_on_commit=False
        )
        try:
            with TestClient(erzeuge_app(fabrik, pdf=gotenberg, passwort_hasher=GUENSTIG)) as c:
                richte_ein(c)
                akte_id = akte(c)
                antwort = erzeuge(c, akte_id, "V-01", dateiformat="pdf", ablegen=True)
                assert antwort.status_code == 503
                assert erzeuge(c, akte_id, "V-01", dateiformat="pdf").status_code == 200
        finally:
            transaktion.rollback()


def test_pdf_nicht_eingerichtet(client: TestClient) -> None:
    akte_id = akte(client)
    antwort = erzeuge(client, akte_id, "V-01", dateiformat="pdf")
    assert antwort.status_code == 503
    assert "Word-Dokument" in antwort.json()["detail"]


def test_v06_braucht_bestaetigung(client: TestClient) -> None:
    akte_id = akte(client)
    assert erzeuge(client, akte_id, "V-06").status_code == 422
    antwort = erzeuge(client, akte_id, "V-06", bestaetigt=True)
    assert antwort.status_code == 200, antwort.text
    assert V06_HINWEIS in text(antwort.content)


def test_ungueltige_felder(client: TestClient) -> None:
    akte_id = akte(client)
    assert erzeuge(client, akte_id, "V-02", felder={"rate": "75"}).status_code == 422
    assert erzeuge(client, akte_id, "V-01", felder={"fremd": "x"}).status_code == 422
    ohne_ort = {**ABSENDER, "ort": ""}
    assert erzeuge(client, akte_id, "V-01", absender=ohne_ort).status_code == 422


def test_unbekannt(client: TestClient) -> None:
    akte_id = akte(client)
    unbekannt = "00000000-0000-0000-0000-000000000000"
    assert client.get(f"{V}/akten/{unbekannt}/schreiben/V-01").status_code == 404
    assert erzeuge(client, unbekannt, "V-01").status_code == 404
    assert client.get(f"{V}/akten/{akte_id}/schreiben/V-07").status_code == 422
