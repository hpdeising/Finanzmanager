# SPDX-License-Identifier: AGPL-3.0-or-later
"""Kategorien, Regeln, Budgets und Monatsübersicht über die Schnittstelle (Fachkonzept Kap. 4.5,
11.1; E-68).

Alle Namen und Beträge sind erfunden.
"""

import logging
import uuid
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import Engine, func, select, text, update

from app.kern.audit import AuditEintrag
from app.kern.ledger import Buchung
from app.module.konten.db import Kategorie, Kategorieregel
from app.module.konten.kategorien import GRUNDAUSSTATTUNG
from tests.anmeldung import ANMELDENAME, richte_ein
from tests.api.test_konten_api import (
    K,
    neuer_umsatz,
    neues_konto,
    offene_umgebung,
    umsaetze,
)
from tests.api.test_rechte_api import GAST, als, zu_zweit
from tests.api.test_schluesselwechsel_api import Umgebung, entferne, zu_dritt


@pytest.fixture
def umgebung(app_engine: Engine, tmp_path: Path) -> Iterator[Umgebung]:
    with offene_umgebung(app_engine, tmp_path) as offen:
        yield offen


@pytest.fixture
def client(umgebung: Umgebung) -> TestClient:
    richte_ein(umgebung.client)
    return umgebung.client


def kategorien(client: TestClient) -> dict[str, Any]:
    antwort = client.get(f"{K}/kategorien")
    assert antwort.status_code == 200, antwort.text
    return {k["name"]: k for k in antwort.json()}


def neue_kategorie(client: TestClient, name: str, richtung: str = "ausgabe") -> str:
    antwort = client.post(f"{K}/kategorien", json={"name": name, "richtung": richtung})
    assert antwort.status_code == 201, antwort.text
    return antwort.json()["id"]


def setze(client: TestClient, umsatz_id: str, *teile: tuple[str, str]) -> Any:
    return client.put(
        f"{K}/umsaetze/{umsatz_id}/kategorien",
        json={"teile": [{"kategorie_id": k, "betrag": b} for k, b in teile]},
    )


def umsatz(client: TestClient, umsatz_id: str) -> Any:
    return next(u for u in umsaetze(client)["umsaetze"] if u["id"] == umsatz_id)


def neue_regel(client: TestClient, kategorie_id: str, suchtext: str, **werte: str) -> str:
    antwort = client.post(
        f"{K}/regeln", json={"kategorie_id": kategorie_id, "suchtext": suchtext, **werte}
    )
    assert antwort.status_code == 201, antwort.text
    return antwort.json()["id"]


def regeln(client: TestClient) -> list[Any]:
    return client.get(f"{K}/regeln").json()


def monat(client: TestClient, tag: str) -> Any:
    antwort = client.get(f"{K}/monat", params={"stichtag": tag})
    assert antwort.status_code == 200, antwort.text
    return antwort.json()


# --- Kategorien -------------------------------------------------------------------------------


def test_grundausstattung_mit_dem_ersten_konto(client: TestClient) -> None:
    assert kategorien(client) == {}
    neues_konto(client)
    liste = kategorien(client)
    assert set(liste) == {name for _, name in GRUNDAUSSTATTUNG}
    assert [k["richtung"] for k in liste.values()] == ["einnahme"] * 5 + ["ausgabe"] * 13
    neues_konto(client)  # kommt kein zweites Mal
    assert len(kategorien(client)) == len(GRUNDAUSSTATTUNG)


def test_kategorie_aendern_ausblenden_und_loeschen(client: TestClient) -> None:
    kategorie = neue_kategorie(client, "  Haustier  ")
    aenderung = client.put(
        f"{K}/kategorien/{kategorie}", json={"name": "Hund", "ausgeblendet": True}
    )
    assert aenderung.status_code == 204, aenderung.text
    assert kategorien(client)["Hund"] == {
        "id": kategorie,
        "name": "Hund",
        "nicht_lesbar": False,
        "richtung": "ausgabe",
        "ausgeblendet": True,
        "benutzt": False,
    }
    neue_regel(client, kategorie, "Futter")
    assert client.delete(f"{K}/kategorien/{kategorie}").status_code == 204
    assert kategorien(client) == {}
    assert regeln(client) == []


def test_name_nur_einmal_je_richtung(client: TestClient) -> None:
    neue_kategorie(client, "Haustier")
    doppelt = client.post(f"{K}/kategorien", json={"name": "haustier", "richtung": "ausgabe"})
    assert doppelt.status_code == 409
    neue_kategorie(client, "Haustier", "einnahme")


# --- Kategorien an Umsätzen -------------------------------------------------------------------


def test_zuordnen_aendert_keine_buchung(umgebung: Umgebung, client: TestClient) -> None:
    konto = neues_konto(client)
    ziel = neuer_umsatz(client, konto, "-30.00")
    liste = kategorien(client)
    with umgebung.fabrik() as session:
        vorher = session.scalar(select(func.count()).select_from(Buchung))
    assert setze(client, ziel, (liste["Wohnen"]["id"], "-30.00")).status_code == 204
    teile = [(liste["Kinder"]["id"], "-10.00"), (liste["Lebensmittel"]["id"], "-20.00")]
    assert setze(client, ziel, *teile).status_code == 204
    assert [(t["name"], t["betrag"]) for t in umsatz(client, ziel)["kategorien"]] == [
        ("Lebensmittel", "-20.00"),
        ("Kinder", "-10.00"),
    ]
    assert kategorien(client)["Kinder"]["benutzt"] is True
    assert client.delete(f"{K}/kategorien/{liste['Kinder']['id']}").status_code == 409
    with umgebung.fabrik() as session:
        assert session.scalar(select(func.count()).select_from(Buchung)) == vorher
    assert setze(client, ziel).status_code == 204
    assert umsatz(client, ziel)["kategorien"] == []


@pytest.mark.parametrize(
    ("teile", "teil_der_meldung"),
    [
        ([("Wohnen", "-29.99")], "ergeben nicht"),
        ([("Wohnen", "-40.00"), ("Kinder", "10.00")], "in die andere Richtung"),
        ([("Wohnen", "-30.00"), ("Kinder", "0.00")], "Ein Teil ist null"),
        ([("Wohnen", "-10.00"), ("Wohnen", "-20.00")], "steht doppelt"),
        ([("Erstattungen", "-30.00")], "Einnahme"),
    ],
)
def test_ungueltige_teile(
    client: TestClient, teile: list[tuple[str, str]], teil_der_meldung: str
) -> None:
    ziel = neuer_umsatz(client, neues_konto(client), "-30.00")
    liste = kategorien(client)
    antwort = setze(client, ziel, *((liste[name]["id"], betrag) for name, betrag in teile))
    assert antwort.status_code == 422, antwort.text
    assert teil_der_meldung in antwort.text
    assert umsatz(client, ziel)["kategorien"] == []


@pytest.mark.parametrize(
    ("betrag", "erwartet"),
    [("-30.00", ["-20.00", "-10.00"]), ("-31.00", []), ("30.00", [])],
)
def test_korrektur_nimmt_aufteilung_nur_bei_gleichem_betrag_mit(
    client: TestClient, betrag: str, erwartet: list[str]
) -> None:
    ziel = neuer_umsatz(client, neues_konto(client), "-30.00")
    liste = kategorien(client)
    setze(client, ziel, (liste["Kinder"]["id"], "-10.00"), (liste["Wohnen"]["id"], "-20.00"))
    neu = client.post(
        f"{K}/umsaetze/{ziel}/korrektur", json={"buchungstag": "2025-02-04", "betrag": betrag}
    ).json()["id"]
    assert [t["betrag"] for t in umsatz(client, neu)["kategorien"]] == erwartet


def test_korrektur_nimmt_einzige_kategorie_mit(client: TestClient) -> None:
    ziel = neuer_umsatz(client, neues_konto(client), "-30.00")
    setze(client, ziel, (kategorien(client)["Wohnen"]["id"], "-30.00"))
    neu = client.post(
        f"{K}/umsaetze/{ziel}/korrektur", json={"buchungstag": "2025-02-04", "betrag": "-31.00"}
    ).json()["id"]
    [teil] = umsatz(client, neu)["kategorien"]
    assert (teil["name"], teil["betrag"]) == ("Wohnen", "-31.00")


def test_stornierter_umsatz_bekommt_keine_kategorie(client: TestClient) -> None:
    ziel = neuer_umsatz(client, neues_konto(client), "-30.00")
    assert client.post(f"{K}/umsaetze/{ziel}/storno").status_code == 204
    wohnen = kategorien(client)["Wohnen"]["id"]
    assert setze(client, ziel, (wohnen, "-30.00")).status_code == 409


def test_filter_nach_kategorie(client: TestClient) -> None:
    konto = neues_konto(client)
    mit, ohne = neuer_umsatz(client, konto, "-1.00"), neuer_umsatz(client, konto, "-2.00")
    wohnen = kategorien(client)["Wohnen"]["id"]
    setze(client, mit, (wohnen, "-1.00"))
    assert [u["id"] for u in umsaetze(client, kategorie_id=wohnen)["umsaetze"]] == [mit]
    assert [u["id"] for u in umsaetze(client, ohne_kategorie=True)["umsaetze"]] == [ohne]


# --- Regeln -----------------------------------------------------------------------------------


def test_regel_schlaegt_vor_und_wirkt_erst_auf_wunsch(client: TestClient) -> None:
    konto = neues_konto(client)
    laden = neuer_umsatz(client, konto, "-12.00", gegenueber="MUSTERLADEN  Filiale 3")
    zurueck = neuer_umsatz(client, konto, "12.00", gegenueber="Musterladen")
    fest = neuer_umsatz(client, konto, "-9.00", gegenueber="Musterladen")
    liste = kategorien(client)
    setze(client, fest, (liste["Kinder"]["id"], "-9.00"))
    regel = neue_regel(client, liste["Lebensmittel"]["id"], "musterladen filiale")
    assert umsatz(client, laden)["vorschlag"]["name"] == "Lebensmittel"
    assert umsatz(client, laden)["kategorien"] == []
    # Eine Regel für Ausgaben passt nicht auf eine Einnahme.
    assert umsatz(client, zurueck)["vorschlag"] is None
    assert umsatz(client, fest)["vorschlag"] is None
    [daten] = regeln(client)
    assert (daten["id"], daten["treffer"], daten["sucht_in"]) == (regel, 1, "beides")
    assert client.post(f"{K}/regeln/anwendung", json={}).json() == {"zugeordnet": 1}
    assert [t["name"] for t in umsatz(client, laden)["kategorien"]] == ["Lebensmittel"]
    assert [t["name"] for t in umsatz(client, fest)["kategorien"]] == ["Kinder"]
    assert client.post(f"{K}/regeln/anwendung", json={}).json() == {"zugeordnet": 0}
    assert client.delete(f"{K}/regeln/{regel}").status_code == 204
    assert [t["name"] for t in umsatz(client, laden)["kategorien"]] == ["Lebensmittel"]


def test_erste_passende_regel_gilt(client: TestClient) -> None:
    ziel = neuer_umsatz(client, neues_konto(client), "-5.00", verwendungszweck="Miete Garage")
    liste = kategorien(client)
    miete = neue_regel(client, liste["Wohnen"]["id"], "miete")
    garage = neue_regel(client, liste["Auto, Bus und Bahn"]["id"], "garage")
    assert umsatz(client, ziel)["vorschlag"]["name"] == "Wohnen"
    ordnung = client.put(f"{K}/regeln/reihenfolge", json={"regel_ids": [garage, miete]})
    assert ordnung.status_code == 204
    assert umsatz(client, ziel)["vorschlag"]["name"] == "Auto, Bus und Bahn"
    assert [(r["id"], r["treffer"]) for r in regeln(client)] == [(garage, 1), (miete, 0)]
    nur_miete = client.post(f"{K}/regeln/anwendung", json={"regel_id": miete})
    assert nur_miete.json() == {"zugeordnet": 0}
    unvollstaendig = client.put(f"{K}/regeln/reihenfolge", json={"regel_ids": [miete]})
    assert unvollstaendig.status_code == 409


@pytest.mark.parametrize(
    ("sucht_in", "passt"), [("gegenueber", False), ("zweck", True), ("beides", True)]
)
def test_suchfeld_einer_regel(client: TestClient, sucht_in: str, *, passt: bool) -> None:
    ziel = neuer_umsatz(
        client, neues_konto(client), "-5.00", gegenueber="Erika", verwendungszweck="Miete"
    )
    neue_regel(client, kategorien(client)["Wohnen"]["id"], "MIETE", sucht_in=sucht_in)
    assert (umsatz(client, ziel)["vorschlag"] is not None) is passt


def test_ausgeblendete_kategorie_wird_nicht_vorgeschlagen(client: TestClient) -> None:
    ziel = neuer_umsatz(client, neues_konto(client), "-5.00", verwendungszweck="Miete")
    wohnen = kategorien(client)["Wohnen"]["id"]
    regel = neue_regel(client, wohnen, "miete")
    client.put(f"{K}/kategorien/{wohnen}", json={"name": "Wohnen", "ausgeblendet": True})
    assert umsatz(client, ziel)["vorschlag"] is None
    aenderung = client.put(
        f"{K}/regeln/{regel}",
        json={"kategorie_id": kategorien(client)["Kinder"]["id"], "suchtext": "miete"},
    )
    assert aenderung.status_code == 204
    assert umsatz(client, ziel)["vorschlag"]["name"] == "Kinder"


# --- Monatsübersicht und Budget ---------------------------------------------------------------


def test_monatsuebersicht_mit_vormonat_und_budget(client: TestClient) -> None:
    konto = neues_konto(client)
    liste = kategorien(client)
    wohnen, essen = liste["Wohnen"]["id"], liste["Lebensmittel"]["id"]
    for tag, betrag, *teile in (
        ("2025-01-31", "-500.00", (wohnen, "-500.00")),
        ("2025-02-01", "-520.00", (wohnen, "-520.00")),
        ("2025-02-28", "-100.00", (wohnen, "-40.00"), (essen, "-60.00")),
        ("2025-02-10", "-7.50"),
        ("2025-02-11", "2000.00"),
        ("2025-03-01", "-999.00", (wohnen, "-999.00")),
    ):
        ziel = neuer_umsatz(client, konto, betrag, buchungstag=tag)
        if teile:
            assert setze(client, ziel, *teile).status_code == 204
    budget = client.put(
        f"{K}/kategorien/{essen}/budget", json={"ab_monat": "2025-02-15", "monatsbetrag": "50.00"}
    )
    assert budget.status_code == 204, budget.text
    februar = monat(client, "2025-02-15")
    assert februar["monat"] == "2025-02-01"
    assert [
        (z["name"], z["richtung"], z["betrag"], z["vormonat"], z["budget"])
        for z in februar["zeilen"]
    ] == [
        (None, "einnahme", "2000.00", "0.00", None),
        (
            "Lebensmittel",
            "ausgabe",
            "60.00",
            "0.00",
            {"betrag": "50.00", "rest": "-10.00", "gilt_ab": "2025-02-01"},
        ),
        ("Wohnen", "ausgabe", "560.00", "500.00", None),
        (None, "ausgabe", "7.50", "0.00", None),
    ]
    assert (februar["einnahmen"], februar["ausgaben"]) == ("2000.00", "627.50")
    assert (februar["einnahmen_vormonat"], februar["ausgaben_vormonat"]) == ("0.00", "500.00")


def test_budget_gilt_ab_einem_monat(client: TestClient) -> None:
    kategorie = neue_kategorie(client, "Haustier")

    def setze_budget(ab_monat: str, betrag: str | None) -> int:
        eingabe = {"ab_monat": ab_monat, "monatsbetrag": betrag}
        return client.put(f"{K}/kategorien/{kategorie}/budget", json=eingabe).status_code

    def betrag(tag: str) -> str | None:
        return next((z["budget"]["betrag"] for z in monat(client, tag)["zeilen"]), None)

    assert setze_budget("2025-02-01", "50.00") == 204
    assert setze_budget("2025-04-01", "70.00") == 204
    assert setze_budget("2025-04-01", "80.00") == 204  # derselbe Monat: ersetzt
    assert setze_budget("2025-06-01", None) == 204
    tage = ["2025-01-01", "2025-02-01", "2025-03-31", "2025-04-01", "2025-05-31", "2025-06-01"]
    assert [betrag(tag) for tag in tage] == [None, "50.00", "50.00", "80.00", "80.00", None]
    assert setze_budget("2025-06-01", "0.00") == 422
    einnahme = neue_kategorie(client, "Verkauf", "einnahme")
    nur_ausgaben = client.put(
        f"{K}/kategorien/{einnahme}/budget",
        json={"ab_monat": "2025-06-01", "monatsbetrag": "5.00"},
    )
    assert nur_ausgaben.status_code == 422


# --- Rechte, Verschlüsselung, Schlüsselwechsel ------------------------------------------------


@pytest.mark.parametrize("betriebsart", ["haushalt_gemeinsam", "haushalt_getrennt"])
def test_kategorien_gehoeren_der_person(umgebung: Umgebung, betriebsart: str) -> None:
    client = umgebung.client
    zu_zweit(client, betriebsart)
    konto = neues_konto(client, sichtbar=True)
    ziel = neuer_umsatz(client, konto, "-5.00", verwendungszweck="Miete")
    wohnen = kategorien(client)["Wohnen"]["id"]
    regel = neue_regel(client, wohnen, "miete")
    als(client, GAST)
    assert kategorien(client) == {}
    assert regeln(client) == []
    assert monat(client, "2025-02-01")["zeilen"] == []
    assert umsatz(client, ziel)["vorschlag"] is None
    fremd = neue_kategorie(client, "Eigenes")
    assert setze(client, ziel, (fremd, "-5.00")).status_code == 403
    for anfrage in (
        client.put(f"{K}/kategorien/{wohnen}", json={"name": "X", "ausgeblendet": True}),
        client.delete(f"{K}/kategorien/{wohnen}"),
        client.delete(f"{K}/regeln/{regel}"),
        client.post(f"{K}/regeln", json={"kategorie_id": wohnen, "suchtext": "x"}),
        client.post(f"{K}/regeln/anwendung", json={"regel_id": regel}),
        client.put(
            f"{K}/kategorien/{wohnen}/budget",
            json={"ab_monat": "2025-02-01", "monatsbetrag": "5.00"},
        ),
    ):
        assert anfrage.status_code == 404, anfrage.text
    assert client.post(f"{K}/regeln/anwendung", json={}).json() == {"zugeordnet": 0}
    als(client, ANMELDENAME)
    assert setze(client, ziel, (fremd, "-5.00")).status_code == 404
    assert setze(client, ziel, (wohnen, "-5.00")).status_code == 204
    als(client, GAST)
    # Am mitgelesenen Umsatz steht auch der Name der Kategorie.
    assert [t["name"] for t in umsatz(client, ziel)["kategorien"]] == ["Wohnen"]


def test_namen_und_suchtexte_nur_verschluesselt(
    umgebung: Umgebung,
    client: TestClient,
    caplog: pytest.LogCaptureFixture,
) -> None:
    caplog.set_level(logging.DEBUG)
    kategorie = neue_kategorie(client, "Geheimhobby")
    neue_regel(client, kategorie, "Geheimladen")
    with umgebung.fabrik() as session:
        session.execute(text("SET CONSTRAINTS ALL IMMEDIATE"))  # schreibt das Audit-Log jetzt
        for tabelle in (Kategorie, Kategorieregel, AuditEintrag):
            inhalt = session.execute(select(tabelle.__table__)).all()
            assert inhalt
            assert "geheim" not in str(inhalt).casefold()
    assert "geheim" not in caplog.text.casefold()


def test_unlesbare_texte(umgebung: Umgebung, client: TestClient) -> None:
    neue_regel(client, neue_kategorie(client, "Haustier"), "Futter")
    with umgebung.fabrik() as session:
        session.execute(update(Kategorie).values(name=bytes(40)))
        session.execute(update(Kategorieregel).values(suchtext=bytes(40)))
        session.commit()
    [kategorie] = client.get(f"{K}/kategorien").json()
    [regel] = regeln(client)
    assert (kategorie["name"], kategorie["nicht_lesbar"]) == (None, True)
    assert (regel["suchtext"], regel["nicht_lesbar"], regel["treffer"]) == (None, True, 0)


def test_unbekannte_kategorie(client: TestClient) -> None:
    ziel = neuer_umsatz(client, neues_konto(client), "-5.00")
    assert setze(client, ziel, (str(uuid.uuid4()), "-5.00")).status_code == 404


def test_schluesselwechsel(umgebung: Umgebung) -> None:
    client = umgebung.client
    zu_dritt(umgebung)
    neue_regel(client, neue_kategorie(client, "Haustier"), "Futter")
    assert entferne(client, "jonas").status_code == 200
    assert client.post("/api/schluesselwechsel/abschnitt").json()["laeuft"] is False
    with umgebung.fabrik() as session:
        assert session.scalars(select(Kategorie.schluesselversion)).all() == [2]
        assert session.scalars(select(Kategorieregel.schluesselversion)).all() == [2]
    assert set(kategorien(client)) == {"Haustier"}
    assert [r["suchtext"] for r in regeln(client)] == ["Futter"]
