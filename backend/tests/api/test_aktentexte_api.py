# SPDX-License-Identifier: AGPL-3.0-or-later
"""Rechtsgrund, Notiz, Einschätzung und Tag der Eröffnung an der Akte über die Schnittstelle
(Fachkonzept Kap. 4.3, 4.5, 11.1; E-55, E-57, E-62, E-63).

Erfundene Personen: ``erika`` richtet den Haushalt ein und lädt ``jonas`` ein. Jeder Test läuft
in einer äußeren Transaktion, die am Ende zurückgerollt wird. Alle Texte sind erfunden.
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
from app.kern.zeit import heute
from app.module.verbindlichkeiten.db import Akte
from tests.anmeldung import ANMELDENAME, GUENSTIG, richte_ein
from tests.api.test_rechte_api import GAST, als, gib_frei, neue_akte, zu_zweit

V = "/api/verbindlichkeiten"
TEXTE = {
    "rechtsgrund": "Kaufvertrag über ein Testgerät vom 02.01.2023",
    "notiz": "Zeile eins\n\nZeile drei mit Schlusszeilen\n",
    "einschaetzung": "Forderung scheint mir überhöht.",
}
LEER: dict[str, object] = {
    "rechtsgrund": None,
    "notiz": None,
    "einschaetzung": None,
    "nicht_lesbar": [],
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


def pfad(akte_id: str) -> str:
    return f"{V}/akten/{akte_id}/texte"


def zeile(umgebung: Umgebung, akte_id: str) -> Akte:
    with umgebung.fabrik() as session:
        return session.get_one(Akte, uuid.UUID(akte_id))


def geaenderte_felder(umgebung: Umgebung, akte_id: str) -> list[list[str] | None]:
    """Felder der Änderungen an der Akte im Audit-Log.

    Die Trigger feuern erst beim COMMIT der äußeren Transaktion, die hier zurückgerollt wird;
    deshalb werden sie vorher ausgelöst (wie in ``test_audit_log_api``).
    """
    with umgebung.fabrik() as session:
        session.execute(text("SET CONSTRAINTS ALL IMMEDIATE"))
        session.execute(text("SET CONSTRAINTS ALL DEFERRED"))
        return list(
            session.scalars(
                select(AuditEintrag.felder)
                .where(
                    AuditEintrag.entitaet_typ == "akte",
                    AuditEintrag.entitaet_id == uuid.UUID(akte_id),
                    AuditEintrag.aktion == "aendern",
                )
                .order_by(AuditEintrag.id)
            )
        )


def test_tag_der_eroeffnung_ist_der_tag_der_anlage(client: TestClient) -> None:
    akte_id = neue_akte(client)
    assert client.get(f"{V}/akten/{akte_id}").json()["eroeffnet_am"] == heute().isoformat()


def test_neue_akte_ohne_texte(client: TestClient) -> None:
    antwort = client.get(pfad(neue_akte(client)))
    assert antwort.status_code == 200, antwort.text
    assert antwort.json() == LEER
    assert antwort.headers["Cache-Control"] == "no-store"


def test_schreiben_und_lesen(client: TestClient) -> None:
    akte_id = neue_akte(client)
    assert client.put(pfad(akte_id), json=TEXTE).status_code == 204
    assert client.get(pfad(akte_id)).json() == {**TEXTE, "nicht_lesbar": []}


def test_in_der_datenbank_nur_verschluesselt(umgebung: Umgebung, client: TestClient) -> None:
    akte_id = neue_akte(client)
    client.put(pfad(akte_id), json=TEXTE)
    akte = zeile(umgebung, akte_id)
    assert akte.schluesselversion == 1
    for spalte, klartext in TEXTE.items():
        inhalt = getattr(akte, spalte)
        assert isinstance(inhalt, bytes)
        assert klartext.split()[0].encode() not in inhalt


def test_leer_und_leerraum_heissen_keine_angabe(umgebung: Umgebung, client: TestClient) -> None:
    akte_id = neue_akte(client)
    client.put(pfad(akte_id), json=TEXTE)
    leer = {"rechtsgrund": "", "notiz": " \n\t ", "einschaetzung": None}
    assert client.put(pfad(akte_id), json=leer).status_code == 204
    assert client.get(pfad(akte_id)).json() == LEER
    akte = zeile(umgebung, akte_id)
    assert (akte.rechtsgrund, akte.notiz, akte.einschaetzung, akte.schluesselversion) == (
        None,
        None,
        None,
        None,
    )


def test_fehlende_felder_leeren(client: TestClient) -> None:
    """Die Eingabe ersetzt alle drei Texte."""
    akte_id = neue_akte(client)
    client.put(pfad(akte_id), json=TEXTE)
    assert client.put(pfad(akte_id), json={"notiz": "nur noch das"}).status_code == 204
    assert client.get(pfad(akte_id)).json() == {**LEER, "notiz": "nur noch das"}


@pytest.mark.parametrize(
    ("spalte", "laenge"), [("rechtsgrund", 1_000), ("notiz", 20_000), ("einschaetzung", 20_000)]
)
def test_laenge_bis_zur_grenze(client: TestClient, spalte: str, laenge: int) -> None:
    """Die Grenze zählt Zeichen; auch Zeichen mit 4 Byte in UTF-8 passen in die Spalte."""
    akte_id = neue_akte(client)
    text = "\N{GRINNING FACE}" * laenge
    assert client.put(pfad(akte_id), json={spalte: text}).status_code == 204
    assert client.get(pfad(akte_id)).json()[spalte] == text


@pytest.mark.parametrize(
    ("spalte", "laenge"), [("rechtsgrund", 1_000), ("notiz", 20_000), ("einschaetzung", 20_000)]
)
def test_laenge_ueber_der_grenze(client: TestClient, spalte: str, laenge: int) -> None:
    akte_id = neue_akte(client)
    antwort = client.put(pfad(akte_id), json={spalte: "Wort " * (laenge // 5) + "x"})
    assert antwort.status_code == 422
    assert "Wort" not in antwort.text
    assert client.get(pfad(akte_id)).json() == LEER


def test_unbekannte_felder_abgelehnt(client: TestClient) -> None:
    akte_id = neue_akte(client)
    assert client.put(pfad(akte_id), json={"bemerkung": "x"}).status_code == 422


def test_unbekannte_akte(client: TestClient) -> None:
    unbekannt = str(uuid.UUID(int=7))
    assert client.get(pfad(unbekannt)).status_code == 404
    assert client.put(pfad(unbekannt), json=TEXTE).status_code == 404


def test_audit_log_nennt_nur_geaenderte_felder(umgebung: Umgebung, client: TestClient) -> None:
    """Ein unveränderter Text behält sein Chiffrat (E-55: Feldnamen, nie Werte)."""
    akte_id = neue_akte(client)
    client.put(pfad(akte_id), json=TEXTE)
    vorher = zeile(umgebung, akte_id)
    client.put(pfad(akte_id), json={**TEXTE, "notiz": "Neue Notiz"})
    nachher = zeile(umgebung, akte_id)
    assert nachher.rechtsgrund == vorher.rechtsgrund
    assert nachher.einschaetzung == vorher.einschaetzung
    assert nachher.notiz != vorher.notiz
    felder = geaenderte_felder(umgebung, akte_id)
    assert felder[0] == ["einschaetzung", "notiz", "rechtsgrund", "schluesselversion"]
    assert felder[-1] == ["notiz"]
    client.put(pfad(akte_id), json={**TEXTE, "notiz": "Neue Notiz"})
    assert len(geaenderte_felder(umgebung, akte_id)) == len(felder)


def test_nicht_lesbarer_text(umgebung: Umgebung, client: TestClient) -> None:
    """Ein beschädigter Text bricht nichts ab; die anderen bleiben lesbar, Speichern ersetzt
    ihn (Kap. 11.1)."""
    akte_id = neue_akte(client)
    client.put(pfad(akte_id), json=TEXTE)
    with umgebung.fabrik() as session:
        roh = session.get_one(Akte, uuid.UUID(akte_id)).notiz
        assert roh is not None
        kaputt = roh[:-1] + bytes([roh[-1] ^ 1])
        session.execute(update(Akte).where(Akte.id == uuid.UUID(akte_id)).values(notiz=kaputt))
        session.commit()
    antwort = client.get(pfad(akte_id))
    assert antwort.status_code == 200
    assert antwort.json() == {**TEXTE, "notiz": None, "nicht_lesbar": ["notiz"]}
    assert client.get(f"{V}/akten/{akte_id}").status_code == 200
    assert client.put(pfad(akte_id), json={**TEXTE, "notiz": "neu"}).status_code == 204
    assert client.get(pfad(akte_id)).json() == {**TEXTE, "notiz": "neu", "nicht_lesbar": []}


def test_text_einer_anderen_akte_geht_nicht_auf(umgebung: Umgebung, client: TestClient) -> None:
    """Die Zusatzdaten nennen die Zeile; kopiert in eine andere Akte öffnet sich der Text nicht."""
    quelle, ziel = neue_akte(client), neue_akte(client)
    client.put(pfad(quelle), json=TEXTE)
    client.put(pfad(ziel), json={"rechtsgrund": "anderer Grund"})
    with umgebung.fabrik() as session:
        kopie = session.get_one(Akte, uuid.UUID(quelle)).rechtsgrund
        session.execute(update(Akte).where(Akte.id == uuid.UUID(ziel)).values(rechtsgrund=kopie))
        session.commit()
    assert client.get(pfad(ziel)).json()["nicht_lesbar"] == ["rechtsgrund"]


def test_lesen_mit_lesefreigabe_schreiben_nicht(umgebung: Umgebung) -> None:
    client = umgebung.client
    zu_zweit(client, "haushalt_getrennt")
    akte_id = neue_akte(client)
    client.put(pfad(akte_id), json=TEXTE)
    assert gib_frei(client, akte_id, "lesen").status_code == 204
    als(client, GAST)
    assert client.get(pfad(akte_id)).json() == {**TEXTE, "nicht_lesbar": []}
    antwort = client.put(pfad(akte_id), json={"notiz": "von Jonas"})
    assert antwort.status_code == 403
    assert antwort.json()["detail"] == "Diese Akte ist nur zum Lesen freigegeben."


def test_ohne_freigabe_unsichtbar(umgebung: Umgebung) -> None:
    client = umgebung.client
    zu_zweit(client, "haushalt_getrennt")
    akte_id = neue_akte(client)
    client.put(pfad(akte_id), json=TEXTE)
    als(client, GAST)
    assert client.get(pfad(akte_id)).status_code == 404
    assert client.put(pfad(akte_id), json=TEXTE).status_code == 404


def test_bearbeiten_mit_freigabe(umgebung: Umgebung) -> None:
    """Der DEK gehört dem Haushalt: Was Jonas schreibt, liest Erika."""
    client = umgebung.client
    zu_zweit(client, "haushalt_getrennt")
    akte_id = neue_akte(client)
    assert gib_frei(client, akte_id, "bearbeiten").status_code == 204
    als(client, GAST)
    assert client.put(pfad(akte_id), json={"einschaetzung": "von Jonas"}).status_code == 204
    als(client, ANMELDENAME)
    assert client.get(pfad(akte_id)).json()["einschaetzung"] == "von Jonas"


def test_auch_an_irrtuemlich_geschlossener_akte(client: TestClient) -> None:
    """E-46 sperrt Ereignisse, Zahlungen und Bestandteile, nicht die Texte des Nutzers."""
    akte_id = neue_akte(client)
    assert (
        client.post(
            f"{V}/akten/{akte_id}/bestandteile",
            json={"kennung": "hf", "art": "hauptforderung", "betrag": "10.00"},
        ).status_code
        == 201
    )
    assert client.post(f"{V}/akten/{akte_id}/irrtuemlich").status_code == 204
    assert client.put(pfad(akte_id), json=TEXTE).status_code == 204
    assert client.get(pfad(akte_id)).json() == {**TEXTE, "nicht_lesbar": []}
