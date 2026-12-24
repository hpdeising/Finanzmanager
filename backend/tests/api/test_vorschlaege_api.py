# SPDX-License-Identifier: AGPL-3.0-or-later
"""Vorschläge eines Sprachmodells (M9c, PR 6; Kap. 4.5, 11.1; E-64, S5).

Ein Werkzeug legt nur einen Vorschlag an; wirksam wird er erst, wenn die Person ihn in ihrer
Sitzung übernimmt, über dieselbe Logik wie das Erfassen. Scheitert das, bleibt er offen. Die
Tests rufen die Werkzeuge über den MCP-Server und übernehmen über die Schnittstelle. Alle Namen
und Texte sind erfunden.
"""

import json
import uuid
from collections.abc import Iterator
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import mcp_types as types
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import Engine, func, select, text, update
from sqlalchemy.orm import Session, sessionmaker

from app.api import erzeuge_app
from app.kern.audit import AuditEintrag
from app.kern.dokumente import Ablage
from app.kern.mcp.server import NICHT_GEFUNDEN, Verbindung
from app.kern.sicherheit import Benutzer
from app.kern.texte import stichprobe
from app.module.verbindlichkeiten.db import EreignisZeile, Vorschlag, WiedervorlageZeile
from app.module.verbindlichkeiten.db.texte import VORSCHLAG
from tests.anmeldung import ANMELDENAME, GUENSTIG, PASSWORT
from tests.api.test_rechte_api import GAST, GAST_PASSWORT, als, gib_frei, neue_akte, zu_zweit
from tests.api.test_schluesselwechsel_api import Umgebung, dek_des_clients, entferne, zu_dritt
from tests.kern.mcp.conftest import rufe, text_von

V = "/api/verbindlichkeiten"
ZAHLUNG = {"datum": "2025-03-01", "betrag": "25.00"}
SCHRIFTVERKEHR = {"datum": "2025-03-02", "richtung": "eingehend", "text": "Erfundener Brief."}
WIEDERVORLAGE = {
    "betreff": "Antwort prüfen",
    "kategorie": "wiedervorlage",
    "faellig_am": "2025-04-01",
    "notiz": "Erfundene Notiz.",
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
                yield Umgebung(testclient, fabrik, tmp_path)
        finally:
            transaktion.rollback()


@dataclass(frozen=True)
class Bestand:
    client: TestClient
    fabrik: sessionmaker[Session]
    akte_id: str
    glaeubiger_id: str


def zugang(umgebung: Umgebung, passwort: str = PASSWORT) -> Verbindung:
    """Zugang der angemeldeten Person freischalten und eine Verbindung öffnen."""
    antwort = umgebung.client.post("/api/zugang/sprachmodell", json={"passwort": passwort})
    assert antwort.status_code == 201, antwort.text
    verbindung = Verbindung.oeffne(umgebung.fabrik, antwort.json()["zugangstoken"])
    assert verbindung is not None
    return verbindung


@pytest.fixture
def zu_zweit_getrennt(umgebung: Umgebung) -> Bestand:
    """Erika und Jonas in ``haushalt_getrennt``; Erika hat eine Akte und ist angemeldet."""
    zu_zweit(umgebung.client, "haushalt_getrennt")
    akte_id = neue_akte(umgebung.client)
    glaeubiger_id = umgebung.client.get(f"{V}/akten/{akte_id}").json()["glaeubiger_id"]
    return Bestand(umgebung.client, umgebung.fabrik, akte_id, glaeubiger_id)


def schlage_vor(verbindung: Verbindung, werkzeug: str, **argumente: Any) -> str:
    ergebnis = rufe(verbindung, werkzeug, argumente)
    assert not ergebnis.is_error, text_von(ergebnis)
    daten = json.loads(text_von(ergebnis))["daten"]
    assert daten["status"] == "offen"
    assert "Vorschläge" in daten["hinweis"]
    return daten["vorschlag_id"]


def abgelehnt(verbindung: Verbindung, werkzeug: str, **argumente: Any) -> str:
    ergebnis: types.CallToolResult = rufe(verbindung, werkzeug, argumente)
    assert ergebnis.is_error
    return text_von(ergebnis)


def vorschlaege(client: TestClient) -> list[dict[str, Any]]:
    antwort = client.get(f"{V}/vorschlaege")
    assert antwort.status_code == 200, antwort.text
    return antwort.json()


def ereignisse(fabrik: sessionmaker[Session], akte_id: str, typ: str) -> int:
    with fabrik() as session:
        return (
            session.scalar(
                select(func.count())
                .select_from(EreignisZeile)
                .where(EreignisZeile.akte_id == uuid.UUID(akte_id), EreignisZeile.typ == typ)
            )
            or 0
        )


def audit(fabrik: sessionmaker[Session], vorschlag_id: str) -> list[tuple[str, str]]:
    with fabrik() as session:
        # Der Trigger des Audit-Logs ist zurückgestellt; im Test gibt es kein echtes Commit.
        session.execute(text("SET CONSTRAINTS ALL IMMEDIATE"))
        session.execute(text("SET CONSTRAINTS ALL DEFERRED"))
        zeilen = session.execute(
            select(AuditEintrag.zugang, AuditEintrag.aktion)
            .where(
                AuditEintrag.entitaet_typ == "vorschlag",
                AuditEintrag.entitaet_id == uuid.UUID(vorschlag_id),
            )
            .order_by(AuditEintrag.id)
        ).all()
    return [(str(z), str(a)) for z, a in zeilen]


# --- Ein Vorschlag ändert nichts (S5) -----------------------------------------------------------


def test_vorschlag_aendert_nichts_und_steht_in_der_liste(
    umgebung: Umgebung, zu_zweit_getrennt: Bestand
) -> None:
    b = zu_zweit_getrennt
    verbindung = zugang(umgebung)
    vorschlag_id = schlage_vor(verbindung, "vorschlag_zahlung", akte_id=b.akte_id, **ZAHLUNG)

    assert ereignisse(b.fabrik, b.akte_id, "zahlung") == 0
    assert vorschlaege(b.client) == [
        {
            "id": vorschlag_id,
            "art": "zahlung",
            "akte_id": b.akte_id,
            "glaeubiger_id": b.glaeubiger_id,
            "glaeubiger_name": "Muster Inkasso",
            "angelegt_am": vorschlaege(b.client)[0]["angelegt_am"],
            "inhalt": ZAHLUNG,
        }
    ]
    assert audit(b.fabrik, vorschlag_id) == [("sprachmodell", "anlegen")]
    # Der Inhalt steht verschlüsselt in der Datenbank, nicht als Klartext.
    with b.fabrik() as session:
        zeile = session.get_one(Vorschlag, uuid.UUID(vorschlag_id))
        assert b"25.00" not in zeile.inhalt


def test_uebernehmen_erfasst_die_zahlung(umgebung: Umgebung, zu_zweit_getrennt: Bestand) -> None:
    b = zu_zweit_getrennt
    vorschlag_id = schlage_vor(zugang(umgebung), "vorschlag_zahlung", akte_id=b.akte_id, **ZAHLUNG)

    antwort = b.client.post(f"{V}/vorschlaege/{vorschlag_id}/uebernehmen")

    assert antwort.status_code == 201, antwort.text
    assert ereignisse(b.fabrik, b.akte_id, "zahlung") == 1
    assert vorschlaege(b.client) == []
    assert audit(b.fabrik, vorschlag_id) == [("sprachmodell", "anlegen"), ("anmeldung", "aendern")]
    with b.fabrik() as session:
        zeile = session.get_one(Vorschlag, uuid.UUID(vorschlag_id))
        assert (zeile.status, zeile.entschieden_am is not None) == ("uebernommen", True)
    # Ein zweites Mal gibt es ihn nicht mehr.
    assert b.client.post(f"{V}/vorschlaege/{vorschlag_id}/uebernehmen").status_code == 404
    assert ereignisse(b.fabrik, b.akte_id, "zahlung") == 1


def test_uebernehmen_ereignis_mit_der_pruefung_des_erfassens(
    umgebung: Umgebung, zu_zweit_getrennt: Bestand
) -> None:
    b = zu_zweit_getrennt
    verbindung = zugang(umgebung)
    vorschlag_id = schlage_vor(
        verbindung, "vorschlag_ereignis", akte_id=b.akte_id, typ="anerkenntnis", datum="2025-02-01"
    )
    assert b.client.post(f"{V}/vorschlaege/{vorschlag_id}/uebernehmen").status_code == 201
    assert ereignisse(b.fabrik, b.akte_id, "anerkenntnis") == 1


def test_gescheiterte_uebernahme_bleibt_offen_mit_der_meldung(
    umgebung: Umgebung, zu_zweit_getrennt: Bestand
) -> None:
    """Ein Vertreter, den es nicht gibt: Das Erfassen lehnt ab, und nichts wird angelegt."""
    b = zu_zweit_getrennt
    vorschlag_id = schlage_vor(
        zugang(umgebung),
        "vorschlag_ereignis",
        akte_id=b.akte_id,
        typ="vertreterwechsel",
        datum="2025-02-01",
        vertreter_id=str(uuid.uuid4()),
    )

    antwort = b.client.post(f"{V}/vorschlaege/{vorschlag_id}/uebernehmen")

    assert antwort.status_code == 404
    assert antwort.json() == {"detail": "Nicht gefunden."}
    assert ereignisse(b.fabrik, b.akte_id, "vertreterwechsel") == 0
    assert [v["id"] for v in vorschlaege(b.client)] == [vorschlag_id]
    assert audit(b.fabrik, vorschlag_id) == [("sprachmodell", "anlegen")]


def test_gescheiterte_uebernahme_an_geschlossener_akte(
    umgebung: Umgebung, zu_zweit_getrennt: Bestand
) -> None:
    b = zu_zweit_getrennt
    verbindung = zugang(umgebung)
    vorschlag_id = schlage_vor(verbindung, "vorschlag_zahlung", akte_id=b.akte_id, **ZAHLUNG)
    erste = schlage_vor(verbindung, "vorschlag_zahlung", akte_id=b.akte_id, **ZAHLUNG)
    assert b.client.post(f"{V}/vorschlaege/{erste}/uebernehmen").status_code == 201
    assert b.client.post(f"{V}/akten/{b.akte_id}/irrtuemlich").status_code == 204

    antwort = b.client.post(f"{V}/vorschlaege/{vorschlag_id}/uebernehmen")

    assert antwort.status_code == 409, antwort.text
    assert [v["id"] for v in vorschlaege(b.client)] == [vorschlag_id]


def test_verwerfen(umgebung: Umgebung, zu_zweit_getrennt: Bestand) -> None:
    b = zu_zweit_getrennt
    vorschlag_id = schlage_vor(zugang(umgebung), "vorschlag_zahlung", akte_id=b.akte_id, **ZAHLUNG)

    assert b.client.post(f"{V}/vorschlaege/{vorschlag_id}/verwerfen").status_code == 204

    assert vorschlaege(b.client) == []
    assert ereignisse(b.fabrik, b.akte_id, "zahlung") == 0
    assert audit(b.fabrik, vorschlag_id) == [("sprachmodell", "anlegen"), ("anmeldung", "aendern")]
    assert b.client.post(f"{V}/vorschlaege/{vorschlag_id}/verwerfen").status_code == 404
    assert b.client.post(f"{V}/vorschlaege/{vorschlag_id}/uebernehmen").status_code == 404


def test_wiedervorlage_und_schriftverkehr_am_glaeubiger(
    umgebung: Umgebung, zu_zweit_getrennt: Bestand
) -> None:
    b = zu_zweit_getrennt
    verbindung = zugang(umgebung)
    wiedervorlage = schlage_vor(
        verbindung, "vorschlag_wiedervorlage", glaeubiger_id=b.glaeubiger_id, **WIEDERVORLAGE
    )
    brief = schlage_vor(
        verbindung, "vorschlag_schriftverkehr", glaeubiger_id=b.glaeubiger_id, **SCHRIFTVERKEHR
    )
    liste = vorschlaege(b.client)
    assert [(v["art"], v["akte_id"], v["glaeubiger_id"]) for v in liste] == [
        ("wiedervorlage", None, b.glaeubiger_id),
        ("schriftverkehr", None, b.glaeubiger_id),
    ]
    assert liste[0]["inhalt"] == {**WIEDERVORLAGE, "erledigt_am": None}

    for vorschlag_id in (wiedervorlage, brief):
        antwort = b.client.post(f"{V}/vorschlaege/{vorschlag_id}/uebernehmen")
        assert antwort.status_code == 201, antwort.text

    eintraege = b.client.get(f"{V}/glaeubiger/{b.glaeubiger_id}/wiedervorlagen").json()
    assert [(w["betreff"], w["notiz"]) for w in eintraege] == [
        (WIEDERVORLAGE["betreff"], WIEDERVORLAGE["notiz"])
    ]
    with b.fabrik() as session:
        assert (
            session.scalar(
                select(func.count())
                .select_from(EreignisZeile)
                .where(
                    EreignisZeile.glaeubiger_id == uuid.UUID(b.glaeubiger_id),
                    EreignisZeile.typ == "schriftverkehr",
                )
            )
            == 1
        )


def test_wiedervorlage_und_schriftverkehr_an_der_akte(
    umgebung: Umgebung, zu_zweit_getrennt: Bestand
) -> None:
    b = zu_zweit_getrennt
    verbindung = zugang(umgebung)
    for werkzeug, angaben in (
        ("vorschlag_wiedervorlage", WIEDERVORLAGE),
        ("vorschlag_schriftverkehr", SCHRIFTVERKEHR),
    ):
        vorschlag_id = schlage_vor(verbindung, werkzeug, akte_id=b.akte_id, **angaben)
        assert b.client.post(f"{V}/vorschlaege/{vorschlag_id}/uebernehmen").status_code == 201
    assert ereignisse(b.fabrik, b.akte_id, "schriftverkehr") == 1
    with b.fabrik() as session:
        assert (
            session.scalar(
                select(func.count())
                .select_from(WiedervorlageZeile)
                .where(WiedervorlageZeile.akte_id == uuid.UUID(b.akte_id))
            )
            == 1
        )


# --- Eingaben ------------------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("werkzeug", "argumente", "meldung"),
    [
        ("vorschlag_ereignis", {"typ": "zahlung", "datum": "2025-01-01"}, "nicht als Ereignis"),
        ("vorschlag_ereignis", {"typ": "akte_irrtuemlich", "datum": "2025-01-01"}, "nicht als"),
        ("vorschlag_ereignis", {"typ": "forderung_bestritten", "datum": "2025-01-01"}, "Umfang"),
        (
            "vorschlag_wiedervorlage",
            {**WIEDERVORLAGE, "glaeubiger_id": "GLAEUBIGER"},
            "Genau eines",
        ),
    ],
)
def test_ungueltige_vorschlaege(
    umgebung: Umgebung,
    zu_zweit_getrennt: Bestand,
    werkzeug: str,
    argumente: dict[str, Any],
    meldung: str,
) -> None:
    b = zu_zweit_getrennt
    if argumente.get("glaeubiger_id") == "GLAEUBIGER":
        argumente = {**argumente, "glaeubiger_id": b.glaeubiger_id}
    assert meldung in abgelehnt(zugang(umgebung), werkzeug, akte_id=b.akte_id, **argumente)
    assert vorschlaege(b.client) == []


def test_unbekannte_akte_und_unbekannter_glaeubiger(
    umgebung: Umgebung, zu_zweit_getrennt: Bestand
) -> None:
    verbindung = zugang(umgebung)
    fremd = str(uuid.uuid4())
    assert abgelehnt(verbindung, "vorschlag_zahlung", akte_id=fremd, **ZAHLUNG) == NICHT_GEFUNDEN
    assert (
        abgelehnt(verbindung, "vorschlag_schriftverkehr", glaeubiger_id=fremd, **SCHRIFTVERKEHR)
        == NICHT_GEFUNDEN
    )


# --- Rechte (Kap. 11.1) --------------------------------------------------------------------------


def erlaube_sprachmodelle(b: Bestand) -> None:
    """Ohne die Erlaubnis des Eigentümers gäbe es die Akte über MCP für Jonas nicht (E-66)."""
    antwort = b.client.put(f"{V}/akten/{b.akte_id}/sprachmodell", json={"andere": True})
    assert antwort.status_code == 204, antwort.text


def test_nur_wo_die_person_bearbeiten_darf(umgebung: Umgebung, zu_zweit_getrennt: Bestand) -> None:
    b = zu_zweit_getrennt
    assert gib_frei(b.client, b.akte_id, "lesen").status_code == 204
    erlaube_sprachmodelle(b)
    als(b.client, GAST)
    verbindung = zugang(umgebung, GAST_PASSWORT)

    meldung = abgelehnt(verbindung, "vorschlag_zahlung", akte_id=b.akte_id, **ZAHLUNG)

    assert meldung == "Diese Akte ist nur zum Lesen freigegeben."
    assert vorschlaege(b.client) == []


def test_sichtbar_nur_fuer_die_person_und_solange_sie_bearbeiten_darf(
    umgebung: Umgebung, zu_zweit_getrennt: Bestand
) -> None:
    b = zu_zweit_getrennt
    assert gib_frei(b.client, b.akte_id, "bearbeiten").status_code == 204
    erlaube_sprachmodelle(b)
    als(b.client, GAST)
    vorschlag_id = schlage_vor(
        zugang(umgebung, GAST_PASSWORT), "vorschlag_zahlung", akte_id=b.akte_id, **ZAHLUNG
    )
    assert [v["id"] for v in vorschlaege(b.client)] == [vorschlag_id]

    # Erika sieht den Vorschlag von Jonas nicht, auch nicht an ihrer eigenen Akte.
    als(b.client, ANMELDENAME)
    assert vorschlaege(b.client) == []
    assert b.client.post(f"{V}/vorschlaege/{vorschlag_id}/uebernehmen").status_code == 404
    assert b.client.post(f"{V}/vorschlaege/{vorschlag_id}/verwerfen").status_code == 404

    # Nur noch zum Lesen freigegeben: Jonas sieht ihn nicht mehr und kann ihn nicht übernehmen.
    assert gib_frei(b.client, b.akte_id, "lesen").status_code == 204
    als(b.client, GAST)
    assert vorschlaege(b.client) == []
    assert b.client.post(f"{V}/vorschlaege/{vorschlag_id}/uebernehmen").status_code == 404
    assert ereignisse(b.fabrik, b.akte_id, "zahlung") == 0


def test_ohne_anmeldung_keine_vorschlaege(umgebung: Umgebung) -> None:
    assert umgebung.client.get(f"{V}/vorschlaege").status_code == 401


# --- Texte (E-62): nicht lesbar, Schlüsselwechsel, Stichprobe ------------------------------------


def test_nicht_lesbar_nur_verwerfen(umgebung: Umgebung, zu_zweit_getrennt: Bestand) -> None:
    b = zu_zweit_getrennt
    vorschlag_id = schlage_vor(zugang(umgebung), "vorschlag_zahlung", akte_id=b.akte_id, **ZAHLUNG)
    with b.fabrik() as session:
        session.execute(
            update(Vorschlag)
            .where(Vorschlag.id == uuid.UUID(vorschlag_id))
            .values(inhalt=bytes(40))
        )
        session.commit()
    [eintrag] = vorschlaege(b.client)
    assert eintrag["inhalt"] is None
    antwort = b.client.post(f"{V}/vorschlaege/{vorschlag_id}/uebernehmen")
    assert antwort.status_code == 422
    assert "nur verworfen" in antwort.json()["detail"]
    assert b.client.post(f"{V}/vorschlaege/{vorschlag_id}/verwerfen").status_code == 204


def test_schluesselwechsel_und_stichprobe(umgebung: Umgebung) -> None:
    """Der Inhalt kommt mit dem neuen DEK und bleibt lesbar; die Stichprobe öffnet ihn
    (E-44, E-52, E-62)."""
    client = umgebung.client
    zu_dritt(umgebung)
    akte_id = neue_akte(client, "Muster Bank")
    vorschlag_id = schlage_vor(zugang(umgebung), "vorschlag_zahlung", akte_id=akte_id, **ZAHLUNG)
    with umgebung.fabrik() as session:
        vorher = session.get_one(Vorschlag, uuid.UUID(vorschlag_id)).inhalt
        haushalt_id = session.scalars(
            select(Benutzer.haushalt_id).where(Benutzer.anmeldename == ANMELDENAME)
        ).one()

    assert entferne(client, "jonas").status_code == 200
    assert client.get("/api/schluesselwechsel").json()["offene_texte"] >= 1
    assert client.post("/api/schluesselwechsel/abschnitt").json()["laeuft"] is False

    with umgebung.fabrik() as session:
        zeile = session.get_one(Vorschlag, uuid.UUID(vorschlag_id))
        assert zeile.schluesselversion == 2
        assert zeile.inhalt != vorher
    assert [v["inhalt"] for v in vorschlaege(client)] == [ZAHLUNG]

    dek = dek_des_clients(umgebung)
    with umgebung.fabrik() as session:
        verbindung = session.connection()
        assert stichprobe(verbindung, haushalt_id, lambda _: dek, tabellen=[VORSCHLAG]) == []
        session.execute(
            update(Vorschlag)
            .where(Vorschlag.id == uuid.UUID(vorschlag_id))
            .values(inhalt=bytes(40))
        )
        assert stichprobe(verbindung, haushalt_id, lambda _: dek, tabellen=[VORSCHLAG]) != []
