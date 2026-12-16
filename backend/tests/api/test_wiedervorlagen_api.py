# SPDX-License-Identifier: AGPL-3.0-or-later
"""Wiedervorlagen an Akte und Gläubiger über die Schnittstelle (Fachkonzept Kap. 4.5, 5.4, 10,
11.1; E-46, E-54, E-55, E-57, E-62).

Erfundene Personen: ``erika`` richtet den Haushalt ein und lädt ``jonas`` ein. Jeder Test läuft
in einer äußeren Transaktion, die am Ende zurückgerollt wird. Alle Namen und Texte sind
erfunden. Fälligkeiten stehen relativ zum heutigen Tag, weil der Stand an ihm hängt.
"""

import uuid
from collections.abc import Iterator
from datetime import timedelta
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
from app.kern.zeit import heute
from app.module.verbindlichkeiten.db import WiedervorlageZeile
from app.module.verbindlichkeiten.db.texte import WIEDERVORLAGE
from tests.anmeldung import ANMELDENAME, GUENSTIG, richte_ein
from tests.api.test_glaeubiger_eintraege_api import glaeubiger, glaeubiger_der_akte
from tests.api.test_rechte_api import GAST, als, gib_frei, neue_akte, zu_zweit
from tests.api.test_schriftverkehr_api import Umgebung, mit_hauptforderung

V = "/api/verbindlichkeiten"
NOTIZ = "Antwort auf das Schreiben vom März prüfen; erfundene Notiz."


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


def tag(tage: int) -> str:
    return (heute() + timedelta(days=tage)).isoformat()


def angaben(**werte: object) -> dict[str, object]:
    return {
        "betreff": "Antwort des Inkassos abwarten",
        "kategorie": "wiedervorlage",
        "faellig_am": tag(10),
        **werte,
    }


def an_akte(client: TestClient, akte_id: str, **werte: object) -> str:
    antwort = client.post(f"{V}/akten/{akte_id}/wiedervorlagen", json=angaben(**werte))
    assert antwort.status_code == 201, antwort.text
    return antwort.json()["id"]


def am_glaeubiger(client: TestClient, glaeubiger_id: str, **werte: object) -> str:
    antwort = client.post(f"{V}/glaeubiger/{glaeubiger_id}/wiedervorlagen", json=angaben(**werte))
    assert antwort.status_code == 201, antwort.text
    return antwort.json()["id"]


def liste(client: TestClient, pfad: str) -> Any:
    antwort = client.get(f"{pfad}/wiedervorlagen")
    assert antwort.status_code == 200, antwort.text
    return antwort.json()


def widget(client: TestClient, **abfrage: str) -> Any:
    antwort = client.get(f"{V}/dashboard/wiedervorlagen", params=abfrage)
    assert antwort.status_code == 200, antwort.text
    return antwort.json()


# --- An der Akte --------------------------------------------------------------------------------


def test_anlegen_und_lesen_an_der_akte(umgebung: Umgebung, client: TestClient) -> None:
    akte_id = neue_akte(client)
    wid = an_akte(client, akte_id, notiz=NOTIZ, kategorie="eigene_frist")
    antwort = client.get(f"{V}/akten/{akte_id}/wiedervorlagen")
    assert antwort.headers["Cache-Control"] == "no-store"
    [eintrag] = antwort.json()
    del eintrag["angelegt_am"]
    assert eintrag == {
        "id": wid,
        "betreff": "Antwort des Inkassos abwarten",
        "kategorie": "eigene_frist",
        "faellig_am": tag(10),
        "erledigt_am": None,
        "notiz": NOTIZ,
        "notiz_nicht_lesbar": False,
        "stand": "offen",
    }
    with umgebung.fabrik() as session:
        zeile = session.get_one(WiedervorlageZeile, uuid.UUID(wid))
        assert (str(zeile.akte_id), zeile.glaeubiger_id) == (akte_id, None)
        assert zeile.notiz is not None
        assert b"Schreiben" not in zeile.notiz
        assert zeile.schluesselversion == 1


@pytest.mark.parametrize(
    ("tage", "stand"),
    [(8, "offen"), (7, "bald"), (1, "bald"), (0, "heute"), (-1, "ueberfaellig")],
)
def test_stand_warnt_sieben_tage_vorher_und_am_tag(
    client: TestClient, tage: int, stand: str
) -> None:
    akte_id = neue_akte(client)
    an_akte(client, akte_id, faellig_am=tag(tage))
    assert [w["stand"] for w in liste(client, f"{V}/akten/{akte_id}")] == [stand]


def test_erledigen_statt_loeschen_und_reihenfolge(client: TestClient) -> None:
    akte_id = neue_akte(client)
    spaet = an_akte(client, akte_id, betreff="spät", faellig_am=tag(30))
    frueh = an_akte(client, akte_id, betreff="früh", faellig_am=tag(-3))
    erledigt = an_akte(client, akte_id, betreff="erledigt", faellig_am=tag(-10))
    pfad = f"{V}/akten/{akte_id}/wiedervorlagen/{erledigt}"
    neu = angaben(betreff="erledigt", faellig_am=tag(-10), erledigt_am=tag(-1))
    assert client.put(pfad, json=neu).status_code == 204
    eintraege = liste(client, f"{V}/akten/{akte_id}")
    assert [w["id"] for w in eintraege] == [frueh, spaet, erledigt]
    assert [w["stand"] for w in eintraege] == ["ueberfaellig", "offen", "erledigt"]
    assert eintraege[2]["erledigt_am"] == tag(-1)


def test_aendern_und_loeschen_mit_audit_log(umgebung: Umgebung, client: TestClient) -> None:
    akte_id = neue_akte(client)
    wid = an_akte(client, akte_id, notiz=NOTIZ)
    pfad = f"{V}/akten/{akte_id}/wiedervorlagen/{wid}"
    # Unveränderte Notiz: Das Chiffrat bleibt, das Audit-Log nennt nur den Betreff.
    assert client.put(pfad, json=angaben(betreff="Neuer Betreff", notiz=NOTIZ)).status_code == 204
    assert client.put(pfad, json=angaben(betreff="Neuer Betreff")).status_code == 204
    [eintrag] = liste(client, f"{V}/akten/{akte_id}")
    assert (eintrag["betreff"], eintrag["notiz"]) == ("Neuer Betreff", None)
    assert client.delete(pfad).status_code == 204
    assert liste(client, f"{V}/akten/{akte_id}") == []
    assert client.delete(pfad).status_code == 404
    with umgebung.fabrik() as session:
        session.execute(text("SET CONSTRAINTS ALL IMMEDIATE"))
        session.execute(text("SET CONSTRAINTS ALL DEFERRED"))
        eintraege = session.execute(
            select(AuditEintrag.aktion, AuditEintrag.felder)
            .where(
                AuditEintrag.entitaet_typ == "wiedervorlage",
                AuditEintrag.entitaet_id == uuid.UUID(wid),
            )
            .order_by(AuditEintrag.id)
        ).all()
    assert [tuple(e) for e in eintraege] == [
        ("anlegen", None),
        ("aendern", ["betreff"]),
        ("aendern", ["notiz", "schluesselversion"]),
        ("loeschen", None),
    ]
    assert "Inkasso" not in str(eintraege)


@pytest.mark.parametrize(
    "werte",
    [
        {"betreff": ""},
        {"betreff": "   "},
        {"betreff": "x" * 301},
        {"betreff": "zwei\nZeilen"},
        {"kategorie": "frist"},
        {"faellig_am": "morgen"},
        {"notiz": "x" * 20_001},
        {"unbekannt": 1},
    ],
    ids=[
        "leer",
        "nur-leerraum",
        "zu-lang",
        "zeilenumbruch",
        "kategorie",
        "datum",
        "notiz-zu-lang",
        "unbekanntes-feld",
    ],
)
def test_ungueltige_angaben(client: TestClient, werte: dict[str, object]) -> None:
    akte_id = neue_akte(client)
    antwort = client.post(f"{V}/akten/{akte_id}/wiedervorlagen", json=angaben(**werte))
    assert antwort.status_code == 422
    assert "x" * 50 not in antwort.text


def test_betreff_ohne_rand_und_300_zeichen(client: TestClient) -> None:
    akte_id = neue_akte(client)
    an_akte(client, akte_id, betreff="  " + "x" * 300 + "  ", notiz="   ")
    [eintrag] = liste(client, f"{V}/akten/{akte_id}")
    assert (eintrag["betreff"], eintrag["notiz"]) == ("x" * 300, None)


def test_unbekannt_an_der_akte(client: TestClient) -> None:
    akte_id = neue_akte(client)
    andere = neue_akte(client)
    fremd = an_akte(client, andere)
    unbekannt = str(uuid.UUID(int=7))
    assert client.get(f"{V}/akten/{unbekannt}/wiedervorlagen").status_code == 404
    assert client.post(f"{V}/akten/{unbekannt}/wiedervorlagen", json=angaben()).status_code == 404
    falsch = f"{V}/akten/{akte_id}/wiedervorlagen/{fremd}"
    assert client.put(falsch, json=angaben()).status_code == 404
    assert client.delete(falsch).status_code == 404
    # Über den Gläubiger ist eine Wiedervorlage der Akte nicht zu erreichen.
    glaeubiger_id = glaeubiger_der_akte(client, andere)
    ueber = f"{V}/glaeubiger/{glaeubiger_id}/wiedervorlagen/{fremd}"
    assert client.put(ueber, json=angaben()).status_code == 404
    assert client.delete(ueber).status_code == 404


def test_irrtuemlich_geschlossene_akte_nimmt_keine_an(client: TestClient) -> None:
    """E-46: keine neuen und keine geänderten Wiedervorlagen; lesbar bleiben sie."""
    akte_id = mit_hauptforderung(client)
    wid = an_akte(client, akte_id)
    assert client.post(f"{V}/akten/{akte_id}/irrtuemlich").status_code == 204
    assert client.post(f"{V}/akten/{akte_id}/wiedervorlagen", json=angaben()).status_code == 409
    pfad = f"{V}/akten/{akte_id}/wiedervorlagen/{wid}"
    assert client.put(pfad, json=angaben(erledigt_am=tag(0))).status_code == 409
    assert client.delete(pfad).status_code == 409
    assert [w["id"] for w in liste(client, f"{V}/akten/{akte_id}")] == [wid]
    assert widget(client) == []


def test_rechte_an_der_akte(umgebung: Umgebung) -> None:
    """Eine Wiedervorlage an der Akte folgt deren Rechten (E-54, E-57)."""
    client = umgebung.client
    zu_zweit(client, "haushalt_getrennt")
    akte_id = neue_akte(client)
    wid = an_akte(client, akte_id)
    pfad = f"{V}/akten/{akte_id}/wiedervorlagen"

    als(client, GAST)
    assert client.get(pfad).status_code == 404
    als(client, ANMELDENAME)
    assert gib_frei(client, akte_id, "lesen").status_code == 204

    als(client, GAST)
    assert [w["id"] for w in liste(client, f"{V}/akten/{akte_id}")] == [wid]
    assert client.post(pfad, json=angaben()).status_code == 403
    assert client.put(f"{pfad}/{wid}", json=angaben(erledigt_am=tag(0))).status_code == 403
    assert client.delete(f"{pfad}/{wid}").status_code == 403
    assert [w["id"] for w in widget(client)] == [wid]

    als(client, ANMELDENAME)
    assert gib_frei(client, akte_id, "bearbeiten").status_code == 204
    als(client, GAST)
    von_jonas = an_akte(client, akte_id)
    assert client.put(f"{pfad}/{wid}", json=angaben(erledigt_am=tag(0))).status_code == 204
    als(client, ANMELDENAME)
    assert [w["id"] for w in liste(client, f"{V}/akten/{akte_id}")] == [von_jonas, wid]


# --- Am Gläubiger -------------------------------------------------------------------------------


def test_am_glaeubiger_getrennt_von_den_akten(client: TestClient) -> None:
    """Eine Wiedervorlage hängt an der Akte oder am Gläubiger, nie an „irgendeiner“ Akte."""
    akte_id = neue_akte(client)
    glaeubiger_id = glaeubiger_der_akte(client, akte_id)
    an_der_akte = an_akte(client, akte_id)
    am = am_glaeubiger(client, glaeubiger_id, kategorie="frist_gegenseite", notiz=NOTIZ)
    assert [w["id"] for w in liste(client, f"{V}/akten/{akte_id}")] == [an_der_akte]
    [eintrag] = liste(client, f"{V}/glaeubiger/{glaeubiger_id}")
    assert (eintrag["id"], eintrag["kategorie"], eintrag["notiz"]) == (
        am,
        "frist_gegenseite",
        NOTIZ,
    )


def test_aendern_und_loeschen_am_glaeubiger(client: TestClient) -> None:
    glaeubiger_id = glaeubiger(client)
    anderer = glaeubiger(client, "Zweite Bank")
    wid = am_glaeubiger(client, glaeubiger_id)
    pfad = f"{V}/glaeubiger/{glaeubiger_id}/wiedervorlagen/{wid}"
    assert client.put(pfad, json=angaben(kategorie="kontrolle")).status_code == 204
    assert liste(client, f"{V}/glaeubiger/{glaeubiger_id}")[0]["kategorie"] == "kontrolle"
    falsch = f"{V}/glaeubiger/{anderer}/wiedervorlagen/{wid}"
    assert client.put(falsch, json=angaben()).status_code == 404
    assert client.delete(falsch).status_code == 404
    assert client.delete(pfad).status_code == 204
    assert liste(client, f"{V}/glaeubiger/{glaeubiger_id}") == []
    unbekannt = f"{V}/glaeubiger/{uuid.UUID(int=7)}/wiedervorlagen"
    assert client.get(unbekannt).status_code == 404
    assert client.post(unbekannt, json=angaben()).status_code == 404


def test_getrennt_sieht_nur_der_eigentuemer(umgebung: Umgebung) -> None:
    client = umgebung.client
    zu_zweit(client, "haushalt_getrennt")
    akte_id = neue_akte(client)
    glaeubiger_id = glaeubiger_der_akte(client, akte_id)
    von_erika = am_glaeubiger(client, glaeubiger_id)
    nur_erika = glaeubiger(client, "Nur Erika")
    assert gib_frei(client, akte_id, "lesen").status_code == 204

    als(client, GAST)
    # Den Gläubiger sieht Jonas über die freigegebene Akte, Erikas Wiedervorlage nicht.
    assert liste(client, f"{V}/glaeubiger/{glaeubiger_id}") == []
    pfad = f"{V}/glaeubiger/{glaeubiger_id}/wiedervorlagen/{von_erika}"
    assert client.put(pfad, json=angaben()).status_code == 404
    assert client.delete(pfad).status_code == 404
    assert client.get(f"{V}/glaeubiger/{nur_erika}/wiedervorlagen").status_code == 404
    von_jonas = am_glaeubiger(client, glaeubiger_id)
    assert [w["id"] for w in widget(client)] == [von_jonas]

    als(client, ANMELDENAME)
    assert [w["id"] for w in liste(client, f"{V}/glaeubiger/{glaeubiger_id}")] == [von_erika]
    assert [w["id"] for w in widget(client)] == [von_erika]


def test_gemeinsam_sehen_alle_solange_der_eigentuemer_aktiv_ist(umgebung: Umgebung) -> None:
    client = umgebung.client
    zu_zweit(client, "haushalt_gemeinsam")
    glaeubiger_id = glaeubiger(client)
    als(client, GAST)
    von_jonas = am_glaeubiger(client, glaeubiger_id)

    als(client, ANMELDENAME)
    pfad = f"{V}/glaeubiger/{glaeubiger_id}/wiedervorlagen/{von_jonas}"
    assert client.put(pfad, json=angaben(erledigt_am=tag(0))).status_code == 204
    with umgebung.fabrik() as session:
        session.execute(
            update(Benutzer)
            .where(Benutzer.anmeldename == GAST)
            .values(deaktiviert_am=text("now()"))
        )
        session.commit()
    assert liste(client, f"{V}/glaeubiger/{glaeubiger_id}") == []
    assert client.put(pfad, json=angaben()).status_code == 404


def test_notiz_im_haushalt_fuer_den_schluesselwechsel(
    umgebung: Umgebung, client: TestClient
) -> None:
    """Der Schlüsselwechsel findet die Notiz über den Haushalt der Zeile (E-52, E-62)."""
    wid = uuid.UUID(am_glaeubiger(client, glaeubiger(client), notiz=NOTIZ))
    with umgebung.fabrik() as session:
        haushalt_id = session.scalars(
            select(Benutzer.haushalt_id).where(Benutzer.anmeldename == ANMELDENAME)
        ).one()
        gefunden = session.scalars(
            select(WiedervorlageZeile.id).where(WIEDERVORLAGE.haushalt(haushalt_id))
        ).all()
        assert gefunden == [wid]


def test_notiz_nicht_lesbar(umgebung: Umgebung, client: TestClient) -> None:
    glaeubiger_id = glaeubiger(client)
    wid = am_glaeubiger(client, glaeubiger_id, notiz=NOTIZ)
    with umgebung.fabrik() as session:
        session.execute(
            update(WiedervorlageZeile)
            .where(WiedervorlageZeile.id == uuid.UUID(wid))
            .values(notiz=bytes(40))
        )
        session.commit()
    [eintrag] = liste(client, f"{V}/glaeubiger/{glaeubiger_id}")
    assert (eintrag["notiz"], eintrag["notiz_nicht_lesbar"]) == (None, True)
    # Ändern ersetzt die beschädigte Notiz.
    pfad = f"{V}/glaeubiger/{glaeubiger_id}/wiedervorlagen/{wid}"
    assert client.put(pfad, json=angaben(notiz="neu")).status_code == 204
    [eintrag] = liste(client, f"{V}/glaeubiger/{glaeubiger_id}")
    assert (eintrag["notiz"], eintrag["notiz_nicht_lesbar"]) == ("neu", False)


# --- Dashboard (Kap. 10) ------------------------------------------------------------------------


def test_widget_offene_ueberfaellige_oben_ohne_notiz(client: TestClient) -> None:
    akte_id = neue_akte(client)
    glaeubiger_id = glaeubiger_der_akte(client, akte_id)
    spaet = an_akte(client, akte_id, betreff="später", faellig_am=tag(20), notiz=NOTIZ)
    ueber = am_glaeubiger(client, glaeubiger_id, betreff="überfällig", faellig_am=tag(-2))
    erledigt = an_akte(client, akte_id, faellig_am=tag(-5))
    pfad = f"{V}/akten/{akte_id}/wiedervorlagen/{erledigt}"
    assert client.put(pfad, json=angaben(faellig_am=tag(-5), erledigt_am=tag(0))).status_code == 204
    zeilen = widget(client)
    assert zeilen == [
        {
            "id": ueber,
            "betreff": "überfällig",
            "kategorie": "wiedervorlage",
            "faellig_am": tag(-2),
            "stand": "ueberfaellig",
            "tage_bis": -2,
            "akte": None,
            "glaeubiger": {"id": glaeubiger_id, "name": "Muster Inkasso"},
        },
        {
            "id": spaet,
            "betreff": "später",
            "kategorie": "wiedervorlage",
            "faellig_am": tag(20),
            "stand": "offen",
            "tage_bis": 20,
            "akte": {"id": akte_id, "glaeubiger_name": "Muster Inkasso", "aktenzeichen": "AZ-7"},
            "glaeubiger": {"id": glaeubiger_id, "name": "Muster Inkasso"},
        },
    ]
    assert NOTIZ not in str(zeilen)
    # Zum Stichtag rechnet das Widget Stand und Tage neu.
    stichtag = (heute() + timedelta(days=15)).isoformat()
    assert [(w["stand"], w["tage_bis"]) for w in widget(client, stichtag=stichtag)] == [
        ("ueberfaellig", -17),
        ("bald", 5),
    ]


def test_widget_sieht_nur_sichtbare_akten(umgebung: Umgebung) -> None:
    client = umgebung.client
    zu_zweit(client, "haushalt_getrennt")
    an_akte(client, neue_akte(client))
    als(client, GAST)
    assert widget(client) == []


# --- Akte löschen (E-45, E-57) ------------------------------------------------------------------


def test_mit_der_akte_verschwinden_ihre_wiedervorlagen(
    umgebung: Umgebung, client: TestClient
) -> None:
    akte_id = neue_akte(client)
    an_akte(client, akte_id)
    an_akte(client, akte_id)
    loeschung = client.get(f"{V}/akten/{akte_id}").json()["loeschung"]
    assert (loeschung["wiedervorlagen"], loeschung["glaeubiger"]) == (2, True)
    assert client.delete(f"{V}/akten/{akte_id}").status_code == 204
    with umgebung.fabrik() as session:
        assert session.scalars(select(WiedervorlageZeile)).all() == []


def test_wiedervorlage_am_glaeubiger_haelt_ihn(client: TestClient) -> None:
    akte_id = neue_akte(client)
    glaeubiger_id = glaeubiger_der_akte(client, akte_id)
    am_glaeubiger(client, glaeubiger_id)
    loeschung = client.get(f"{V}/akten/{akte_id}").json()["loeschung"]
    assert (loeschung["wiedervorlagen"], loeschung["glaeubiger"]) == (0, False)
    assert client.delete(f"{V}/akten/{akte_id}").status_code == 204
    assert [g["id"] for g in client.get(f"{V}/glaeubiger").json()] == [glaeubiger_id]
