# SPDX-License-Identifier: AGPL-3.0-or-later
"""Liquiditätsstände über die Schnittstelle (Fachkonzept Kap. 1.2, 4.5, 10, 11.1; E-54, E-55,
E-61, E-62).

Erfundene Personen: ``erika`` richtet den Haushalt ein und lädt ``jonas`` ein. Jeder Test läuft
in einer äußeren Transaktion, die am Ende zurückgerollt wird. Alle Werte und Texte sind
erfunden.
"""

import logging
import uuid
from collections.abc import Iterator
from decimal import Decimal
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import Engine, select, text, update
from sqlalchemy.orm import sessionmaker

from app.api import erzeuge_app
from app.kern.audit import AuditEintrag
from app.kern.dokumente import Ablage
from app.kern.sicherheit import Benutzer
from app.module.liquiditaet.db import Liquiditaetsstand
from app.module.liquiditaet.db.texte import STAND
from tests.anmeldung import ANMELDENAME, GUENSTIG, richte_ein
from tests.api.test_rechte_api import GAST, als, zu_zweit
from tests.api.test_schluesselwechsel_api import Umgebung, entferne, zu_dritt

L = "/api/liquiditaet"
NOTIZ = "Nebenjob endet im Frühjahr; erfundene Notiz Wolkenkuckucksheim."

LEERES_WIDGET = {"stand": None, "niedrigster": None, "startbestand_unklar": False}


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


@pytest.fixture
def client(umgebung: Umgebung) -> TestClient:
    richte_ein(umgebung.client)
    return umgebung.client


def angaben(**werte: object) -> dict[str, object]:
    return {"stichtag": "2026-11-30", "pfaendbares_einkommen": "350.25", **werte}


def lege_an(client: TestClient, **werte: object) -> str:
    antwort = client.post(f"{L}/staende", json=angaben(**werte))
    assert antwort.status_code == 201, antwort.text
    return antwort.json()["id"]


def liste(client: TestClient) -> Any:
    antwort = client.get(f"{L}/staende")
    assert antwort.status_code == 200, antwort.text
    return antwort.json()


def widget(client: TestClient) -> Any:
    antwort = client.get(f"{L}/dashboard/stand")
    assert antwort.status_code == 200, antwort.text
    return antwort.json()


def entferne_roh(umgebung: Umgebung, name: str) -> None:
    """Person als entfernt markieren, ohne Schlüsselwechsel; genügt für die Sichtbarkeit."""
    with umgebung.fabrik() as session:
        session.execute(
            update(Benutzer)
            .where(Benutzer.anmeldename == name)
            .values(deaktiviert_am=text("now()"))
        )
        session.commit()


def audit(umgebung: Umgebung, stand_id: str) -> list[tuple[Any, ...]]:
    with umgebung.fabrik() as session:
        session.execute(text("SET CONSTRAINTS ALL IMMEDIATE"))
        session.execute(text("SET CONSTRAINTS ALL DEFERRED"))
        return [
            tuple(zeile)
            for zeile in session.execute(
                select(AuditEintrag.aktion, AuditEintrag.felder)
                .where(
                    AuditEintrag.entitaet_typ == "liquiditaetsstand",
                    AuditEintrag.entitaet_id == uuid.UUID(stand_id),
                )
                .order_by(AuditEintrag.id)
            )
        ]


# --- Anlegen, Lesen, Ändern, Löschen ------------------------------------------------------------


def test_anlegen_und_lesen(umgebung: Umgebung, client: TestClient) -> None:
    stand_id = lege_an(client, einmalsumme="1200", quote_insolvenzplan="12.5", notiz=NOTIZ)
    antwort = client.get(f"{L}/staende")
    assert antwort.headers["Cache-Control"] == "no-store"
    [stand] = antwort.json()
    del stand["angelegt_am"]
    assert stand == {
        "id": stand_id,
        "stichtag": "2026-11-30",
        "pfaendbares_einkommen": "350.25",
        "einmalsumme": "1200.00",
        "quote_insolvenzplan": "12.5",
        "notiz": NOTIZ,
        "notiz_nicht_lesbar": False,
        "eigen": True,
    }
    with umgebung.fabrik() as session:
        zeile = session.get_one(Liquiditaetsstand, uuid.UUID(stand_id))
        assert zeile.pfaendbares_einkommen == Decimal("350.25")
        assert zeile.einmalsumme == Decimal(1200)
        assert zeile.quote_insolvenzplan == Decimal("12.5")
        assert zeile.notiz is not None
        assert b"Nebenjob" not in zeile.notiz
        assert zeile.schluesselversion == 1


def test_alle_felder_optional_ausser_stichtag(client: TestClient) -> None:
    """Es genügt ein Wertfeld oder eine Notiz; leere Felder bleiben leer (null)."""
    lege_an(client, stichtag="2026-01-31", pfaendbares_einkommen=None, notiz="nur Notiz")
    lege_an(client, stichtag="2026-02-28", pfaendbares_einkommen="0")
    lege_an(client, stichtag="2026-03-31", pfaendbares_einkommen=None, quote_insolvenzplan="0")
    lege_an(client, stichtag="2026-04-30", pfaendbares_einkommen=None, quote_insolvenzplan="100")
    lege_an(client, stichtag="2026-05-31", pfaendbares_einkommen=None, einmalsumme="0.0001")
    staende = liste(client)
    assert [s["stichtag"] for s in staende] == [
        "2026-05-31",
        "2026-04-30",
        "2026-03-31",
        "2026-02-28",
        "2026-01-31",
    ]
    assert [
        (s["pfaendbares_einkommen"], s["einmalsumme"], s["quote_insolvenzplan"], s["notiz"])
        for s in staende
    ] == [
        (None, "0.0001", None, None),
        (None, None, "100", None),
        (None, None, "0", None),
        ("0.00", None, None, None),
        (None, None, None, "nur Notiz"),
    ]


@pytest.mark.parametrize(
    "werte",
    [
        {"pfaendbares_einkommen": 350.25},
        {"pfaendbares_einkommen": 350},
        {"einmalsumme": 1200},
        {"quote_insolvenzplan": 12.5},
        {"quote_insolvenzplan": 12},
    ],
    ids=["einkommen-float", "einkommen-int", "einmalsumme-int", "quote-float", "quote-int"],
)
def test_betraege_nur_als_text(client: TestClient, werte: dict[str, object]) -> None:
    """Beträge und Quote stehen im JSON als Text, nie als Zahl (CLAUDE.md, Geld)."""
    antwort = client.post(f"{L}/staende", json=angaben(**werte))
    assert antwort.status_code == 422
    assert liste(client) == []


@pytest.mark.parametrize(
    "werte",
    [
        {"pfaendbares_einkommen": "-0.01"},
        {"einmalsumme": "-1"},
        {"pfaendbares_einkommen": "1.00001"},
        {"einmalsumme": "1000000000000000"},
        {"pfaendbares_einkommen": "1,50"},
        {"quote_insolvenzplan": "-0.1"},
        {"quote_insolvenzplan": "100.0001"},
        {"quote_insolvenzplan": "12.34567"},
        {"pfaendbares_einkommen": None},
        {"pfaendbares_einkommen": None, "notiz": "   \n "},
        {"notiz": "x" * 20_001},
        {"stichtag": None},
        {"stichtag": "morgen"},
        {"unbekannt": "1"},
    ],
    ids=[
        "einkommen-negativ",
        "einmalsumme-negativ",
        "fuenf-nachkommastellen",
        "zu-gross",
        "komma",
        "quote-negativ",
        "quote-ueber-100",
        "quote-fuenf-nachkommastellen",
        "nichts-angegeben",
        "notiz-nur-leerraum",
        "notiz-zu-lang",
        "ohne-stichtag",
        "stichtag-ungueltig",
        "unbekanntes-feld",
    ],
)
def test_ungueltige_angaben(client: TestClient, werte: dict[str, object]) -> None:
    antwort = client.post(f"{L}/staende", json=angaben(**werte))
    assert antwort.status_code == 422, antwort.text
    assert "x" * 50 not in antwort.text
    assert liste(client) == []


def test_notiz_mit_20000_zeichen_und_ohne_rand(client: TestClient) -> None:
    lege_an(client, notiz="ä" * 20_000)
    lege_an(client, stichtag="2026-12-31", notiz="  mit Rand \n")
    assert [s["notiz"] for s in liste(client)] == ["  mit Rand \n", "ä" * 20_000]


def test_aendern_und_loeschen_mit_audit_log(umgebung: Umgebung, client: TestClient) -> None:
    stand_id = lege_an(client, notiz=NOTIZ)
    pfad = f"{L}/staende/{stand_id}"
    # Unveränderte Notiz: Das Chiffrat bleibt, das Audit-Log nennt nur den geänderten Wert.
    geaendert = angaben(pfaendbares_einkommen="410.00", notiz=NOTIZ)
    assert client.put(pfad, json=geaendert).status_code == 204
    assert client.put(pfad, json=angaben(stichtag="2026-12-31", notiz=None)).status_code == 204
    [stand] = liste(client)
    assert (stand["stichtag"], stand["pfaendbares_einkommen"], stand["notiz"]) == (
        "2026-12-31",
        "350.25",
        None,
    )
    assert client.delete(pfad).status_code == 204
    assert liste(client) == []
    assert client.delete(pfad).status_code == 404
    assert client.put(pfad, json=angaben()).status_code == 404
    eintraege = audit(umgebung, stand_id)
    assert eintraege == [
        ("anlegen", None),
        ("aendern", ["pfaendbares_einkommen"]),
        ("aendern", ["notiz", "pfaendbares_einkommen", "schluesselversion", "stichtag"]),
        ("loeschen", None),
    ]


def test_unbekannter_stand(client: TestClient) -> None:
    pfad = f"{L}/staende/{uuid.uuid4()}"
    assert client.put(pfad, json=angaben()).status_code == 404
    assert client.delete(pfad).status_code == 404


# --- Eindeutiger Stichtag je Eigentümer ----------------------------------------------------------


def test_ein_stand_je_eigentuemer_und_stichtag(umgebung: Umgebung) -> None:
    client = umgebung.client
    zu_zweit(client, "haushalt_gemeinsam")
    erster = lege_an(client, notiz=NOTIZ)
    antwort = client.post(f"{L}/staende", json=angaben(notiz=NOTIZ))
    assert antwort.status_code == 409
    assert antwort.json() == {"detail": "Für diesen Stichtag gibt es schon einen Stand."}
    # Ändern auf einen belegten Stichtag scheitert ebenso.
    zweiter = lege_an(client, stichtag="2026-12-31")
    antwort = client.put(f"{L}/staende/{zweiter}", json=angaben(notiz=NOTIZ))
    assert antwort.status_code == 409
    assert NOTIZ not in antwort.text
    # Eine andere Person darf denselben Stichtag haben.
    als(client, GAST)
    von_jonas = lege_an(client)
    assert {s["id"] for s in liste(client)} == {erster, zweiter, von_jonas}


# --- Rechte (Kap. 11.1; E-54, E-61) -------------------------------------------------------------


def test_getrennt_sieht_nur_der_eigentuemer(umgebung: Umgebung) -> None:
    client = umgebung.client
    zu_zweit(client, "haushalt_getrennt")
    von_erika = lege_an(client, notiz=NOTIZ)

    als(client, GAST)
    assert liste(client) == []
    pfad = f"{L}/staende/{von_erika}"
    assert client.put(pfad, json=angaben()).status_code == 404
    assert client.delete(pfad).status_code == 404
    assert widget(client) == LEERES_WIDGET
    von_jonas = lege_an(client)
    assert [s["id"] for s in liste(client)] == [von_jonas]

    als(client, ANMELDENAME)
    assert [s["id"] for s in liste(client)] == [von_erika]


def test_gemeinsam_sehen_alle_aber_nur_der_eigentuemer_aendert(umgebung: Umgebung) -> None:
    client = umgebung.client
    zu_zweit(client, "haushalt_gemeinsam")
    als(client, GAST)
    von_jonas = lege_an(client, notiz=NOTIZ)

    als(client, ANMELDENAME)
    [stand] = liste(client)
    assert (stand["id"], stand["eigen"], stand["notiz"]) == (von_jonas, False, NOTIZ)
    pfad = f"{L}/staende/{von_jonas}"
    antwort = client.put(pfad, json=angaben(einmalsumme="1"))
    assert antwort.status_code == 403
    assert NOTIZ not in antwort.text
    assert client.delete(pfad).status_code == 403
    # Das Widget zeigt nur den jüngsten eigenen Stand.
    assert widget(client) == LEERES_WIDGET

    als(client, GAST)
    assert client.put(pfad, json=angaben(einmalsumme="1")).status_code == 204
    assert client.delete(pfad).status_code == 204


@pytest.mark.parametrize("betriebsart", ["haushalt_gemeinsam", "haushalt_getrennt"])
def test_staende_einer_entfernten_person_sieht_niemand(
    umgebung: Umgebung, betriebsart: str
) -> None:
    """Wie ihre Akten, Importläufe und Gläubiger (E-54, Entscheidung vom 14.12.2026)."""
    client = umgebung.client
    zu_zweit(client, betriebsart)
    als(client, GAST)
    von_jonas = lege_an(client, notiz=NOTIZ)
    als(client, ANMELDENAME)
    entferne_roh(umgebung, GAST)
    assert liste(client) == []
    pfad = f"{L}/staende/{von_jonas}"
    assert client.put(pfad, json=angaben()).status_code == 404
    assert client.delete(pfad).status_code == 404
    # Der eigene Stichtag ist davon nicht belegt.
    lege_an(client)


def test_einzel_sieht_die_eigenen(client: TestClient) -> None:
    stand_id = lege_an(client)
    assert [(s["id"], s["eigen"]) for s in liste(client)] == [(stand_id, True)]


def test_ohne_anmeldung_nichts(umgebung: Umgebung) -> None:
    client = umgebung.client
    richte_ein(client)
    lege_an(client)
    client.cookies.clear()
    assert client.get(f"{L}/staende").status_code == 401
    assert client.get(f"{L}/dashboard/stand").status_code == 401


# --- Dashboard (Kap. 10) ------------------------------------------------------------------------


def test_widget_ist_angemeldet(client: TestClient) -> None:
    widgets = {w["kennung"]: w for w in client.get("/api/dashboard").json()}
    assert widgets["liquiditaet.stand"]["pfad"] == f"{L}/dashboard/stand"


def test_widget_juengster_eigener_stand_ohne_notiz(umgebung: Umgebung) -> None:
    client = umgebung.client
    zu_zweit(client, "haushalt_gemeinsam")
    assert widget(client) == LEERES_WIDGET
    lege_an(client, stichtag="2026-10-31", einmalsumme="100")
    lege_an(
        client,
        stichtag="2026-11-30",
        einmalsumme="200",
        quote_insolvenzplan="7.25",
        notiz=NOTIZ,
    )
    als(client, GAST)
    lege_an(client, stichtag="2026-12-31", einmalsumme="999")
    als(client, ANMELDENAME)
    antwort = client.get(f"{L}/dashboard/stand")
    assert NOTIZ not in antwort.text
    assert antwort.json() == {
        "stand": {
            "stichtag": "2026-11-30",
            "pfaendbares_einkommen": "350.25",
            "einmalsumme": "200.00",
            "quote_insolvenzplan": "7.25",
        },
        "niedrigster": None,
        "startbestand_unklar": False,
    }


# --- Verschlüsselte Notiz (E-62) ----------------------------------------------------------------


def test_notiz_nie_im_klartext(
    umgebung: Umgebung, client: TestClient, caplog: pytest.LogCaptureFixture
) -> None:
    """Weder in der Datenbank noch im Protokoll, in einer Fehlermeldung oder im Audit-Log."""
    caplog.set_level(logging.DEBUG)
    stand_id = lege_an(client, notiz=NOTIZ)
    # Fehlermeldungen: ungültige Angaben, belegter Stichtag, unbekannter Stand.
    for antwort in (
        client.post(f"{L}/staende", json=angaben(einmalsumme="-1", notiz=NOTIZ)),
        client.post(f"{L}/staende", json=angaben(notiz=NOTIZ)),
        client.put(f"{L}/staende/{uuid.uuid4()}", json=angaben(notiz=NOTIZ)),
    ):
        assert antwort.status_code >= 400
        assert "Wolkenkuckucksheim" not in antwort.text
    assert client.put(f"{L}/staende/{stand_id}", json=angaben(notiz=NOTIZ + "!")).status_code == 204
    with umgebung.fabrik() as session:
        session.execute(text("SET CONSTRAINTS ALL IMMEDIATE"))
        zeile = session.execute(
            text("SELECT row_to_json(s)::text FROM liquiditaetsstand AS s WHERE s.id = :i"),
            {"i": uuid.UUID(stand_id)},
        ).scalar_one()
        roh = session.execute(
            text("SELECT notiz FROM liquiditaetsstand WHERE id = :i"), {"i": uuid.UUID(stand_id)}
        ).scalar_one()
        protokoll = session.execute(
            text(
                "SELECT coalesce(string_agg(row_to_json(a)::text, ''), '') FROM audit_log AS a"
                " WHERE a.entitaet_typ = 'liquiditaetsstand'"
            )
        ).scalar_one()
    assert "Wolkenkuckucksheim" not in zeile
    assert b"Wolkenkuckucksheim" not in bytes(roh)
    assert protokoll
    assert "Wolkenkuckucksheim" not in protokoll
    assert "Wolkenkuckucksheim" not in caplog.text


def test_notiz_nicht_lesbar(umgebung: Umgebung, client: TestClient) -> None:
    stand_id = lege_an(client, notiz=NOTIZ)
    with umgebung.fabrik() as session:
        session.execute(
            update(Liquiditaetsstand)
            .where(Liquiditaetsstand.id == uuid.UUID(stand_id))
            .values(notiz=bytes(40))
        )
        session.commit()
    [stand] = liste(client)
    assert (stand["notiz"], stand["notiz_nicht_lesbar"]) == (None, True)
    # Ändern ersetzt die beschädigte Notiz.
    assert client.put(f"{L}/staende/{stand_id}", json=angaben(notiz="neu")).status_code == 204
    [stand] = liste(client)
    assert (stand["notiz"], stand["notiz_nicht_lesbar"]) == ("neu", False)


def test_notiz_im_haushalt_fuer_den_schluesselwechsel(
    umgebung: Umgebung, client: TestClient
) -> None:
    """Der Schlüsselwechsel findet die Notiz über den Haushalt der Zeile (E-52, E-62)."""
    stand_id = uuid.UUID(lege_an(client, notiz=NOTIZ))
    with umgebung.fabrik() as session:
        haushalt_id = session.scalars(
            select(Benutzer.haushalt_id).where(Benutzer.anmeldename == ANMELDENAME)
        ).one()
        gefunden = session.scalars(
            select(Liquiditaetsstand.id).where(STAND.haushalt(haushalt_id))
        ).all()
        assert gefunden == [stand_id]
        assert (
            session.scalars(select(Liquiditaetsstand.id).where(STAND.haushalt(uuid.uuid4()))).all()
            == []
        )


def test_schluesselwechsel_verschluesselt_die_notiz_neu(umgebung: Umgebung) -> None:
    """Die Notiz kommt mit dem neuen DEK und bleibt lesbar (E-52, E-62)."""
    client = umgebung.client
    zu_dritt(umgebung)
    stand_id = lege_an(client, notiz=NOTIZ)
    with umgebung.fabrik() as session:
        vorher = session.get_one(Liquiditaetsstand, uuid.UUID(stand_id)).notiz
    assert entferne(client, "jonas").status_code == 200
    assert client.get("/api/schluesselwechsel").json()["offene_texte"] >= 1
    assert client.post("/api/schluesselwechsel/abschnitt").json()["laeuft"] is False
    with umgebung.fabrik() as session:
        zeile = session.get_one(Liquiditaetsstand, uuid.UUID(stand_id))
        assert zeile.schluesselversion == 2
        assert zeile.notiz != vorher
    assert [s["notiz"] for s in liste(client)] == [NOTIZ]
