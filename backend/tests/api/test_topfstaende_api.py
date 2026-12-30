# SPDX-License-Identifier: AGPL-3.0-or-later
"""Töpfe, denen Entnahmen fehlen (Fachkonzept Kap. 5.10, 8; E-78): Ist „noch nicht zugeordnet“
negativ, gilt der Stand eines Topfs ohne Angabe als unvollständig. Alle Werte sind erfunden.
"""

from collections.abc import Iterator
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import Engine

from tests.anmeldung import richte_ein
from tests.api.test_konten_api import CSV_PROFIL, K, konten, konto, neues_konto, offene_umgebung
from tests.api.test_rechte_api import GAST, als, zu_zweit
from tests.api.test_schluesselwechsel_api import Umgebung
from tests.api.test_unterkonten_api import (
    anfrage,
    bank,
    lies_ein,
    namens,
    toepfe,
    topf_anlegen,
    vorschau,
)
from tests.module.konten.revolutdatei import Auszugsbau

SPAREN = "Revolut Erspartes"


@pytest.fixture
def umgebung(app_engine: Engine, tmp_path: Path) -> Iterator[Umgebung]:
    with offene_umgebung(app_engine, tmp_path) as offen:
        yield offen


@pytest.fixture
def client(umgebung: Umgebung) -> TestClient:
    richte_ein(umgebung.client)
    return umgebung.client


def mit_entnahme() -> Auszugsbau:
    """300 in Topf A, 200 in Topf B, danach 400 heraus, ohne dass die Bank den Topf nennt."""
    bau = Auszugsbau(Giro="1000.00").sparen("300.00", "Topf A").sparen("200.00", "Topf B")
    return bau.entnehmen("400.00")


def unklare(client: TestClient) -> dict[str, bool]:
    return {k["name"]: k["stand_unklar"] for k in konten(client) if k["topf"]}


def sparplan(plan: Any) -> Any:
    [gefunden] = [k for k in plan["konten"] if k["name"] == SPAREN]
    return gefunden["plan"]


def unklar_im_plan(plan: Any) -> dict[str, bool]:
    return {t["name"]: t["stand_unklar"] for t in sparplan(plan)["toepfe"]}


def gib_an(client: TestClient, **staende: str | None) -> None:
    pfad = f"{K}/bankkonten/{namens(client, SPAREN)['id']}/verteilung"
    angaben = [
        {"topf_id": namens(client, f"Topf {name}")["id"], "stand": stand}
        for name, stand in staende.items()
    ]
    antwort = client.put(pfad, json={"toepfe": angaben})
    assert antwort.status_code == 204, antwort.text


def nummern(plan: Any) -> dict[str, int]:
    return {t["name"]: t["nummer"] for t in sparplan(plan)["toepfe"]}


# --- Kontenliste --------------------------------------------------------------------------------


def test_negativer_rest_ohne_angaben_macht_alle_toepfe_unklar(client: TestClient) -> None:
    lies_ein(client, mit_entnahme().daten())
    sparen = namens(client, SPAREN)
    assert (sparen["stand"], bank(sparen)) == ("-400.00", "100.00")
    # Die berechneten Beträge bleiben, wie sie sind; nur gelten sie nicht als Stand.
    assert toepfe(client, sparen["id"]) == {"Topf A": "300.00", "Topf B": "200.00"}
    assert unklare(client) == {"Topf A": True, "Topf B": True}
    assert not any(k["stand_unklar"] for k in konten(client) if not k["topf"])
    # Summen rechnen mit dem Konto samt Töpfen.
    assert namens(client, "Revolut Giro")["summe"]["betrag"] == "1000.00"
    # Auch die Liquidität nennt die Töpfe als mögliche Bestände.
    alle = client.get("/api/liquiditaet/einstellung").json()["geldbestaende"]
    assert {b["bezeichnung"]: b["unklar"] for b in alle} == {
        "Revolut Giro": False,
        "Revolut Erspartes, mit allen Töpfen": False,
        "Revolut Erspartes: Topf A": True,
        "Revolut Erspartes: Topf B": True,
    }


def test_mit_angaben_fuer_alle_toepfe_ist_keiner_unklar(client: TestClient) -> None:
    lies_ein(client, mit_entnahme().daten())
    gib_an(client, A="60.00", B="40.00")
    sparen = namens(client, SPAREN)
    assert (sparen["stand"], bank(sparen)) == ("0.00", "100.00")
    assert unklare(client) == {"Topf A": False, "Topf B": False}
    # Auch wenn die Person zusammen zu viel angibt: Ihre Angaben gelten.
    gib_an(client, A="90.00")
    assert namens(client, SPAREN)["stand"] == "-30.00"
    assert unklare(client) == {"Topf A": False, "Topf B": False}


def test_mit_angaben_fuer_einen_teil_bleibt_der_rest_unklar(client: TestClient) -> None:
    lies_ein(client, mit_entnahme().daten())
    gib_an(client, A="60.00")
    assert namens(client, SPAREN)["stand"] == "-160.00"
    assert unklare(client) == {"Topf A": False, "Topf B": True}
    # Vergessen macht den Topf wieder unklar.
    gib_an(client, A=None)
    assert unklare(client) == {"Topf A": True, "Topf B": True}


@pytest.mark.parametrize(
    ("anfang", "rest"),
    [pytest.param("400.00", "0.00", id="null"), pytest.param("450.00", "50.00", id="positiv")],
)
def test_rest_null_oder_positiv_bleibt_wie_bisher(
    client: TestClient, anfang: str, rest: str
) -> None:
    bau = Auszugsbau(Giro="1000.00", Erspartes=anfang)
    bau.sparen("300.00", "Topf A").sparen("200.00", "Topf B").entnehmen("400.00")
    plan = vorschau(client, bau.daten())
    assert sparplan(plan)["nicht_zugeordnet"] == rest
    assert unklar_im_plan(plan) == {"Topf A": False, "Topf B": False}
    lies_ein(client, bau.daten())
    assert namens(client, SPAREN)["stand"] == rest
    assert unklare(client) == {"Topf A": False, "Topf B": False}


def test_geschlossener_topf_ist_nie_unklar(client: TestClient) -> None:
    """Schließen lässt er sich nur mit einem Stand von null, und angeben kann ihn dann niemand."""
    lies_ein(client, mit_entnahme().daten())
    leer = topf_anlegen(client, namens(client, SPAREN)["id"], "Topf C")
    assert unklare(client)["Topf C"]
    ist = konto(client, leer)
    angaben = {k: ist[k] for k in ("art", "name", "topf", "hauptkonto_id", "waehrung")}
    zu = client.put(f"{K}/bankkonten/{leer}", json=angaben | {"geschlossen_am": "2025-03-03"})
    assert zu.status_code == 204, zu.text
    assert unklare(client) == {"Topf A": True, "Topf B": True, "Topf C": False}


def test_wer_das_konto_nur_sieht_sieht_auch_dass_der_stand_unklar_ist(umgebung: Umgebung) -> None:
    client = umgebung.client
    zu_zweit(client, "haushalt_gemeinsam")
    lies_ein(client, mit_entnahme().daten())
    haupt = namens(client, "Revolut Giro")
    angaben = {k: haupt[k] for k in ("art", "name", "bekannter_stand", "bekannt_am")}
    antwort = client.put(f"{K}/bankkonten/{haupt['id']}", json=angaben | {"sichtbar": True})
    assert antwort.status_code == 204, antwort.text
    als(client, GAST)
    assert unklare(client) == {"Topf A": True, "Topf B": True}


# --- Vorschau und Einlesen ----------------------------------------------------------------------


def test_die_vorschau_nennt_die_staende_unklar(client: TestClient) -> None:
    plan = vorschau(client, mit_entnahme().daten())
    assert sparplan(plan)["nicht_zugeordnet"] == "-400.00"
    assert sparplan(plan)["stand_bekannt"] is True
    assert unklar_im_plan(plan) == {"Topf A": True, "Topf B": True}


def test_angabe_in_der_vorschau_wird_mit_dem_einlesen_gespeichert(client: TestClient) -> None:
    daten = mit_entnahme().daten()
    nummer = nummern(vorschau(client, daten))
    eine = [{"topf_nummer": nummer["Topf A"], "stand": "60.00"}]
    plan = vorschau(client, daten, topfstaende=eine)
    assert sparplan(plan)["nicht_zugeordnet"] == "-160.00"
    assert unklar_im_plan(plan) == {"Topf A": False, "Topf B": True}
    assert [(t["stand"], t["ohne_angabe"]) for t in sparplan(plan)["toepfe"]] == [
        ("60.00", "300.00"),
        ("200.00", None),
    ]
    assert konten(client) == []  # Die Vorschau speichert nichts.

    beide = [*eine, {"topf_nummer": nummer["Topf B"], "stand": "40.00"}]
    lies_ein(client, daten, topfstaende=beide)
    sparen = namens(client, SPAREN)
    assert (sparen["stand"], bank(sparen)) == ("0.00", "100.00")
    assert unklare(client) == {"Topf A": False, "Topf B": False}
    # Es ist dieselbe Angabe wie nach dem Einlesen: mit denselben Folgen.
    topf = namens(client, "Topf A")
    assert (topf["bekannt_am"], topf["bekannter_stand"], topf["anfangsbestand"]) == (
        "2025-03-02",
        "-240.00",
        "-240.00",
    )


def test_angabe_in_der_vorschau_fuer_einen_vorhandenen_topf(client: TestClient) -> None:
    lies_ein(client, mit_entnahme().daten())
    a, b = namens(client, "Topf A")["id"], namens(client, "Topf B")["id"]
    # Den Topf B nennt die zweite Datei nicht; angeben lässt er sich trotzdem.
    bau = Auszugsbau("2025-04-01", Giro="900.00", Erspartes="100.00").sparen("5.00", "Topf A")
    angaben = [{"topf_id": a, "stand": "65.00"}, {"topf_id": b, "stand": "30.00"}]
    lies_ein(client, bau.daten(), topfstaende=angaben)
    assert namens(client, SPAREN)["stand"] == "10.00"
    # Dieselbe Datei noch einmal, nur um einen Stand zu berichtigen.
    lies_ein(client, bau.daten(), topfstaende=[{"topf_id": b, "stand": "40.00"}])
    sparen = namens(client, SPAREN)
    assert toepfe(client, sparen["id"]) == {"Topf A": "65.00", "Topf B": "40.00"}
    assert (sparen["stand"], bank(sparen)) == ("0.00", "105.00")


def test_angabe_gilt_fuer_zusammengelegte_toepfe(client: TestClient) -> None:
    daten = mit_entnahme().daten()
    nummer = nummern(vorschau(client, daten))
    zusammen = {"nummer": nummer["Topf B"], "wahl": "zusammen", "mit": nummer["Topf A"]}
    lies_ein(
        client,
        daten,
        zusammen,
        topfstaende=[{"topf_nummer": nummer["Topf A"], "stand": "100.00"}],
    )
    assert toepfe(client, namens(client, SPAREN)["id"]) == {"Topf A": "100.00"}


def test_unpassende_angabe_in_der_vorschau(client: TestClient) -> None:
    daten = mit_entnahme().daten()
    nummer = nummern(vorschau(client, daten))
    fremd = topf_anlegen(client, neues_konto(client), "Anderswo")
    a = nummer["Topf A"]
    for entscheidungen, angabe in [
        ([], {"topf_nummer": 4711, "stand": "1.00"}),
        ([], {"topf_id": fremd, "stand": "1.00"}),
        ([], {"stand": "1.00"}),
        ([], {"topf_nummer": a, "stand": "1.005"}),
        ([{"nummer": a, "wahl": "auslassen"}], {"topf_nummer": a, "stand": "1.00"}),
    ]:
        inhalt = anfrage(daten, *entscheidungen, topfstaende=[angabe])
        antwort = client.post(f"{K}/auszuege/vorschau", json=inhalt)
        assert antwort.status_code == 422, antwort.text


# --- Spätere Dateien ----------------------------------------------------------------------------


def test_spaetere_datei_nach_einer_angabe(client: TestClient) -> None:
    lies_ein(client, mit_entnahme().daten())
    gib_an(client, A="60.00", B="40.00")
    # Wieder eine Entnahme ohne Topf, die aus beiden stammen kann, und ein neuer Topf.
    bau = Auszugsbau("2025-04-01", Giro="900.00", Erspartes="100.00")
    plan = vorschau(client, bau.entnehmen("30.00").daten())
    assert sparplan(plan)["nicht_zugeordnet"] == "-30.00"
    assert unklar_im_plan(plan) == {"Topf A": False, "Topf B": False}
    lies_ein(client, bau.sparen("5.00", "Topf C").daten())
    sparen = namens(client, SPAREN)
    # Was die Person angegeben hat, bleibt stehen; der negative Rest zeigt, dass etwas fehlt.
    assert toepfe(client, sparen["id"]) == {"Topf A": "60.00", "Topf B": "40.00", "Topf C": "5.00"}
    assert (sparen["stand"], bank(sparen)) == ("-30.00", "75.00")
    assert unklare(client) == {"Topf A": False, "Topf B": False, "Topf C": True}
    gib_an(client, A="30.00")
    assert namens(client, SPAREN)["stand"] == "0.00"
    assert unklare(client) == {"Topf A": False, "Topf B": False, "Topf C": False}


def test_ohne_kontostand_lassen_sich_keine_topfstaende_angeben(client: TestClient) -> None:
    """Eine Datei ohne Saldo in ein Konto ohne Stand: erst der Kontostand, dann die Töpfe."""
    profil = client.post("/api/import/csv-profile", json=CSV_PROFIL).json()["id"]
    konto_id = neues_konto(client, bekannter_stand=None, bekannt_am=None)
    topf = topf_anlegen(client, konto_id, "Topf")
    datei = b"Buchung;Betrag;Zweck;Name;IBAN\n01.02.2025;5,00;Test;Muster;\n"
    angaben: dict[str, Any] = {"konto_id": konto_id, "profil_id": profil}
    [ist] = vorschau(client, datei, **angaben)["konten"]
    assert ist["plan"]["stand_bekannt"] is False
    inhalt = anfrage(datei, topfstaende=[{"topf_id": topf, "stand": "1.00"}], **angaben)
    assert client.post(f"{K}/auszuege/vorschau", json=inhalt).status_code == 409


# --- Alle Töpfe angegeben, Rest trotzdem negativ --------------------------------------------------


def test_ueberzogenes_konto_mit_angaben_fuer_alle_toepfe(client: TestClient) -> None:
    """Hier fehlt keine Entnahme: Das Konto ist überzogen, der Topf leer."""
    konto_id = neues_konto(client, bekannter_stand="-50.00", bekannt_am="2026-01-31")
    topf = topf_anlegen(client, konto_id, "Topf")
    angabe = {"toepfe": [{"topf_id": topf, "stand": "0.00"}]}
    antwort = client.put(f"{K}/bankkonten/{konto_id}/verteilung", json=angabe)
    assert antwort.status_code == 204, antwort.text
    assert konto(client, konto_id)["stand"] == "-50.00"
    assert unklare(client) == {"Topf": False}


# --- Liquidität (Kap. 5.6 Nr. 11) -----------------------------------------------------------------

L = "/api/liquiditaet"


def waehle(client: TestClient, *namen: str) -> None:
    """Diese Geldbestände als Startbestand der Vorschau wählen."""
    alle = client.get(f"{L}/einstellung").json()["geldbestaende"]
    gewaehlt = [b["kennung"] for b in alle if b["bezeichnung"] in namen]
    assert len(gewaehlt) == len(namen)
    antwort = client.put(f"{L}/einstellung", json={"puffer": "0", "geldbestaende": gewaehlt})
    assert antwort.status_code == 204, antwort.text


def startbestand(client: TestClient) -> tuple[str, Any]:
    v = client.get(f"{L}/vorschau").json()
    widget = client.get(f"{L}/dashboard/stand").json()
    # Die Übersicht vermerkt es genau dann, wenn die Vorschau davor warnt.
    assert widget["startbestand_unklar"] is (v["startbestand_unklar"] is not None)
    return v["startbestand"], v["startbestand_unklar"]


@pytest.mark.parametrize(
    ("gewaehlt", "betrag", "unklar"),
    [
        (["Revolut Erspartes: Topf A"], "300.00", (["Revolut Erspartes: Topf A"], "300.00")),
        (
            ["Revolut Giro", "Revolut Erspartes: Topf A", "Revolut Erspartes: Topf B"],
            "1400.00",
            (["Revolut Erspartes: Topf A", "Revolut Erspartes: Topf B"], "500.00"),
        ),
        (["Revolut Giro"], "900.00", None),
        ([], "0.00", None),
    ],
    ids=["einer", "mehrere und ein Konto", "nicht gewählt", "gar nichts gewählt"],
)
def test_vorschau_warnt_vor_gewaehlten_unklaren_toepfen(
    client: TestClient, gewaehlt: list[str], betrag: str, unklar: tuple[list[str], str] | None
) -> None:
    lies_ein(client, mit_entnahme().daten())
    waehle(client, *gewaehlt)
    erwartet = None if unklar is None else {"namen": unklar[0], "betrag": unklar[1]}
    # Gerechnet wird wie bisher mit dem, was die Umsätze ergeben.
    assert startbestand(client) == (betrag, erwartet)
    zahlung = {"richtung": "ausgabe", "betrag": "10", "rhythmus": "monatlich"}
    zusatz = {**zahlung, "beginn": "2020-01-01"}
    mit = client.post(f"{L}/vorschau/was-waere-wenn", json=zusatz).json()
    assert (mit["startbestand"], mit["startbestand_unklar"]) == (betrag, erwartet)


def test_warnung_verschwindet_nach_der_angabe(client: TestClient) -> None:
    lies_ein(client, mit_entnahme().daten())
    waehle(client, "Revolut Erspartes: Topf A", "Revolut Erspartes: Topf B")
    gib_an(client, A="60.00")
    offen = {"namen": ["Revolut Erspartes: Topf B"], "betrag": "200.00"}
    assert startbestand(client) == ("260.00", offen)
    gib_an(client, B="40.00")
    assert startbestand(client) == ("100.00", None)


def test_vorschau_anderer_personen_warnt_nur_vor_dem_was_sie_gewaehlt_haben(
    umgebung: Umgebung,
) -> None:
    client = umgebung.client
    zu_zweit(client, "haushalt_gemeinsam")
    lies_ein(client, mit_entnahme().daten())
    waehle(client, "Revolut Erspartes: Topf A")
    als(client, GAST)
    assert startbestand(client) == ("0.00", None)
