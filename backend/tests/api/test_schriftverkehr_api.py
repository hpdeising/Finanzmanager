# SPDX-License-Identifier: AGPL-3.0-or-later
"""Schriftverkehr und Chronik der Akte über die Schnittstelle (Fachkonzept Kap. 4.5, 11.1;
E-46, E-55, E-57, E-62).

Erfundene Personen: ``erika`` richtet den Haushalt ein und lädt ``jonas`` ein. Jeder Test läuft
in einer äußeren Transaktion, die am Ende zurückgerollt wird. Alle Texte sind erfunden.
"""

import uuid
from collections.abc import Iterator
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import Engine, select, text, update
from sqlalchemy.orm import Session, sessionmaker

from app.api import erzeuge_app
from app.kern.audit import AuditEintrag
from app.kern.dokumente import Ablage
from app.kern.texte import REGISTER
from app.module.verbindlichkeiten.db import EreignisZeile
from tests.anmeldung import ANMELDENAME, GUENSTIG, richte_ein
from tests.api.test_rechte_api import GAST, als, gib_frei, neue_akte, zu_zweit

V = "/api/verbindlichkeiten"
BRIEF = {
    "datum": "2024-03-05",
    "uhrzeit": "09:30",
    "richtung": "eingehend",
    "art": "Brief vom Inkassobüro",
    "text": "Mahnung über die Restforderung, Frist bis Monatsende.\nZweite Zeile.",
}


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


def erfasse(client: TestClient, akte_id: str, **angaben: object) -> str:
    antwort = client.post(f"{V}/akten/{akte_id}/schriftverkehr", json={**BRIEF, **angaben})
    assert antwort.status_code == 201, antwort.text
    return antwort.json()["id"]


def chronik(client: TestClient, akte_id: str, **abfrage: object) -> Any:
    antwort = client.post(f"{V}/akten/{akte_id}/chronik", json=abfrage)
    assert antwort.status_code == 200, antwort.text
    return antwort.json()


def mit_hauptforderung(client: TestClient) -> str:
    akte_id = neue_akte(client)
    antwort = client.post(
        f"{V}/akten/{akte_id}/bestandteile",
        json={"kennung": "hf", "art": "hauptforderung", "betrag": "100.00"},
    )
    assert antwort.status_code == 201, antwort.text
    return akte_id


def zeile(umgebung: Umgebung, ereignis_id: str) -> EreignisZeile:
    with umgebung.fabrik() as session:
        return session.get_one(EreignisZeile, uuid.UUID(ereignis_id))


def protokoll(umgebung: Umgebung, ereignis_id: str) -> list[tuple[str, list[str] | None]]:
    """Aktionen und Felder am Ereignis im Audit-Log (Trigger vorher ausgelöst, wie in
    ``test_aktentexte_api``)."""
    with umgebung.fabrik() as session:
        session.execute(text("SET CONSTRAINTS ALL IMMEDIATE"))
        session.execute(text("SET CONSTRAINTS ALL DEFERRED"))
        return [
            (aktion, felder)
            for aktion, felder in session.execute(
                select(AuditEintrag.aktion, AuditEintrag.felder)
                .where(
                    AuditEintrag.entitaet_typ == "ereignis",
                    AuditEintrag.entitaet_id == uuid.UUID(ereignis_id),
                )
                .order_by(AuditEintrag.id)
            )
        ]


def test_erfassen_und_in_der_chronik_lesen(client: TestClient) -> None:
    akte_id = neue_akte(client)
    ereignis_id = erfasse(client, akte_id)
    antwort = client.post(f"{V}/akten/{akte_id}/chronik", json={})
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


def test_ohne_art_und_uhrzeit(client: TestClient) -> None:
    akte_id = neue_akte(client)
    erfasse(client, akte_id, art=None, uhrzeit=None, richtung="intern")
    (eintrag,) = chronik(client, akte_id)
    assert (eintrag["art"], eintrag["uhrzeit"], eintrag["richtung"]) == (None, None, "intern")


def test_im_detail_ohne_text(client: TestClient) -> None:
    """Die Akte nennt den Schriftverkehr, damit sich Belege anhängen lassen; der Text steht nur
    in der Chronik."""
    akte_id = neue_akte(client)
    ereignis_id = erfasse(client, akte_id)
    antwort = client.get(f"{V}/akten/{akte_id}")
    (ereignis,) = [e for e in antwort.json()["ereignisse"] if e["id"] == ereignis_id]
    assert ereignis["typ"] == "schriftverkehr"
    assert (ereignis["uhrzeit"], ereignis["richtung"], ereignis["art"]) == (
        "09:30",
        "eingehend",
        "Brief vom Inkassobüro",
    )
    assert "Mahnung" not in antwort.text


def test_text_nur_verschluesselt(umgebung: Umgebung, client: TestClient) -> None:
    akte_id = neue_akte(client)
    ereignis_id = erfasse(client, akte_id)
    gespeichert = zeile(umgebung, ereignis_id)
    assert isinstance(gespeichert.text, bytes)
    assert b"Mahnung" not in gespeichert.text
    assert gespeichert.schluesselversion == 1
    assert gespeichert.details == {"richtung": "eingehend", "art": "Brief vom Inkassobüro"}


def test_wirkt_auf_nichts(client: TestClient) -> None:
    """Weder Restschuld noch Fristen, Verjährung oder Status ändern sich (E-57)."""
    akte_id = mit_hauptforderung(client)
    assert (
        client.post(f"{V}/akten/{akte_id}/zahlungen", json={"datum": "2024-02-01", "betrag": "5"})
    ).status_code == 201

    def stand() -> dict[str, Any]:
        detail = client.get(f"{V}/akten/{akte_id}").json()
        return {k: detail[k] for k in ("berechnung", "fristen", "verjaehrung", "status")}

    vorher = stand()
    for richtung in ("eingehend", "ausgehend", "intern"):
        erfasse(client, akte_id, richtung=richtung, datum="2024-04-01")
    assert stand() == vorher


@pytest.mark.parametrize(
    "angaben",
    [
        {"text": ""},
        {"text": "  \n "},
        {"text": "x" * 10_001},
        {"richtung": "seitwaerts"},
        {"richtung": None},
        {"datum": None},
        {"uhrzeit": "24:00"},
        {"uhrzeit": "9:30"},
        {"uhrzeit": "09:30:15"},
        {"uhrzeit": "09:30+01:00"},
        {"art": "x" * 301},
        {"art": "zwei\nZeilen"},
        {"betrag": "10.00"},
    ],
)
def test_ungueltige_angaben(client: TestClient, angaben: dict[str, object]) -> None:
    akte_id = neue_akte(client)
    antwort = client.post(f"{V}/akten/{akte_id}/schriftverkehr", json={**BRIEF, **angaben})
    assert antwort.status_code == 422, antwort.text
    assert "Mahnung" not in antwort.text
    assert chronik(client, akte_id) == []


def test_zehntausend_zeichen_passen(client: TestClient) -> None:
    """Die Grenze zählt Zeichen, auch solche mit 4 Byte in UTF-8."""
    akte_id = neue_akte(client)
    langer_text = "\N{GRINNING FACE}" * 10_000
    erfasse(client, akte_id, text=langer_text)
    assert chronik(client, akte_id)[0]["text"] == langer_text


def test_nicht_ueber_den_allgemeinen_weg(client: TestClient) -> None:
    akte_id = neue_akte(client)
    antwort = client.post(
        f"{V}/akten/{akte_id}/ereignisse", json={"typ": "schriftverkehr", "datum": "2024-03-05"}
    )
    assert antwort.status_code == 422
    assert antwort.json()["detail"] == (
        "Ein Schriftverkehr wird mit seinem Text in der Chronik der Akte erfasst."
    )
    assert chronik(client, akte_id) == []


def test_uhrzeit_an_anderen_ereignissen(client: TestClient) -> None:
    akte_id = neue_akte(client)
    antwort = client.post(
        f"{V}/akten/{akte_id}/ereignisse",
        json={"typ": "anerkenntnis", "datum": "2024-03-05", "uhrzeit": "14:05"},
    )
    assert antwort.status_code == 201, antwort.text
    (eintrag,) = chronik(client, akte_id)
    assert (eintrag["typ"], eintrag["uhrzeit"], eintrag["text"]) == ("anerkenntnis", "14:05", None)
    assert eintrag["nicht_lesbar"] is False


def test_aendern(umgebung: Umgebung, client: TestClient) -> None:
    akte_id = neue_akte(client)
    ereignis_id = erfasse(client, akte_id)
    neu = {**BRIEF, "datum": "2024-03-06", "uhrzeit": None, "richtung": "ausgehend", "art": None}
    neu["text"] = "Antwort: Ich bestreite die Höhe."
    antwort = client.put(f"{V}/akten/{akte_id}/schriftverkehr/{ereignis_id}", json=neu)
    assert antwort.status_code == 204, antwort.text
    (eintrag,) = chronik(client, akte_id)
    assert eintrag["id"] == ereignis_id
    assert {k: eintrag[k] for k in neu} == neu


def test_audit_log_nennt_nur_feldnamen(umgebung: Umgebung, client: TestClient) -> None:
    """Ändern und Löschen stehen im Audit-Log, nur mit Feldnamen (E-55, E-57). Ein unveränderter
    Text behält sein Chiffrat."""
    akte_id = neue_akte(client)
    ereignis_id = erfasse(client, akte_id)
    vorher = zeile(umgebung, ereignis_id).text
    pfad = f"{V}/akten/{akte_id}/schriftverkehr/{ereignis_id}"
    assert client.put(pfad, json={**BRIEF, "uhrzeit": "10:00"}).status_code == 204
    assert zeile(umgebung, ereignis_id).text == vorher
    assert client.put(pfad, json={**BRIEF, "uhrzeit": "10:00", "text": "anders"}).status_code == 204
    assert zeile(umgebung, ereignis_id).text != vorher
    assert client.delete(f"{V}/akten/{akte_id}/ereignisse/{ereignis_id}").status_code == 204
    assert chronik(client, akte_id) == []
    eintraege = protokoll(umgebung, ereignis_id)
    assert [aktion for aktion, _ in eintraege] == ["anlegen", "aendern", "aendern", "loeschen"]
    assert eintraege[1][1] == ["uhrzeit"]
    assert eintraege[2][1] == ["text"]
    with umgebung.fabrik() as session:
        session.execute(text("SET CONSTRAINTS ALL IMMEDIATE"))
        werte = session.scalars(
            select(AuditEintrag).where(AuditEintrag.entitaet_id == uuid.UUID(ereignis_id))
        ).all()
    assert all("Mahnung" not in repr(vars(w)) for w in werte)


def test_nur_schriftverkehr_laesst_sich_aendern(client: TestClient) -> None:
    akte_id = neue_akte(client)
    anerkenntnis = client.post(
        f"{V}/akten/{akte_id}/ereignisse", json={"typ": "anerkenntnis", "datum": "2024-03-05"}
    ).json()["id"]
    antwort = client.put(f"{V}/akten/{akte_id}/schriftverkehr/{anerkenntnis}", json=BRIEF)
    assert antwort.status_code == 422
    assert antwort.json()["detail"] == (
        "Ändern lässt sich nur ein Schriftverkehr; andere Ereignisse werden gelöscht."
    )


def test_unbekannt(client: TestClient) -> None:
    akte_id = neue_akte(client)
    andere = neue_akte(client)
    fremd = erfasse(client, andere)
    unbekannt = str(uuid.UUID(int=7))
    assert client.put(f"{V}/akten/{akte_id}/schriftverkehr/{fremd}", json=BRIEF).status_code == 404
    assert client.post(f"{V}/akten/{unbekannt}/schriftverkehr", json=BRIEF).status_code == 404
    assert client.post(f"{V}/akten/{unbekannt}/chronik", json={}).status_code == 404


def test_irrtuemlich_geschlossene_akte_nimmt_nichts_an(client: TestClient) -> None:
    """E-46: Die Akte nimmt keinen Schriftverkehr mehr an; die Chronik bleibt lesbar."""
    akte_id = mit_hauptforderung(client)
    ereignis_id = erfasse(client, akte_id)
    assert client.post(f"{V}/akten/{akte_id}/irrtuemlich").status_code == 204
    antwort = client.post(f"{V}/akten/{akte_id}/schriftverkehr", json=BRIEF)
    assert antwort.status_code == 409
    pfad = f"{V}/akten/{akte_id}/schriftverkehr/{ereignis_id}"
    assert client.put(pfad, json={**BRIEF, "text": "neu"}).status_code == 409
    assert client.delete(f"{V}/akten/{akte_id}/ereignisse/{ereignis_id}").status_code == 409
    typen = [e["typ"] for e in chronik(client, akte_id)]
    assert "schriftverkehr" in typen
    assert "akte_irrtuemlich" in typen


def test_reihenfolge_nach_datum_und_uhrzeit(client: TestClient) -> None:
    """Ohne Uhrzeit zuerst, dann nach Uhrzeit; bei Gleichstand nach Erfassung."""
    akte_id = neue_akte(client)
    spaet = erfasse(client, akte_id, datum="2024-03-05", uhrzeit="17:00", text="spät")
    frueh = erfasse(client, akte_id, datum="2024-03-05", uhrzeit="08:00", text="früh")
    ohne = erfasse(client, akte_id, datum="2024-03-05", uhrzeit=None, text="ohne")
    vortag = erfasse(client, akte_id, datum="2024-03-04", uhrzeit="23:59", text="Vortag")
    assert [e["id"] for e in chronik(client, akte_id)] == [vortag, ohne, frueh, spaet]


def test_filter_nach_richtung(client: TestClient) -> None:
    akte_id = neue_akte(client)
    client.post(
        f"{V}/akten/{akte_id}/ereignisse", json={"typ": "anerkenntnis", "datum": "2024-01-02"}
    )
    # Verschiedene Uhrzeiten: In der Transaktion des Tests tragen alle denselben Zeitpunkt der
    # Erfassung, sonst entschiede die zufällige ID über die Reihenfolge.
    ein = erfasse(client, akte_id, richtung="eingehend", uhrzeit="09:00")
    aus = erfasse(client, akte_id, richtung="ausgehend", uhrzeit="10:00")
    intern = erfasse(client, akte_id, richtung="intern", uhrzeit="11:00")
    assert len(chronik(client, akte_id)) == 4
    assert [e["id"] for e in chronik(client, akte_id, richtungen=["eingehend"])] == [ein]
    gefiltert = chronik(client, akte_id, richtungen=["ausgehend", "intern"])
    assert [e["id"] for e in gefiltert] == [aus, intern]


def test_suche_im_text_und_in_der_art(client: TestClient) -> None:
    """Jedes Wort muss vorkommen, gleich in welcher Schreibung; andere Ereignisse haben keinen
    Text und passen zu keiner Suche."""
    akte_id = neue_akte(client)
    client.post(
        f"{V}/akten/{akte_id}/ereignisse", json={"typ": "anerkenntnis", "datum": "2024-01-02"}
    )
    mahnung = erfasse(client, akte_id, text="Mahnung mit Fristsetzung", art="Brief")
    telefonat = erfasse(client, akte_id, text="Ratenzahlung besprochen", art="Telefonat")

    def gefunden(suche: str) -> list[str]:
        return [e["id"] for e in chronik(client, akte_id, suche=suche)]

    assert gefunden("mahnung") == [mahnung]
    assert gefunden("TELEFONAT raten") == [telefonat]
    assert gefunden("mahnung telefonat") == []
    assert gefunden("   ") == [e["id"] for e in chronik(client, akte_id)]
    assert gefunden("Anerkenntnis") == []


def test_suchbegriffe_begrenzt(client: TestClient) -> None:
    akte_id = neue_akte(client)
    antwort = client.post(f"{V}/akten/{akte_id}/chronik", json={"suche": "x" * 201})
    assert antwort.status_code == 422


def test_chronik_nur_per_post(client: TestClient) -> None:
    """Die Suchbegriffe stehen im Rumpf, nie in der URL (E-62)."""
    akte_id = neue_akte(client)
    assert client.get(f"{V}/akten/{akte_id}/chronik", params={"suche": "x"}).status_code == 405


def test_nicht_lesbarer_text(umgebung: Umgebung, client: TestClient) -> None:
    """Ein beschädigter Text bricht die Chronik nicht ab; Ändern ersetzt ihn."""
    akte_id = neue_akte(client)
    ereignis_id = erfasse(client, akte_id)
    heil = erfasse(client, akte_id, text="unversehrt")
    with umgebung.fabrik() as session:
        roh = session.get_one(EreignisZeile, uuid.UUID(ereignis_id)).text
        assert roh is not None
        kaputt = roh[:-1] + bytes([roh[-1] ^ 1])
        session.execute(
            update(EreignisZeile)
            .where(EreignisZeile.id == uuid.UUID(ereignis_id))
            .values(text=kaputt)
        )
        session.commit()
    eintraege = {e["id"]: e for e in chronik(client, akte_id)}
    assert (eintraege[ereignis_id]["text"], eintraege[ereignis_id]["nicht_lesbar"]) == (None, True)
    assert eintraege[heil]["text"] == "unversehrt"
    assert chronik(client, akte_id, suche="unversehrt")[0]["id"] == heil
    pfad = f"{V}/akten/{akte_id}/schriftverkehr/{ereignis_id}"
    assert client.put(pfad, json={**BRIEF, "text": "ersetzt"}).status_code == 204
    eintraege = {e["id"]: e for e in chronik(client, akte_id)}
    assert (eintraege[ereignis_id]["text"], eintraege[ereignis_id]["nicht_lesbar"]) == (
        "ersetzt",
        False,
    )


def test_lesen_mit_lesefreigabe_schreiben_nicht(umgebung: Umgebung) -> None:
    client = umgebung.client
    zu_zweit(client, "haushalt_getrennt")
    akte_id = neue_akte(client)
    ereignis_id = erfasse(client, akte_id)
    assert gib_frei(client, akte_id, "lesen").status_code == 204
    als(client, GAST)
    assert chronik(client, akte_id)[0]["text"] == BRIEF["text"]
    nur_lesen = "Diese Akte ist nur zum Lesen freigegeben."
    for antwort in (
        client.post(f"{V}/akten/{akte_id}/schriftverkehr", json=BRIEF),
        client.put(f"{V}/akten/{akte_id}/schriftverkehr/{ereignis_id}", json=BRIEF),
        client.delete(f"{V}/akten/{akte_id}/ereignisse/{ereignis_id}"),
    ):
        assert antwort.status_code == 403
        assert antwort.json()["detail"] == nur_lesen


def test_ohne_freigabe_unsichtbar(umgebung: Umgebung) -> None:
    client = umgebung.client
    zu_zweit(client, "haushalt_getrennt")
    akte_id = neue_akte(client)
    ereignis_id = erfasse(client, akte_id)
    als(client, GAST)
    assert client.post(f"{V}/akten/{akte_id}/chronik", json={}).status_code == 404
    assert client.post(f"{V}/akten/{akte_id}/schriftverkehr", json=BRIEF).status_code == 404
    pfad = f"{V}/akten/{akte_id}/schriftverkehr/{ereignis_id}"
    assert client.put(pfad, json=BRIEF).status_code == 404


def test_bearbeiten_mit_freigabe(umgebung: Umgebung) -> None:
    """Der DEK gehört dem Haushalt: Was Jonas schreibt, liest Erika."""
    client = umgebung.client
    zu_zweit(client, "haushalt_getrennt")
    akte_id = neue_akte(client)
    assert gib_frei(client, akte_id, "bearbeiten").status_code == 204
    als(client, GAST)
    erfasse(client, akte_id, text="von Jonas")
    als(client, ANMELDENAME)
    assert chronik(client, akte_id)[0]["text"] == "von Jonas"


def test_beim_kern_angemeldet() -> None:
    """Der Schlüsselwechsel geht die Texte des Schriftverkehrs mit durch (E-62)."""
    assert "verbindlichkeiten.ereignis" in REGISTER.kennungen()
