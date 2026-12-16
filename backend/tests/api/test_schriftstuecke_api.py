# SPDX-License-Identifier: AGPL-3.0-or-later
"""Stand von Schriftstücken an Akte und Gläubiger über die Schnittstelle (Fachkonzept Kap. 4.5,
9, 11.1; E-43, E-46, E-54, E-55, E-60, E-62).

Erfundene Personen: ``erika`` richtet den Haushalt ein und lädt ``jonas`` ein. Jeder Test läuft
in einer äußeren Transaktion, die am Ende zurückgerollt wird. Alle Namen, Texte und Dateien
sind erfunden.
"""

import hashlib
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
from app.module.verbindlichkeiten.db import AkteDokument, GlaeubigerDokument
from app.module.verbindlichkeiten.db.texte import AKTENDOKUMENT, GLAEUBIGERDOKUMENT
from tests.anmeldung import ANMELDENAME, GUENSTIG, richte_ein
from tests.api.test_glaeubiger_eintraege_api import glaeubiger, glaeubiger_der_akte
from tests.api.test_rechte_api import GAST, als, gib_frei, neue_akte, zu_zweit
from tests.api.test_schriftverkehr_api import Umgebung, mit_hauptforderung
from tests.kern.dokumente.beispiele import PDF

V = "/api/verbindlichkeiten"
BEZEICHNUNG = "Antwort auf das Ratenangebot vom 02.11.2026; erfundene Bezeichnung"
LEER = {
    "bezeichnung": None,
    "bezeichnung_nicht_lesbar": False,
    "datum_schreiben": None,
    "versendet_am": None,
    "gegenstandslos": False,
}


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


def hochladen(client: TestClient, pfad: str) -> str:
    antwort = client.post(
        f"{pfad}/dokumente",
        content=PDF,
        headers={
            "Content-Type": "application/octet-stream",
            "X-Dateiname": "UTF-8''" + quote("Brief.pdf", safe=""),
        },
    )
    assert antwort.status_code == 201, antwort.text
    return antwort.json()["id"]


def dokumente(client: TestClient, pfad: str) -> Any:
    antwort = client.get(f"{pfad}/dokumente")
    assert antwort.status_code == 200, antwort.text
    assert antwort.headers["Cache-Control"] == "no-store"
    return antwort.json()


def stand(eintrag: dict[str, Any]) -> dict[str, Any]:
    return {schluessel: eintrag[schluessel] for schluessel in LEER}


def setze(client: TestClient, pfad: str, dokument_id: str, **angaben: object) -> int:
    return client.put(f"{pfad}/dokumente/{dokument_id}/schriftstueck", json=angaben).status_code


# --- An der Akte --------------------------------------------------------------------------------


def test_angaben_aendern_und_lesen(client: TestClient) -> None:
    pfad = f"{V}/akten/{neue_akte(client)}"
    dokument_id = hochladen(client, pfad)
    [eintrag] = dokumente(client, pfad)
    assert stand(eintrag) == LEER
    assert eintrag["entwurf"] is False

    assert (
        setze(
            client,
            pfad,
            dokument_id,
            bezeichnung=f"  {BEZEICHNUNG}\n",
            datum_schreiben="2026-11-02",
            versendet_am="2026-11-03",
            gegenstandslos=True,
        )
        == 204
    )
    [eintrag] = dokumente(client, pfad)
    assert stand(eintrag) == {
        "bezeichnung": BEZEICHNUNG,
        "bezeichnung_nicht_lesbar": False,
        "datum_schreiben": "2026-11-02",
        "versendet_am": "2026-11-03",
        "gegenstandslos": True,
    }
    assert eintrag["dateiname"] == "Brief.pdf"

    # Alle Angaben werden ersetzt; eine Bezeichnung nur aus Leerraum ist keine.
    assert setze(client, pfad, dokument_id, bezeichnung="   ") == 204
    [eintrag] = dokumente(client, pfad)
    assert stand(eintrag) == LEER


def test_datei_und_inhalt_bleiben_unveraendert(client: TestClient) -> None:
    """E-43: Die Angaben ändern nichts an der Datei."""
    pfad = f"{V}/akten/{neue_akte(client)}"
    dokument_id = hochladen(client, pfad)
    assert setze(client, pfad, dokument_id, bezeichnung=BEZEICHNUNG, gegenstandslos=True) == 204
    inhalt = client.get(f"{pfad}/dokumente/{dokument_id}/inhalt")
    assert inhalt.status_code == 200
    assert hashlib.sha256(inhalt.content).digest() == hashlib.sha256(PDF).digest()


def test_audit_log_nennt_nur_geaenderte_felder(umgebung: Umgebung, client: TestClient) -> None:
    akte_id = neue_akte(client)
    pfad = f"{V}/akten/{akte_id}"
    dokument_id = hochladen(client, pfad)
    assert setze(client, pfad, dokument_id, bezeichnung=BEZEICHNUNG) == 204
    # Unveränderte Bezeichnung: Das Chiffrat bleibt, das Audit-Log nennt nur das neue Feld.
    assert setze(client, pfad, dokument_id, bezeichnung=BEZEICHNUNG, gegenstandslos=True) == 204
    with umgebung.fabrik() as session:
        session.execute(text("SET CONSTRAINTS ALL IMMEDIATE"))
        session.execute(text("SET CONSTRAINTS ALL DEFERRED"))
        eintraege = session.execute(
            select(AuditEintrag.aktion, AuditEintrag.felder)
            .where(
                AuditEintrag.entitaet_typ == "akte_dokument",
                AuditEintrag.entitaet_id == uuid.UUID(akte_id),
            )
            .order_by(AuditEintrag.id)
        ).all()
    assert [tuple(e) for e in eintraege] == [
        ("anlegen", None),
        ("aendern", ["bezeichnung", "schluesselversion"]),
        ("aendern", ["gegenstandslos"]),
    ]
    assert "Ratenangebot" not in str(eintraege)


@pytest.mark.parametrize(
    "angaben",
    [
        {"bezeichnung": "x" * 2_001},
        {"datum_schreiben": "gestern"},
        {"versendet_am": "2026-13-01"},
        {"gegenstandslos": "vielleicht"},
    ],
    ids=["bezeichnung-zu-lang", "datum", "versendet", "gegenstandslos"],
)
def test_ungueltige_angaben(client: TestClient, angaben: dict[str, object]) -> None:
    pfad = f"{V}/akten/{neue_akte(client)}"
    dokument_id = hochladen(client, pfad)
    assert setze(client, pfad, dokument_id, **angaben) == 422


def test_bezeichnung_mit_2000_zeichen(client: TestClient) -> None:
    pfad = f"{V}/akten/{neue_akte(client)}"
    dokument_id = hochladen(client, pfad)
    assert setze(client, pfad, dokument_id, bezeichnung="ä" * 2_000) == 204
    [eintrag] = dokumente(client, pfad)
    assert eintrag["bezeichnung"] == "ä" * 2_000


def test_nur_dokumente_dieser_akte(client: TestClient) -> None:
    pfad = f"{V}/akten/{neue_akte(client)}"
    andere = f"{V}/akten/{neue_akte(client)}"
    fremd = hochladen(client, andere)
    am_glaeubiger = hochladen(client, f"{V}/glaeubiger/{glaeubiger(client)}")
    assert setze(client, pfad, fremd) == 404
    assert setze(client, pfad, am_glaeubiger) == 404
    assert setze(client, pfad, str(uuid.uuid4())) == 404
    assert setze(client, f"{V}/akten/{uuid.uuid4()}", fremd) == 404


def test_irrtuemlich_geschlossene_akte(client: TestClient) -> None:
    """E-46 sperrt Ereignisse, Zahlungen und Bestandteile, nicht die Dokumente der Akte."""
    akte_id = mit_hauptforderung(client)
    pfad = f"{V}/akten/{akte_id}"
    dokument_id = hochladen(client, pfad)
    assert client.post(f"{pfad}/irrtuemlich").status_code == 204
    assert setze(client, pfad, dokument_id, gegenstandslos=True) == 204
    [eintrag] = dokumente(client, pfad)
    assert eintrag["gegenstandslos"] is True


def test_rechte_an_der_akte(umgebung: Umgebung) -> None:
    """Lesen ab Stufe „lesen“, ändern ab „bearbeiten“ (E-54)."""
    client = umgebung.client
    zu_zweit(client, "haushalt_getrennt")
    akte_id = neue_akte(client)
    pfad = f"{V}/akten/{akte_id}"
    dokument_id = hochladen(client, pfad)
    assert setze(client, pfad, dokument_id, bezeichnung=BEZEICHNUNG) == 204

    als(client, GAST)
    assert client.get(f"{pfad}/dokumente").status_code == 404
    assert setze(client, pfad, dokument_id) == 404
    als(client, ANMELDENAME)
    assert gib_frei(client, akte_id, "lesen").status_code == 204

    als(client, GAST)
    [eintrag] = dokumente(client, pfad)
    assert eintrag["bezeichnung"] == BEZEICHNUNG
    assert setze(client, pfad, dokument_id, gegenstandslos=True) == 403

    als(client, ANMELDENAME)
    assert gib_frei(client, akte_id, "bearbeiten").status_code == 204
    als(client, GAST)
    assert setze(client, pfad, dokument_id, bezeichnung=BEZEICHNUNG, gegenstandslos=True) == 204


def test_bezeichnung_nicht_lesbar(umgebung: Umgebung, client: TestClient) -> None:
    pfad = f"{V}/akten/{neue_akte(client)}"
    dokument_id = hochladen(client, pfad)
    assert (
        setze(client, pfad, dokument_id, bezeichnung=BEZEICHNUNG, versendet_am="2026-11-03") == 204
    )
    with umgebung.fabrik() as session:
        session.execute(
            update(AkteDokument)
            .where(AkteDokument.dokument_id == uuid.UUID(dokument_id))
            .values(bezeichnung=bytes(40))
        )
        session.commit()
    [eintrag] = dokumente(client, pfad)
    assert (eintrag["bezeichnung"], eintrag["bezeichnung_nicht_lesbar"]) == (None, True)
    assert eintrag["versendet_am"] == "2026-11-03"
    # Ändern ersetzt die beschädigte Bezeichnung.
    assert setze(client, pfad, dokument_id, bezeichnung="neu") == 204
    [eintrag] = dokumente(client, pfad)
    assert (eintrag["bezeichnung"], eintrag["bezeichnung_nicht_lesbar"]) == ("neu", False)


def test_bezeichnungen_im_haushalt_fuer_den_schluesselwechsel(
    umgebung: Umgebung, client: TestClient
) -> None:
    """Der Schlüsselwechsel findet die Bezeichnungen über den Haushalt der Zeile (E-52, E-62)."""
    an_akte = hochladen(client, f"{V}/akten/{neue_akte(client)}")
    glaeubiger_pfad = f"{V}/glaeubiger/{glaeubiger(client)}"
    am_glaeubiger = hochladen(client, glaeubiger_pfad)
    with umgebung.fabrik() as session:
        haushalt_id = session.scalars(
            select(Benutzer.haushalt_id).where(Benutzer.anmeldename == ANMELDENAME)
        ).one()
        assert session.scalars(
            select(AkteDokument.dokument_id).where(AKTENDOKUMENT.haushalt(haushalt_id))
        ).all() == [uuid.UUID(an_akte)]
        assert session.scalars(
            select(GlaeubigerDokument.dokument_id).where(GLAEUBIGERDOKUMENT.haushalt(haushalt_id))
        ).all() == [uuid.UUID(am_glaeubiger)]
        assert (
            session.scalars(
                select(AkteDokument.dokument_id).where(AKTENDOKUMENT.haushalt(uuid.uuid4()))
            ).all()
            == []
        )


# --- Am Gläubiger -------------------------------------------------------------------------------


def test_am_glaeubiger_aendern_und_lesen(umgebung: Umgebung, client: TestClient) -> None:
    glaeubiger_id = glaeubiger(client)
    pfad = f"{V}/glaeubiger/{glaeubiger_id}"
    dokument_id = hochladen(client, pfad)
    [eintrag] = dokumente(client, pfad)
    assert stand(eintrag) == LEER
    assert (
        setze(client, pfad, dokument_id, bezeichnung=BEZEICHNUNG, versendet_am="2026-11-03") == 204
    )
    [eintrag] = dokumente(client, pfad)
    assert (eintrag["bezeichnung"], eintrag["versendet_am"]) == (BEZEICHNUNG, "2026-11-03")
    # Über die Akte desselben Gläubigers ist es nicht erreichbar.
    akte_id = neue_akte(client)
    assert setze(client, f"{V}/akten/{akte_id}", dokument_id) == 404
    assert (
        setze(client, f"{V}/glaeubiger/{glaeubiger_der_akte(client, akte_id)}", dokument_id) == 404
    )
    with umgebung.fabrik() as session:
        session.execute(text("SET CONSTRAINTS ALL IMMEDIATE"))
        session.execute(text("SET CONSTRAINTS ALL DEFERRED"))
        felder = session.scalars(
            select(AuditEintrag.felder)
            .where(
                AuditEintrag.entitaet_typ == "glaeubiger_dokument",
                AuditEintrag.entitaet_id == uuid.UUID(glaeubiger_id),
                AuditEintrag.aktion == "aendern",
            )
            .order_by(AuditEintrag.id)
        ).all()
    assert felder == [["bezeichnung", "schluesselversion", "versendet_am"]]


def test_am_glaeubiger_getrennt_aendert_nur_wer_es_sieht(umgebung: Umgebung) -> None:
    client = umgebung.client
    zu_zweit(client, "haushalt_getrennt")
    akte_id = neue_akte(client)
    glaeubiger_id = glaeubiger_der_akte(client, akte_id)
    pfad = f"{V}/glaeubiger/{glaeubiger_id}"
    von_erika = hochladen(client, pfad)
    assert gib_frei(client, akte_id, "bearbeiten").status_code == 204

    als(client, GAST)
    assert dokumente(client, pfad) == []
    assert setze(client, pfad, von_erika, gegenstandslos=True) == 404
    von_jonas = hochladen(client, pfad)
    assert setze(client, pfad, von_jonas, bezeichnung=BEZEICHNUNG) == 204

    als(client, ANMELDENAME)
    [eintrag] = dokumente(client, pfad)
    assert (eintrag["id"], eintrag["gegenstandslos"]) == (von_erika, False)
