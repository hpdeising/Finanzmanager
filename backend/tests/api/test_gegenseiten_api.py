# SPDX-License-Identifier: AGPL-3.0-or-later
"""Eigene Konten, die nur als Gegenseite vorkommen, über die Schnittstelle (Fachkonzept Kap. 5.10,
8, 11.1, 12; E-80). Alle Namen, Texte und Beträge sind erfunden.
"""

import logging
import time
import uuid
from collections.abc import Iterator
from datetime import timedelta
from decimal import Decimal
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import Engine, func, select, text

from app.kern.import_ import Kontokennung
from app.module.konten.auszug.datei import HOECHSTENS_ZEILEN, Gegenkonto
from app.module.konten.db import EigenerName, Gegenseite, GegenseiteVorher, Kontotyp
from tests.anmeldung import ANMELDENAME, richte_ein
from tests.api.test_austausch_api import neue_akte
from tests.api.test_kategorien_api import kategorien, monat, setze
from tests.api.test_konten_api import (
    IBAN,
    K,
    haushaltssalden,
    konten,
    konto,
    kontoangaben,
    neuer_umsatz,
    neues_konto,
    offene_umgebung,
    umsaetze,
)
from tests.api.test_rechte_api import GAST, als, zu_zweit
from tests.api.test_schluesselwechsel_api import Umgebung, entferne
from tests.api.test_unterkonten_api import (
    ZWEITE_IBAN,
    anfrage,
    frei_eingelesen,
    lies_ein,
    namens,
    vorschau,
)
from tests.api.test_verknuepfung_api import (
    loese,
    offene,
    verbinde,
    verknuepfe,
    zahlungen,
)
from tests.kern.import_.test_camt053 import auszug, eintrag
from tests.module.konten.revolutdatei import Auszugsbau

G = f"{K}/gegenseiten"
ANLAGE = "Auf Anlagekonto"


@pytest.fixture
def umgebung(app_engine: Engine, tmp_path: Path) -> Iterator[Umgebung]:
    with offene_umgebung(app_engine, tmp_path) as offen:
        yield offen


@pytest.fixture
def client(umgebung: Umgebung) -> TestClient:
    richte_ein(umgebung.client)
    return umgebung.client


def uebersicht(client: TestClient) -> Any:
    antwort = client.get(G)
    assert antwort.status_code == 200, antwort.text
    assert antwort.headers["cache-control"] == "no-store"
    return antwort.json()


def vorschlag(client: TestClient, name: str) -> Any:
    [gefunden] = [v for v in uebersicht(client)["vorschlaege"] if v["name"] == name]
    return gefunden


def nenne(client: TestClient, name: str) -> str:
    """Einen eigenen Namen angeben; liefert seine ID."""
    antwort = client.post(f"{G}/namen", json={"name": name})
    assert antwort.status_code == 201, antwort.text
    return antwort.json()["id"]


def neu(v: Any, **werte: Any) -> dict[str, Any]:
    """Die Vorbelegung, wie die Oberfläche sie schickt."""
    angaben = {"name": v["name"], "art": v["art"], "waehrung": v["waehrung"] or "EUR"}
    if v["hauptkonto_id"]:
        angaben["hauptkonto_id"] = v["hauptkonto_id"]
    return {"kennung": v["kennung"], "antwort": "konto", "neu": angaben | werte}


def beantworte(client: TestClient, eingabe: dict[str, Any]) -> Any:
    antwort = client.post(G, json=eingabe)
    assert antwort.status_code == 201, antwort.text
    return antwort.json()


def nimm_zurueck(client: TestClient, gegenseite_id: str) -> Any:
    antwort = client.post(f"{G}/{gegenseite_id}/rueckgaengig")
    assert antwort.status_code == 200, antwort.text
    return antwort.json()


def staende(client: TestClient) -> dict[str, str]:
    return {k["id"]: k["stand"] for k in konten(client)}


def arten(client: TestClient, **filter_: Any) -> list[tuple[str, str | None, str | None]]:
    """Betrag, Zuordnung und Zielkonto oder Konto der anderen Seite, der älteste zuerst."""
    return [
        (
            u["betrag"],
            None if u["zuordnung"] is None else u["zuordnung"]["art"],
            None if u["zuordnung"] is None else u["zuordnung"]["gegenkonto_id"],
        )
        for u in reversed(umsaetze(client, **filter_)["umsaetze"])
    ]


def grundauszug() -> Auszugsbau:
    bau = Auszugsbau(Giro="500.00").zeile("-50.00", ANLAGE).zeile("20.00", "Von Anlagekonto")
    return bau.zeile("-12.00", "Musterladen")


# --- Vorschläge ---------------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("hin", "zurueck", "waehrung", "art"),
    [
        ("Umgetauscht in USD", None, "USD", "giro"),
        ("Umgetauscht in EUR", None, None, "giro"),
        ("Nach USD Geldmarktinvest", "Von USD Geldmarktinvest", "USD", "geldmarktfonds"),
        ("Auf Anlagekonto", "Von Anlagekonto", "EUR", "sparen"),
        ("To Robo portfolio", "From Robo portfolio", "EUR", "sparen"),
        ("To GBP Personal", "FROM GBP PERSONAL", "GBP", "giro"),
    ],
)
def test_jeder_feste_text_in_beiden_richtungen(
    client: TestClient, hin: str, zurueck: str | None, waehrung: str | None, art: str
) -> None:
    bau = Auszugsbau(Giro="500.00").zeile("-50.00", hin)
    bau.am("2025-03-05").zeile("20.00", zurueck or hin)
    [v] = vorschau(client, bau.daten())["gegenseiten"]
    assert (v["grund"], v["anzahl"], v["waehrung"], v["art"]) == ("text", 2, waehrung, art)
    assert (v["von"], v["bis"]) == ("2025-03-03", "2025-03-05")
    assert v["fluesse"] == [{"waehrung": "EUR", "hinein": "50.00", "heraus": "20.00"}]
    assert set(v["texte"]) == {hin, zurueck or hin}
    # Das neue Giro stünde neben dem der Datei darunter.
    assert (v["hauptkonto_nummer"], v["hauptkonto_id"]) == (1, None)


def test_beide_seiten_in_der_datei_sind_kein_vorschlag(client: TestClient) -> None:
    bau = Auszugsbau(Giro="500.00")
    for _ in range(2):  # Zwei gleiche Paare sind mehrdeutig und trotzdem kein Vorschlag.
        bau.am("2025-03-03 09:00:00").zeile("-50.00", "Umgetauscht in USD")
        bau.am("2025-03-03 09:00:00").zeile("55.00", "Umgetauscht in USD", waehrung="USD")
    assert vorschau(client, bau.daten())["gegenseiten"] == []
    lies_ein(client, bau.daten())
    assert uebersicht(client) == {"namen": [], "vorschlaege": [], "beantwortet": []}


def test_regelmaessige_zahlungen_an_dritte_sind_kein_vorschlag(client: TestClient) -> None:
    nenne(client, "Erika Muster")
    bau = Auszugsbau(Giro="9000.00")
    for monat_ in range(1, 13):
        bau.am(f"2025-{monat_:02}-01")
        bau.zeile("-700.00", "Vermietung Beispiel").zeile("-50.00", "Jonas Muster")
        bau.zeile("50.00", "Jonas Muster").zeile("-20.00", "Erika")
    assert vorschau(client, bau.daten())["gegenseiten"] == []
    lies_ein(client, bau.daten())
    assert uebersicht(client)["vorschlaege"] == []


def test_ohne_antwort_aendert_sich_nichts(umgebung: Umgebung, client: TestClient) -> None:
    """„Später“ ist keine Anfrage: Das Einlesen läuft ohne Antwort durch, gefragt wird wieder."""
    daten = grundauszug().daten()
    assert len(vorschau(client, daten)["gegenseiten"]) == 1
    lies_ein(client, daten)
    assert len(konten(client)) == 1
    assert [art for _, art, _ in arten(client)] == [None] * 3
    assert haushaltssalden(umgebung)["konten.ausgaben"] == Decimal(62)
    v = vorschlag(client, "Revolut Anlagekonto")
    assert (v["anzahl"], v["hauptkonto_id"]) == (2, namens(client, "Revolut Giro")["id"])
    [noch_einmal] = vorschau(client, daten)["gegenseiten"]
    assert noch_einmal["anzahl"] == 2


# --- Antworten ----------------------------------------------------------------------------------


def test_konto_anlegen_fuer_gespeicherte(umgebung: Umgebung, client: TestClient) -> None:
    lies_ein(client, grundauszug().daten())
    giro = namens(client, "Revolut Giro")
    vorher = staende(client)
    v = vorschlag(client, "Revolut Anlagekonto")
    ergebnis = beantworte(client, neu(v, name="Mein Depotgeld"))
    assert (ergebnis["eingeordnet"], ergebnis["umgebucht"]) == (2, 0)
    ziel = konto(client, ergebnis["bankkonto_id"])
    assert (ziel["name"], ziel["art"], ziel["hauptkonto_id"]) == (
        "Mein Depotgeld",
        "sparen",
        giro["id"],
    )
    assert (ziel["stand_fehlt"], ziel["bekannter_stand"], ziel["stand"]) == (True, None, "0.00")
    assert ziel["umschichtungen"] == [{"waehrung": "EUR", "hinein": "50.00", "heraus": "20.00"}]
    assert konto(client, giro["id"])["summe"]["ohne_stand"] == 1
    # Kein Umsatz ist erfunden, kein Stand anders, nur der Einkauf bleibt eine Ausgabe.
    assert umsaetze(client, konto_id=ziel["id"])["anzahl"] == 0
    assert staende(client) == vorher | {ziel["id"]: "0.00"}
    assert arten(client) == [
        ("-50.00", "umschichtung", ziel["id"]),
        ("20.00", "umschichtung", ziel["id"]),
        ("-12.00", None, None),
    ]
    salden = haushaltssalden(umgebung)
    assert (salden["konten.ausgaben"], salden["konten.umschichtung"]) == (Decimal(12), Decimal(30))
    assert monat(client, "2025-03-31")["ausgaben"] == "12.00"
    danach = uebersicht(client)
    assert danach["vorschlaege"] == []
    [beantwortet] = danach["beantwortet"]
    assert beantwortet == {
        "id": ergebnis["id"],
        "text": "Auf Anlagekonto · Von Anlagekonto",
        "antwort": "konto",
        "bankkonto_id": ziel["id"],
        "konto_neu": True,
        "umsaetze": 2,
    }
    # Mit einem Stand ist es ein Konto wie jedes andere.
    angaben = {"art": "sparen", "name": "Mein Depotgeld", "hauptkonto_id": giro["id"]}
    angaben |= {"bekannter_stand": "77.00", "bekannt_am": "2025-03-31"}
    assert client.put(f"{K}/bankkonten/{ziel['id']}", json=angaben).status_code == 204
    mit_stand = konto(client, ziel["id"])
    assert (mit_stand["stand"], mit_stand["stand_fehlt"], mit_stand["umschichtungen"]) == (
        "77.00",
        False,
        [],
    )


def test_konto_anlegen_beim_einlesen(client: TestClient) -> None:
    """Antworten gelten für die Datei und für frühere Umsätze; mehrere Texte gehen an ein Konto."""
    lies_ein(client, Auszugsbau(Giro="500.00").zeile("-5.00", ANLAGE).daten())
    bau = Auszugsbau("2025-04-01", Giro="495.00").zeile("-50.00", ANLAGE)
    daten = bau.zeile("-7.00", "To Robo portfolio").zeile("-1.00", "Nach USD Geldmarktinvest")
    vorschlaege = {v["name"]: v for v in vorschau(client, daten.daten())["gegenseiten"]}
    anlage, robo = vorschlaege["Revolut Anlagekonto"], vorschlaege["Revolut Robo-Portfolio"]
    assert (anlage["anzahl"], anlage["von"], anlage["bis"]) == (2, "2025-03-03", "2025-04-01")
    antworten = [
        {"kennung": robo["kennung"], "antwort": "konto", "wie": anlage["kennung"]},
        neu(anlage),
        {
            "kennung": vorschlaege["Revolut Geldmarkt USD"]["kennung"],
            "antwort": "umschichtung",
        },
    ]
    lies_ein(client, daten.daten(), gegenseiten=antworten)
    ziel = namens(client, "Revolut Anlagekonto")["id"]
    assert arten(client) == [
        ("-5.00", "umschichtung", ziel),
        ("-50.00", "umschichtung", ziel),
        ("-7.00", "umschichtung", ziel),
        ("-1.00", "umschichtung", None),
    ]
    assert namens(client, "Revolut Anlagekonto")["umschichtungen"] == [
        {"waehrung": "EUR", "hinein": "62.00", "heraus": "0.00"}
    ]


def test_konto_der_datei_als_ziel_und_als_hauptkonto(client: TestClient) -> None:
    bau = Auszugsbau(Giro="500.00").zeile("-5.00", "Umgetauscht in USD")
    daten = bau.am("2025-03-20").zeile("7.00", waehrung="USD").zeile("-3.00", ANLAGE).daten()
    plan = vorschau(client, daten)
    dollar = next(k for k in plan["konten"] if k["waehrung"] == "USD")
    tausch, anlage = sorted(plan["gegenseiten"], key=lambda v: v["name"], reverse=True)
    antworten = [
        {
            "kennung": tausch["kennung"],
            "antwort": "konto",
            "konto_nummer": dollar["nummer"],
        },
        neu(anlage, hauptkonto_nummer=anlage["hauptkonto_nummer"]),
    ]
    lies_ein(client, daten, gegenseiten=antworten)
    giro = namens(client, "Revolut Giro")["id"]
    ziel = namens(client, "Revolut Anlagekonto")
    assert ziel["hauptkonto_id"] == giro
    assert arten(client, konto_id=giro) == [
        ("-5.00", "umschichtung", namens(client, "Revolut Giro USD")["id"]),
        ("-3.00", "umschichtung", ziel["id"]),
    ]
    # Ein Konto, das ausgelassen wird, kann nicht Ziel sein.
    aus = {"nummer": dollar["nummer"], "wahl": "auslassen"}
    antwort = client.post(
        f"{K}/auszuege/vorschau", json=anfrage(daten, aus, gegenseiten=antworten[:1])
    )
    assert (antwort.status_code, "auslässt" in antwort.json()["detail"]) == (422, True)


def test_vorhandenes_konto_waehlen(client: TestClient) -> None:
    lies_ein(client, grundauszug().daten())
    spar = neues_konto(client, art="sparen", name="Tagesgeld", iban=None)
    v = vorschlag(client, "Revolut Anlagekonto")
    ergebnis = beantworte(client, {"kennung": v["kennung"], "antwort": "konto", "konto_id": spar})
    assert (ergebnis["bankkonto_id"], ergebnis["eingeordnet"]) == (spar, 2)
    ist = konto(client, spar)
    assert (ist["stand"], ist["stand_fehlt"], ist["umschichtungen"]) == ("1000.00", False, [])
    assert nimm_zurueck(client, ergebnis["id"]) == {"umsaetze": 2, "konto_entfernt": False}
    assert konto(client, spar)["stand"] == "1000.00"


def test_nur_umschichtung_und_gehoert_mir_nicht(umgebung: Umgebung, client: TestClient) -> None:
    lies_ein(client, grundauszug().zeile("-9.00", "To Robo portfolio").daten())
    anlage = vorschlag(client, "Revolut Anlagekonto")["kennung"]
    robo = vorschlag(client, "Revolut Robo-Portfolio")["kennung"]
    eins = beantworte(client, {"kennung": anlage, "antwort": "umschichtung"})
    zwei = beantworte(client, {"kennung": robo, "antwort": "fremd"})
    assert (eins["eingeordnet"], zwei["eingeordnet"]) == (2, 0)
    assert len(konten(client)) == 1
    assert [art for _, art, _ in arten(client)] == ["umschichtung", "umschichtung", None, None]
    assert haushaltssalden(umgebung)["konten.ausgaben"] == Decimal(21)
    assert uebersicht(client)["vorschlaege"] == []
    # Auch der nächste Auszug fragt nicht und ordnet ein.
    bau = Auszugsbau("2025-04-01", Giro="449.00").zeile("-1.00", ANLAGE)
    daten = bau.zeile("-2.00", "To Robo portfolio").daten()
    plan = vorschau(client, daten)
    assert (plan["gegenseiten"], plan["eingeordnet"]) == ([], 1)
    lies_ein(client, daten)
    assert [art for _, art, _ in arten(client, von="2025-04-01")] == ["umschichtung", None]
    # „Gehört mir nicht“ zurückgenommen: Die Frage kommt wieder.
    assert nimm_zurueck(client, zwei["id"]) == {"umsaetze": 0, "konto_entfernt": False}
    assert vorschlag(client, "Revolut Robo-Portfolio")["anzahl"] == 2


def test_kategorie_zahlung_und_umschichtung_bleiben(umgebung: Umgebung, client: TestClient) -> None:
    """Nummer 21: Der Dialog nennt sie; mitgenommen werden sie nur auf Wunsch."""
    akte = neue_akte(client)
    lies_ein(
        client,
        Auszugsbau(Giro="500.00")
        .zeile("-1.00", ANLAGE)
        .zeile("-2.00", ANLAGE)
        .zeile("-50.00", ANLAGE)
        .zeile("-4.00", ANLAGE)
        .daten(),
    )
    eins, zwei, drei, _ = (u["id"] for u in reversed(umsaetze(client)["umsaetze"]))
    sparen = kategorien(client)["Lebensmittel"]["id"]
    assert setze(client, eins, (sparen, "-1.00")).status_code == 204
    umschichten = {"umsatz_ids": [zwei]}
    assert client.put(f"{K}/umsaetze/umschichtung", json=umschichten).status_code == 204
    assert verknuepfe(client, drei, (akte, "50.00", None)).status_code == 204
    buchungen = _buchungen(umgebung)
    v = vorschlag(client, "Revolut Anlagekonto")
    assert (v["anzahl"], v["zugeordnet"], v["umgeschichtet"]) == (4, 2, 1)
    ohne = beantworte(client, neu(v))
    assert ohne["eingeordnet"] == 2
    ziel = ohne["bankkonto_id"]
    assert [a for _, *a in arten(client, konto_id=namens(client, "Revolut Giro")["id"])] == [
        [None, None],
        ["umschichtung", ziel],
        ["verknuepft", None],
        ["umschichtung", ziel],
    ]
    # Die alte Umschichtung bekam nur das Ziel: Neu sind Storno und Buchung des vierten Umsatzes.
    assert _buchungen(umgebung) == buchungen + 2
    assert nimm_zurueck(client, ohne["id"]) == {"umsaetze": 2, "konto_entfernt": True}
    vorher = [None, "umschichtung", "verknuepft", None]
    assert [art for _, art, _ in arten(client)] == vorher

    mit = beantworte(client, neu(v) | {"mitnehmen": True})
    assert mit["eingeordnet"] == 4
    assert [art for _, art, _ in arten(client)] == ["umschichtung"] * 4
    assert zahlungen(client, akte) == [("2025-03-03", "50.00")]  # Sie bleibt im anderen Modul.
    nimm_zurueck(client, mit["id"])
    assert [art for _, art, _ in arten(client)] == vorher
    [erster] = [u for u in umsaetze(client)["umsaetze"] if u["id"] == eins]
    assert [(t["name"], t["betrag"]) for t in erster["kategorien"]] == [("Lebensmittel", "-1.00")]


def _buchungen(umgebung: Umgebung) -> int:
    with umgebung.fabrik() as session:
        return session.scalar(text("SELECT count(*) FROM buchung")) or 0


@pytest.mark.parametrize(
    ("aenderung", "code"),
    [
        ({"kennung": "gibt es nicht"}, 422),
        ({"neu": None}, 422),
        ({"konto_id": str(uuid.uuid4())}, 422),
        ({"neu": None, "konto_id": str(uuid.uuid4())}, 404),
        ({"konto_nummer": 1}, 422),
        ({"antwort": "vielleicht"}, 422),
    ],
    ids=["kennung", "kein_konto", "zwei_konten", "unbekannt", "nummer", "antwort"],
)
def test_ungueltige_antwort(client: TestClient, aenderung: dict[str, Any], code: int) -> None:
    lies_ein(client, grundauszug().daten())
    eingabe = neu(vorschlag(client, "Revolut Anlagekonto")) | aenderung
    assert client.post(G, json=eingabe).status_code == code
    assert (len(konten(client)), uebersicht(client)["beantwortet"]) == (1, [])


def test_eigenes_konto_und_topf_sind_kein_ziel(client: TestClient) -> None:
    bau = grundauszug().sparen("5.00", "Urlaub")
    lies_ein(client, bau.daten())
    kennung = vorschlag(client, "Revolut Anlagekonto")["kennung"]
    for name in ("Revolut Giro", "Urlaub"):
        eingabe = {
            "kennung": kennung,
            "antwort": "konto",
            "konto_id": namens(client, name)["id"],
        }
        assert client.post(G, json=eingabe).status_code == 409, name


# --- Der spätere Auszug -------------------------------------------------------------------------


def dollarauszug() -> Auszugsbau:
    """Drei Umtausche, von denen zwei denselben Beginn und Betrag haben."""
    bau = Auszugsbau(Giro="900.00").zeile("-100.00", "Umgetauscht in USD")
    for _ in range(2):
        bau.am("2025-03-04 10:00:00").zeile("-50.00", "Umgetauscht in USD")
    return bau


def dollardatei() -> bytes:
    bau = Auszugsbau().zeile("108.00", "Umgetauscht in USD", waehrung="USD")
    for _ in range(2):
        bau.am("2025-03-04 10:00:00").zeile("54.00", "Umgetauscht in USD", waehrung="USD")
    return bau.zeile("-8.00", waehrung="USD").daten()


def test_spaeterer_auszug_wird_erkannt_und_verbunden(
    umgebung: Umgebung, client: TestClient
) -> None:
    lies_ein(client, dollarauszug().daten())
    ergebnis = beantworte(client, neu(vorschlag(client, "Revolut Giro USD")))
    dollar = ergebnis["bankkonto_id"]
    plan = vorschau(client, dollardatei())
    assert [(k["konto_id"], k["weg"]) for k in plan["konten"]] == [(dollar, "bekannt")]
    assert (plan["umtausche"], plan["gegenseiten"]) == (1, [])
    lies_ein(client, dollardatei())
    ist = konto(client, dollar)
    assert (ist["stand"], ist["stand_fehlt"], ist["umschichtungen"]) == ("208.00", False, [])
    giro = namens(client, "Revolut Giro")["id"]
    assert arten(client, konto_id=giro) == [
        ("-100.00", "umbuchung", dollar),
        ("-50.00", "umschichtung", dollar),
        ("-50.00", "umschichtung", dollar),
    ]
    assert [a for _, a, _ in arten(client, konto_id=dollar)] == ["umbuchung", None, None, None]
    # Die mehrdeutigen stehen unter „Zuordnen“, je Umschichtung mit beiden Möglichkeiten.
    mehrdeutig = [v for v in offene(client) if v["umsatz"]["bankkonto_id"] == giro]
    assert [len(v["umbuchungen"]) for v in mehrdeutig] == [2, 2]
    assert not any(g["empfohlen"] for v in mehrdeutig for g in v["umbuchungen"])
    erster = mehrdeutig[0]
    gegen = erster["umbuchungen"][0]["umsatz_id"]
    assert verbinde(client, erster["umsatz"]["id"], gegen).status_code == 204
    [rest] = [v for v in offene(client) if v["umsatz"]["bankkonto_id"] == giro]
    assert len(rest["umbuchungen"]) == 1
    assert verbinde(client, rest["umsatz"]["id"], rest["umbuchungen"][0]["umsatz_id"]).is_success
    salden = haushaltssalden(umgebung)
    assert salden["konten.umschichtung"] == 0
    assert (salden.get("konten.einnahmen", 0), salden["konten.ausgaben"]) == (0, Decimal(8))
    # Dieselben Dateien noch einmal ändern nichts.
    vorher = arten(client)
    for daten in (dollardatei(), dollarauszug().daten()):
        plan = vorschau(client, daten)
        assert (plan["umtausche"], plan["gegenseiten"], plan["eingeordnet"]) == (0, [], 0)
        lies_ein(client, daten)
    assert arten(client) == vorher

    # Lösen macht wieder eine Umschichtung mit Ziel daraus, erst ein zweites Lösen eine Ausgabe.
    umsatz = umsaetze(client, konto_id=giro)["umsaetze"][-1]["id"]
    assert loese(client, umsatz) == 204
    assert arten(client, konto_id=giro)[0] == ("-100.00", "umschichtung", dollar)
    assert loese(client, umsatz) == 204
    assert arten(client, konto_id=giro)[0] == ("-100.00", None, None)


def test_gleiche_waehrung_nach_dem_betrag(client: TestClient) -> None:
    lies_ein(client, grundauszug().daten())
    ziel = beantworte(client, neu(vorschlag(client, "Revolut Anlagekonto")))["bankkonto_id"]
    nah = neuer_umsatz(client, ziel, "50.00", buchungstag="2025-03-05", gegenueber="Eingang")
    neuer_umsatz(client, ziel, "-20.00", buchungstag="2025-03-12", gegenueber="Zu spät")
    # Von Hand Erfasstes schlägt das Programm vor, statt es gleich zu verbinden.
    [v] = [o for o in offene(client) if o["umbuchungen"]]
    assert (v["umsatz"]["betrag"], [g["umsatz_id"] for g in v["umbuchungen"]]) == ("-50.00", [nah])
    camt = auszug(
        eintrag(betrag="20.00", buchung="2025-03-04", valuta=None),
        eintrag(betrag="3.00", buchung="2025-03-04", valuta=None),
    )
    plan = vorschau(client, camt, konto_id=ziel)
    assert plan["umbuchungen"] == 1
    lies_ein(client, camt, konto_id=ziel)
    assert arten(client, konto_id=namens(client, "Revolut Giro")["id"])[:2] == [
        ("-50.00", "umschichtung", ziel),
        ("20.00", "umbuchung", ziel),
    ]


def test_auszug_des_ziels_ist_schon_da(client: TestClient) -> None:
    """Beim Antworten sucht das Programm gleich nach den anderen Seiten."""
    spar = neues_konto(client, art="sparen", name="Tagesgeld", iban=None)
    neuer_umsatz(client, spar, "50.00", buchungstag="2025-03-04")
    lies_ein(client, grundauszug().daten())
    v = vorschlag(client, "Revolut Anlagekonto")
    ergebnis = beantworte(client, {"kennung": v["kennung"], "antwort": "konto", "konto_id": spar})
    assert (ergebnis["eingeordnet"], ergebnis["umgebucht"]) == (2, 1)
    giro = namens(client, "Revolut Giro")["id"]
    assert [a for _, a, _ in arten(client, konto_id=giro)] == ["umbuchung", "umschichtung", None]
    assert nimm_zurueck(client, ergebnis["id"])["umsaetze"] == 2
    assert [a for _, a, _ in arten(client)] == [None] * 4


# --- Rückgängig ---------------------------------------------------------------------------------


def test_rueckgaengig_stellt_alles_wieder_her(umgebung: Umgebung, client: TestClient) -> None:
    lies_ein(client, grundauszug().daten())
    vorher = (staende(client), arten(client), haushaltssalden(umgebung))
    v = vorschlag(client, "Revolut Anlagekonto")
    ergebnis = beantworte(client, neu(v))
    assert nimm_zurueck(client, ergebnis["id"]) == {"umsaetze": 2, "konto_entfernt": True}
    salden = {r: s for r, s in haushaltssalden(umgebung).items() if s}
    assert (staende(client), arten(client)) == vorher[:2]
    assert salden == {r: s for r, s in vorher[2].items() if s}
    assert vorschlag(client, "Revolut Anlagekonto") == v
    assert client.post(f"{G}/{ergebnis['id']}/rueckgaengig").status_code == 404


def test_rueckgaengig_nach_dem_spaeteren_auszug(client: TestClient) -> None:
    lies_ein(client, dollarauszug().daten())
    ergebnis = beantworte(client, neu(vorschlag(client, "Revolut Giro USD")))
    lies_ein(client, dollardatei())
    stand = konto(client, ergebnis["bankkonto_id"])["stand"]
    assert nimm_zurueck(client, ergebnis["id"]) == {"umsaetze": 3, "konto_entfernt": False}
    assert konto(client, ergebnis["bankkonto_id"])["stand"] == stand
    assert {a for _, a, _ in arten(client)} == {None}


def test_konto_mit_zweiter_antwort_oder_stand_bleibt(client: TestClient) -> None:
    lies_ein(client, grundauszug().zeile("-9.00", "To Robo portfolio").daten())
    eins = beantworte(client, neu(vorschlag(client, "Revolut Anlagekonto")))
    zwei = beantworte(
        client,
        {
            "kennung": vorschlag(client, "Revolut Robo-Portfolio")["kennung"],
            "antwort": "konto",
            "konto_id": eins["bankkonto_id"],
        },
    )
    assert nimm_zurueck(client, eins["id"])["konto_entfernt"] is False
    assert konto(client, eins["bankkonto_id"])["stand_fehlt"] is True
    assert nimm_zurueck(client, zwei["id"])["konto_entfernt"] is False


def test_import_zuruecknehmen_laesst_die_umschichtung(client: TestClient) -> None:
    """Nummer 25: ohne den Auszug des Ziels wieder Umschichtung mit Ziel."""
    lies_ein(client, dollarauszug().daten())
    dollar = beantworte(client, neu(vorschlag(client, "Revolut Giro USD")))["bankkonto_id"]
    [eingelesen] = lies_ein(client, dollardatei())["konten"]
    assert client.post(f"{K}/importe/{eingelesen['import_id']}/storno").status_code == 204
    assert arten(client) == [
        ("-100.00", "umschichtung", dollar),
        ("-50.00", "umschichtung", dollar),
        ("-50.00", "umschichtung", dollar),
    ]
    # Den Stand hat die Datei genannt; er bleibt wie bei jedem anderen Konto.
    assert konto(client, dollar)["stand_fehlt"] is False


def test_korrektur_und_handerfassung(client: TestClient) -> None:
    """Nummer 24: ohne Nachfrage, solange der Text passt."""
    lies_ein(client, grundauszug().daten())
    ziel = beantworte(client, neu(vorschlag(client, "Revolut Anlagekonto")))["bankkonto_id"]
    giro = namens(client, "Revolut Giro")["id"]
    neuer = neuer_umsatz(client, giro, "-3.00", buchungstag="2025-03-10", gegenueber=ANLAGE)
    assert arten(client, von="2025-03-10") == [("-3.00", "umschichtung", ziel)]
    angaben = {"buchungstag": "2025-03-10", "betrag": "-4.00", "gegenueber": "Musterladen"}
    antwort = client.post(f"{K}/umsaetze/{neuer}/korrektur", json=angaben)
    assert antwort.status_code == 201, antwort.text
    [(betrag, _, _)] = arten(client, von="2025-03-10")
    assert betrag == "-4.00"


# --- Der eigene Name ----------------------------------------------------------------------------


def camt_mit_inhaber(*eintraege: str, inhaber: str = "Erika Muster") -> bytes:
    kopf = f"<Acct><Id><IBAN>{IBAN}</IBAN></Id><Ownr><Nm>{inhaber}</Nm></Ownr></Acct>"
    return auszug(kopf, *eintraege)


def an(name: str, iban: str, betrag: str = "150.00") -> str:
    fertig = eintrag(betrag=betrag).replace("Muster Inkasso GmbH", name)
    return fertig.replace("DE02120300000000202051", iban)


def test_name_aus_dem_kontoauszug(client: TestClient) -> None:
    daten = camt_mit_inhaber(
        an("ERIKA MUSTER", ZWEITE_IBAN), an("Erika Muster-Beispiel", ZWEITE_IBAN, "9.00")
    )
    [v] = vorschau(client, daten)["gegenseiten"]
    assert (v["grund"], v["anzahl"], v["name"], v["art"]) == ("name", 1, "Konto …3000", "giro")
    assert (v["hauptkonto_id"], v["hauptkonto_nummer"]) == (None, None)
    lies_ein(client, daten, gegenseiten=[neu(v, name="Zweites Giro")])
    [name] = uebersicht(client)["namen"]
    assert (name["name"], name["herkunft"]) == ("Erika Muster", "auszug")
    # Die IBAN steht am Konto, also findet sein eigener Auszug es wieder.
    assert namens(client, "Zweites Giro")["iban"] == ZWEITE_IBAN
    assert client.delete(f"{G}/namen/{name['id']}").status_code == 204
    assert client.delete(f"{G}/namen/{name['id']}").status_code == 404
    assert uebersicht(client)["namen"] == []


def test_name_von_hand(client: TestClient) -> None:
    giro = neues_konto(client)
    neuer_umsatz(client, giro, "-10.00", gegenueber="erika  MUSTER")
    neuer_umsatz(client, giro, "-11.00", gegenueber="Erika")
    neuer_umsatz(client, giro, "-12.00", gegenueber="Bernd und Erika Muster")
    assert uebersicht(client)["vorschlaege"] == []
    antwort = client.post(f"{G}/namen", json={"name": "Erika"})
    assert (antwort.status_code, "ganzen Namen" in antwort.json()["detail"]) == (422, True)
    name_id = nenne(client, " Erika  Muster ")
    assert nenne(client, "ERIKA MUSTER") == name_id  # Schon bekannt.
    stand = uebersicht(client)
    assert [(n["name"], n["herkunft"]) for n in stand["namen"]] == [("Erika Muster", "hand")]
    assert [(v["grund"], v["anzahl"]) for v in stand["vorschlaege"]] == [("name", 1)]
    # Mit der IBAN eines eigenen Kontos ist es eine Umbuchung, keine Frage.
    neues_konto(client, name="Zweites", iban=ZWEITE_IBAN)
    neuer_umsatz(client, giro, "-13.00", gegenueber="Erika Muster", gegen_iban=ZWEITE_IBAN)
    assert [v["anzahl"] for v in uebersicht(client)["vorschlaege"]] == [1]
    assert client.delete(f"{G}/namen/{name_id}").status_code == 204
    assert uebersicht(client) == {"namen": [], "vorschlaege": [], "beantwortet": []}


def test_hoechstens_fuenf_namen_einzeln_zu_vergessen(client: TestClient) -> None:
    ids = [nenne(client, f"Erika {v} Muster") for v in ("Anna", "Maria", "Paula", "Ida", "Ute")]
    antwort = client.post(f"{G}/namen", json={"name": "Erika Muster"})
    assert (antwort.status_code, "fünf" in antwort.json()["detail"]) == (409, True)
    assert client.delete(f"{G}/namen/{ids[1]}").status_code == 204
    nenne(client, "Erika Muster")
    assert {n["name"] for n in uebersicht(client)["namen"]} == {
        "Erika Anna Muster",
        "Erika Paula Muster",
        "Erika Ida Muster",
        "Erika Ute Muster",
        "Erika Muster",
    }


# --- Vorsilben vor dem Namen --------------------------------------------------------------------


def test_vorsilben_der_vorlage_vor_dem_namen(client: TestClient) -> None:
    nenne(client, "Erika Muster")
    nenne(client, "Erika Maria Muster")
    bau = Auszugsbau(Giro="500.00")
    for text_ in ("To Erika Muster", "Überweisung an ERIKA MUSTER", "Zahlung an Erika  Muster"):
        bau.zeile("-10.00", text_)
    for text_ in ("From Erika Muster", "Überweisung von Erika Muster", "Zahlung von Erika Muster"):
        bau.zeile("4.00", text_)
    bau.zeile("-7.00", "To Erika Maria Muster")
    for fremd in ("To Bernd Muster", "Zahlung an Erika Anna Muster", "To Erika"):
        bau.zeile("-1.00", fremd)
    eins, zwei = vorschau(client, bau.daten())["gegenseiten"]
    assert (eins["grund"], eins["anzahl"], eins["art"], eins["waehrung"], eins["name"]) == (
        "name",
        6,
        "giro",
        "EUR",
        "Weiteres Konto",
    )
    assert eins["fluesse"] == [{"waehrung": "EUR", "hinein": "30.00", "heraus": "12.00"}]
    assert (zwei["anzahl"], zwei["texte"]) == (1, ["To Erika Maria Muster"])
    # Für schon eingelesene Umsätze dasselbe; beide Namen lassen sich einem Konto zuordnen.
    lies_ein(client, bau.daten())
    assert [v["anzahl"] for v in uebersicht(client)["vorschlaege"]] == [6, 1]
    antwort = beantworte(client, neu(eins, name="Tagesgeld"))
    assert antwort["eingeordnet"] == 6
    beantworte(
        client,
        {"kennung": zwei["kennung"], "antwort": "konto", "konto_id": antwort["bankkonto_id"]},
    )
    assert uebersicht(client)["vorschlaege"] == []
    # Der nächste Auszug wird ohne Nachfrage eingeordnet.
    plan = vorschau(client, bau.zeile("-3.00", "Zahlung an Erika Muster").daten())
    assert (plan["gegenseiten"], plan["eingeordnet"]) == ([], 1)


def test_vorsilbe_zaehlt_nur_bei_umsaetzen_der_vorlage(client: TestClient) -> None:
    nenne(client, "Erika Muster")
    lies_ein(client, camt_mit_inhaber(an("To Erika Muster", ZWEITE_IBAN)))
    hand = neues_konto(client)
    neuer_umsatz(client, hand, "-10.00", gegenueber="Überweisung an Erika Muster")
    assert uebersicht(client)["vorschlaege"] == []


def test_vorsilbe_aus_dem_freien_import_braucht_ein_konto_der_vorlage(client: TestClient) -> None:
    nenne(client, "Erika Muster")
    frei = neues_konto(client, name="Frei", bekannter_stand=None, bekannt_am=None)
    alt = Auszugsbau("2025-03-03", Giro="500.00").zeile("-10.00", "To Erika Muster")
    frei_eingelesen(client, frei, alt)
    assert uebersicht(client)["vorschlaege"] == []
    # Jetzt ordnet die Person das Konto der Vorlage zu.
    spaeter = Auszugsbau("2025-04-03", Giro="490.00").zeile("-5.00")
    lies_ein(client, spaeter.daten(), {"nummer": 1, "wahl": "vorhanden", "konto_id": frei})
    [v] = uebersicht(client)["vorschlaege"]
    assert (v["anzahl"], v["texte"]) == (1, ["To Erika Muster"])


def test_korrigierter_umsatz_bleibt_einer_der_vorlage(client: TestClient) -> None:
    nenne(client, "Erika Muster")
    lies_ein(client, Auszugsbau(Giro="500.00").zeile("-10.00", "To Erika Muster").daten())
    [v] = uebersicht(client)["vorschlaege"]
    beantworte(client, {"kennung": v["kennung"], "antwort": "umschichtung"})
    [u] = umsaetze(client)["umsaetze"]
    antwort = client.post(
        f"{K}/umsaetze/{u['id']}/korrektur",
        json={"buchungstag": u["buchungstag"], "betrag": "-11.00", "gegenueber": "To Erika Muster"},
    )
    assert antwort.status_code == 201, antwort.text
    assert arten(client) == [("-11.00", "umschichtung", None)]


def test_fruehere_antwort_zum_namen_gilt_weiter_und_nur_fuer_ihn(client: TestClient) -> None:
    nenne(client, "Erika Muster")
    giro = neues_konto(client)
    neuer_umsatz(client, giro, "-10.00", gegenueber="Erika Muster")
    [v] = uebersicht(client)["vorschlaege"]
    beantworte(client, {"kennung": v["kennung"], "antwort": "fremd"})
    lies_ein(client, Auszugsbau(Giro="500.00").zeile("-9.00", "To Erika Muster").daten())
    stand = uebersicht(client)
    assert [x["texte"] for x in stand["vorschlaege"]] == [["To Erika Muster"]]
    assert [b["antwort"] for b in stand["beantwortet"]] == ["fremd"]


# --- Ein passendes Konto gibt es schon ----------------------------------------------------------


NEUES_GIRO = {"nummer": 1, "wahl": "neu"}
"""Antwort auf die Frage, ob das Giro der Datei ein vorhandenes derselben Bank ist (E-78)."""


def _passend(vorschlaege: Any) -> dict[str, list[str]]:
    return {v["texte"][0]: v["passende_konten"] for v in vorschlaege}


def test_giro_das_der_text_eindeutig_nennt_wird_genannt(client: TestClient) -> None:
    zu = {"name": "Dollar", "art": "giro", "bank": " REVOLUT ", "waehrung": "USD"}
    passend = neues_konto(client, **zu)
    neues_konto(client, **zu | {"name": "Andere Bank", "bank": "Musterbank"})
    neues_konto(client, **zu | {"name": "Ohne Bank", "bank": None})
    neues_konto(client, **zu | {"name": "Andere Art", "art": "sparen"})
    neues_konto(client, **zu | {"name": "Andere Währung", "waehrung": "GBP"})
    geschlossen = f"{K}/bankkonten/{neues_konto(client, **zu | {'name': 'Geschlossen'})}"
    angaben = kontoangaben(**zu | {"name": "Geschlossen"}, geschlossen_am="2025-03-01")
    assert client.put(geschlossen, json=angaben).status_code == 204
    bau = Auszugsbau(Giro="500.00")
    bau.zeile("-8.00", "Umgetauscht in USD").zeile("-3.00", "To USD Personal")
    erwartet = {"Umgetauscht in USD": [passend], "To USD Personal": [passend]}
    assert _passend(vorschau(client, bau.daten())["gegenseiten"]) == erwartet
    lies_ein(client, bau.daten())
    assert _passend(uebersicht(client)["vorschlaege"]) == erwartet


def test_geldanlage_derselben_bank_ist_kein_passendes_konto(client: TestClient) -> None:
    """Gleiche Art, Bank und Währung genügen nicht: Es sind verschiedene Geldanlagen."""
    neues_konto(client, name="Revolut Erspartes", art="sparen", bank="Revolut")
    neues_konto(client, name="Revolut Giro", art="giro", bank="Revolut")
    nenne(client, "Erika Muster")
    bau = Auszugsbau(Giro="500.00")
    texte = [
        *("Auf Anlagekonto", "To Robo portfolio", "Nach EUR Geldmarktinvest"),
        *("To Erika Muster", "Umgetauscht in EUR", "To EUR Personal"),
    ]
    for text_ in texte:
        bau.zeile("-8.00", text_)
    erwartet: dict[str, list[str]] = {text_: [] for text_ in texte}
    assert _passend(vorschau(client, bau.daten())["gegenseiten"]) == erwartet
    lies_ein(client, bau.daten(), NEUES_GIRO)
    assert _passend(uebersicht(client)["vorschlaege"]) == erwartet


FONDSTEXTE = ("To Flexible Geldmarktfonds", "Von EUR Geldmarktinvest")


@pytest.mark.parametrize("text_", FONDSTEXTE)
def test_geldmarktfonds_derselben_bank_und_waehrung_wird_genannt(
    client: TestClient, text_: str
) -> None:
    """Mehrere stehen alle da; vorausgewählt ist keiner (E-84)."""
    zu = {"art": "geldmarktfonds", "bank": "revolut ", "iban": None}
    erster = neues_konto(client, **zu | {"name": "Erster"})
    zweiter = neues_konto(client, **zu | {"name": "Zweiter", "hauptkonto_id": erster})
    neues_konto(client, **zu | {"name": "Andere Bank", "bank": "Musterbank"})
    neues_konto(client, **zu | {"name": "Ohne Bank", "bank": None})
    neues_konto(client, **zu | {"name": "Andere Währung", "waehrung": "USD"})
    sparen = neues_konto(client, **zu | {"name": "Andere Art", "art": "sparen"})
    topf = {"art": "sparen", "name": "Topf", "topf": True, "hauptkonto_id": sparen}
    assert client.post(f"{K}/bankkonten", json=topf).status_code == 201
    geschlossen = f"{K}/bankkonten/{neues_konto(client, **zu | {'name': 'Geschlossen'})}"
    angaben = kontoangaben(**zu | {"name": "Geschlossen"}, geschlossen_am="2025-03-01")
    assert client.put(geschlossen, json=angaben).status_code == 204
    daten = Auszugsbau(Giro="500.00").zeile("-8.00", text_).daten()
    erwartet = {text_: sorted([erster, zweiter])}
    [v] = vorschau(client, daten)["gegenseiten"]
    assert {text_: sorted(v["passende_konten"])} == erwartet
    lies_ein(client, daten)
    [v] = uebersicht(client)["vorschlaege"]
    assert {text_: sorted(v["passende_konten"])} == erwartet
    giro = namens(client, "Revolut Giro")["id"]
    assert [art for _, art, _ in arten(client, konto_id=giro)] == [None]


def test_geldmarktfonds_in_anderer_waehrung_ist_auch_nach_einer_antwort_nicht_gemeint(
    client: TestClient,
) -> None:
    """Die Währung dieses Texts ist die des Kontos, auf dem der Umsatz steht."""
    bau = Auszugsbau(Giro="500.00").zeile("-8.00", FONDSTEXTE[0])
    lies_ein(client, bau.daten())
    [v] = uebersicht(client)["vorschlaege"]
    beantworte(client, neu(v))
    bau.zeile("9.00", waehrung="USD").zeile("-7.00", FONDSTEXTE[0], waehrung="USD")
    assert _passend(vorschau(client, bau.daten())["gegenseiten"]) == {FONDSTEXTE[0]: []}


@pytest.mark.parametrize("text_", [ANLAGE, "To Erika Muster"])
def test_fruehere_antwort_zum_selben_text_in_anderer_waehrung(
    client: TestClient, text_: str
) -> None:
    nenne(client, "Erika Muster")
    bau = Auszugsbau(Giro="500.00").zeile("-8.00", text_)
    lies_ein(client, bau.daten())
    [v] = uebersicht(client)["vorschlaege"]
    ziel = beantworte(client, neu(v))
    bau.zeile("9.00", waehrung="USD").zeile("-7.00", text_, waehrung="USD")
    bau.zeile("-2.00", "To Robo portfolio", waehrung="USD")
    erwartet = {text_: [ziel["bankkonto_id"]], "To Robo portfolio": []}
    assert _passend(vorschau(client, bau.daten())["gegenseiten"]) == erwartet
    # Ohne Antwort ändert sich trotzdem nichts, und nach dem Rückweg fehlt der Hinweis.
    lies_ein(client, bau.daten())
    dollar = next(k["id"] for k in konten(client) if k["waehrung"] == "USD")
    assert [art for _, art, _ in arten(client, konto_id=dollar)] == [None] * 3
    nimm_zurueck(client, ziel["id"])
    assert set(map(tuple, _passend(uebersicht(client)["vorschlaege"]).values())) == {()}


# --- Texte, die nur das Konto des Umsatzes selbst nennen ----------------------------------------


@pytest.mark.parametrize("waehrung", ["EUR", "USD"])
@pytest.mark.parametrize("betraege", [("-8.00",), ("8.00",), ("-8.00", "5.00")])
def test_personal_in_eigener_und_fremder_waehrung(
    client: TestClient, waehrung: str, betraege: tuple[str, ...]
) -> None:
    bau = Auszugsbau()
    for betrag in ("500.00", *betraege):
        text_ = "Aufladung" if betrag == "500.00" else "To EUR Personal"
        bau.zeile(betrag, text_, waehrung=waehrung)
    [v] = vorschau(client, bau.daten())["gegenseiten"]
    eigene = waehrung == "EUR"
    assert (v["anzahl"], v["name"], v["waehrung"]) == (
        len(betraege),
        "Weiteres Konto" if eigene else "Revolut Giro",
        None if eigene else "EUR",
    )
    lies_ein(client, bau.daten())
    ziel = beantworte(client, neu(v, hauptkonto_id=None))["bankkonto_id"]
    # Ein späterer Auszug des Giros in Euro gehört nur zu dem Konto, das der Text nennt.
    euro = Auszugsbau("2025-04-01").zeile("1.00").daten()
    [erkannt] = vorschau(client, euro)["konten"]
    assert erkannt["konto_id"] == (namens(client, "Revolut Giro")["id"] if eigene else ziel)


PERSONAL = "To EUR Personal"


def personal(*betraege: tuple[str, str]) -> bytes:
    """Betrag und Währung des Giros, auf dem der Umsatz steht."""
    bau = Auszugsbau(Giro="500.00")
    for betrag, waehrung in betraege:
        bau.zeile(betrag, PERSONAL, waehrung=waehrung)
    return bau.daten()


def _wie_frueher(text_: str, waehrung: str, art: Kontotyp) -> Gegenkonto | None:
    """So nannte die Vorlage „Personal“, bevor sie das Konto des Umsatzes erkannte."""
    del waehrung, art
    kennung = Kontokennung(waehrung="EUR", vorlage="revolut", produkt="Giro")
    if text_ != PERSONAL:
        return None
    return Gegenkonto("personal", "EUR", Kontotyp.GIRO, "Revolut Giro", kennung)


@pytest.mark.parametrize("antwort", ["umschichtung", "fremd", "konto"])
def test_fruehere_antwort_zu_personal_gilt_weiter(
    client: TestClient, monkeypatch: pytest.MonkeyPatch, antwort: str
) -> None:
    anderes = neues_konto(client, name="Gemeinsam", bank="Revolut")
    with monkeypatch.context() as frueher:
        frueher.setattr("app.module.konten.auszug.revolut._gegenkonto", _wie_frueher)
        lies_ein(client, personal(("-8.00", "EUR"), ("6.00", "USD")), NEUES_GIRO)
        [v] = uebersicht(client)["vorschlaege"]
        assert v["anzahl"] == 2
        eingabe = {"kennung": v["kennung"], "antwort": antwort}
        beantworte(client, eingabe | ({"konto_id": anderes} if antwort == "konto" else {}))
    assert uebersicht(client)["vorschlaege"] == []
    mehr = personal(("-8.00", "EUR"), ("6.00", "USD"), ("3.00", "EUR"), ("-2.00", "USD"))
    plan = vorschau(client, mehr)
    assert (plan["gegenseiten"], plan["eingeordnet"]) == ([], 0 if antwort == "fremd" else 2)
    lies_ein(client, mehr)
    erwartet = {
        "umschichtung": ("umschichtung", None),
        "fremd": (None, None),
        "konto": ("umschichtung", anderes),
    }
    assert {tuple(rest) for _, *rest in arten(client)} == {erwartet[antwort]}
    assert uebersicht(client)["vorschlaege"] == []
    # Auch von Hand erfasste Umsätze gehen nach der früheren Antwort.
    giro = namens(client, "Revolut Giro")["id"]
    neuer_umsatz(client, giro, "-1.00", buchungstag="2025-05-01", gegenueber=PERSONAL)
    assert tuple(arten(client, konto_id=giro)[-1][1:]) == erwartet[antwort]
    nimm_zurueck(client, uebersicht(client)["beantwortet"][0]["id"])
    assert len(uebersicht(client)["vorschlaege"]) == 2


def test_fruehere_antwort_mit_dem_konto_selbst_laesst_es_offen(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    with monkeypatch.context() as frueher:
        frueher.setattr("app.module.konten.auszug.revolut._gegenkonto", _wie_frueher)
        lies_ein(client, personal(("-8.00", "EUR"), ("6.00", "USD")))
        [v] = uebersicht(client)["vorschlaege"]
        giro = namens(client, "Revolut Giro")["id"]
        eingabe = {"kennung": v["kennung"], "antwort": "konto", "konto_id": giro}
        assert beantworte(client, eingabe)["eingeordnet"] == 1
    [offen] = uebersicht(client)["vorschlaege"]
    assert (offen["anzahl"], offen["waehrung"], offen["name"]) == (1, None, "Weiteres Konto")
    assert beantworte(client, neu(offen))["eingeordnet"] == 1
    assert uebersicht(client)["vorschlaege"] == []


def test_antwort_zum_giro_gilt_nicht_fuer_dessen_eigene_umsaetze(client: TestClient) -> None:
    lies_ein(client, personal(("-8.00", "EUR"), ("6.00", "USD")))
    eigene, fremde = sorted(uebersicht(client)["vorschlaege"], key=lambda v: v["waehrung"] or "")
    assert fremde["passende_konten"] == [namens(client, "Revolut Giro")["id"]]
    beantworte(client, {"kennung": fremde["kennung"], "antwort": "fremd"})
    assert uebersicht(client)["vorschlaege"] == [eigene]


# --- Der eigene Name in der Vorschau ------------------------------------------------------------


def test_eigener_name_in_der_vorschau_des_ersten_auszugs(client: TestClient) -> None:
    """Der Name gilt gleich in der nächsten Vorschau; gegebene Antworten bleiben gültig."""
    daten = grundauszug().zeile("-9.00", "To Erika Muster").daten()
    assert client.get(f"{G}/namen").json() == []
    [anlage] = vorschau(client, daten)["gegenseiten"]
    antwort = {"kennung": anlage["kennung"], "antwort": "umschichtung"}
    name_id = nenne(client, "Erika Muster")
    gelesen = client.get(f"{G}/namen")
    assert gelesen.headers["cache-control"] == "no-store"
    assert gelesen.json() == [{"id": name_id, "name": "Erika Muster", "herkunft": "hand"}]
    ohne = vorschau(client, daten)["gegenseiten"]
    mit = vorschau(client, daten, gegenseiten=[antwort])["gegenseiten"]
    assert ohne == mit
    assert {v["grund"] for v in mit} == {"text", "name"}
    name = next(v for v in mit if v["grund"] == "name")
    beide = [antwort, {"kennung": name["kennung"], "antwort": "umschichtung"}]
    # Ist der Name wieder vergessen, stört eine Antwort dazu die Vorschau nicht.
    assert client.delete(f"{G}/namen/{name_id}").status_code == 204
    assert vorschau(client, daten, gegenseiten=beide)["gegenseiten"] == [anlage]
    nenne(client, "Erika Muster")
    lies_ein(client, daten, gegenseiten=beide)
    zugeordnet = [art for betrag, art, _ in arten(client) if betrag != "-12.00"]
    assert zugeordnet == ["umschichtung"] * 3


# --- Zwei Personen, Verschlüsselung -------------------------------------------------------------


@pytest.mark.parametrize("betriebsart", ["haushalt_gemeinsam", "haushalt_getrennt"])
def test_gleicher_name_bei_zwei_personen(umgebung: Umgebung, betriebsart: str) -> None:
    client = umgebung.client
    zu_zweit(client, betriebsart)
    kennungen: list[str] = []
    for person, betrag in ((ANMELDENAME, "-10.00"), (GAST, "-20.00")):
        als(client, person)
        giro = neues_konto(client, sichtbar=True)
        neuer_umsatz(client, giro, betrag, gegenueber="Kim Muster")
        if person == ANMELDENAME:
            nenne(client, "Kim Muster")
            continue
        # Jonas hat noch keinen Namen angegeben und sieht Erikas Angaben nicht.
        assert uebersicht(client) == {"namen": [], "vorschlaege": [], "beantwortet": []}
        nenne(client, "Kim Muster")
    for person, summe in ((ANMELDENAME, "10.00"), (GAST, "20.00")):
        als(client, person)
        [v] = uebersicht(client)["vorschlaege"]
        assert v["fluesse"] == [{"waehrung": "EUR", "hinein": summe, "heraus": "0.00"}]
        kennungen.append(v["kennung"])
    assert kennungen[0] == kennungen[1]  # Derselbe Text, trotzdem getrennte Antworten.
    meine = beantworte(client, neu(v, name="Geheimes Konto"))
    [name] = uebersicht(client)["namen"]

    als(client, ANMELDENAME)
    assert len(uebersicht(client)["vorschlaege"]) == 1
    assert client.post(f"{G}/{meine['id']}/rueckgaengig").status_code == 404
    assert client.delete(f"{G}/namen/{name['id']}").status_code == 404
    assert name not in client.get(f"{G}/namen").json()
    [v] = uebersicht(client)["vorschlaege"]
    fremd = {"kennung": v["kennung"], "antwort": "konto", "konto_id": meine["bankkonto_id"]}
    assert client.post(G, json=fremd).status_code == 404
    # Der Umsatz des sichtbaren Kontos verrät das Ziel nicht.
    [seiner] = [u for u in umsaetze(client)["umsaetze"] if u["betrag"] == "-20.00"]
    assert (seiner["zuordnung"]["art"], seiner["zuordnung"]["gegenkonto_id"]) == (
        "umschichtung",
        None,
    )


def test_sichtbares_konto_ohne_stand(umgebung: Umgebung) -> None:
    client = umgebung.client
    zu_zweit(client, "haushalt_gemeinsam")
    lies_ein(client, grundauszug().daten())
    v = vorschlag(client, "Revolut Anlagekonto")
    ziel = beantworte(client, neu(v, hauptkonto_id=None))["bankkonto_id"]
    angaben = {"art": "sparen", "name": "Geteilt", "sichtbar": True}
    assert client.put(f"{K}/bankkonten/{ziel}", json=angaben).status_code == 204
    assert konto(client, ziel)["umschichtungen"] != []
    als(client, GAST)
    # Jonas erfährt, dass der Stand fehlt, aber nichts über Umsätze
    # eines Kontos, das er nicht sieht.
    [sichtbar] = konten(client)
    assert (sichtbar["stand_fehlt"], sichtbar["umschichtungen"]) == (True, [])


def test_entfernen_einer_person(umgebung: Umgebung) -> None:
    client = umgebung.client
    zu_zweit(client, "haushalt_gemeinsam")
    als(client, GAST)
    lies_ein(client, grundauszug().zeile("-9.00", "To Robo portfolio").daten())
    nenne(client, "Jonas Muster")
    beantworte(client, neu(vorschlag(client, "Revolut Anlagekonto")))
    robo = vorschlag(client, "Revolut Robo-Portfolio")["kennung"]
    beantworte(client, {"kennung": robo, "antwort": "fremd"})
    als(client, ANMELDENAME)
    lies_ein(client, grundauszug().daten())
    nenne(client, "Erika Muster")
    meine = beantworte(client, neu(vorschlag(client, "Revolut Anlagekonto")))
    assert entferne(client, GAST).status_code == 200
    assert client.post("/api/schluesselwechsel/abschnitt").json()["laeuft"] is False
    with umgebung.fabrik() as session:
        assert session.scalar(select(func.count()).select_from(EigenerName)) == 1
        antworten = session.scalars(select(Gegenseite.antwort).order_by(Gegenseite.antwort)).all()
        assert antworten == ["konto", "konto"]
        assert set(session.scalars(select(Gegenseite.schluesselversion))) == {2}
    # Mit dem neuen Schlüssel erkennt das Programm die eigene Antwort weiter.
    danach = uebersicht(client)
    assert (danach["vorschlaege"], [b["id"] for b in danach["beantwortet"]]) == ([], [meine["id"]])
    assert danach["beantwortet"][0]["text"] == "Auf Anlagekonto · Von Anlagekonto"


def test_texte_und_namen_sind_verschluesselt_und_nirgends_im_protokoll(
    umgebung: Umgebung, client: TestClient, caplog: pytest.LogCaptureFixture
) -> None:
    caplog.set_level(logging.DEBUG)
    giro = neues_konto(client)
    neuer_umsatz(client, giro, "-10.00", gegenueber="Wolke Kuckuck")
    neuer_umsatz(client, giro, "-10.00", gegenueber=ANLAGE)
    nenne(client, "Wolke Kuckuck")
    for v in uebersicht(client)["vorschlaege"]:
        beantworte(client, {"kennung": v["kennung"], "antwort": "fremd"})
    klartexte = ("Wolke", "wolke kuckuck", ANLAGE, "anlagekonto")
    with umgebung.fabrik() as session:
        session.execute(text("SET CONSTRAINTS ALL IMMEDIATE"))
        for tabelle in ("gegenseite", "eigener_name", "audit_log"):
            inhalt = "".join(
                str(z)
                for z in session.execute(text(f"SELECT t::text FROM {tabelle} t"))  # noqa: S608
            )
            assert inhalt
            for klartext in klartexte:
                assert klartext not in inhalt
                assert klartext.encode().hex() not in inhalt
    assert not any(k in caplog.text for k in klartexte)


def test_nicht_angemeldet(client: TestClient) -> None:
    client.cookies.clear()
    assert client.get(G).status_code in (401, 403)
    assert client.get(f"{G}/namen").status_code in (401, 403)
    assert client.post(G, json={"kennung": "x", "antwort": "fremd"}).status_code in (401, 403)


# --- Menge --------------------------------------------------------------------------------------


def test_fuenfundzwanzigtausend_umsaetze(client: TestClient) -> None:
    """Vorschau, Einlesen mit Antwort, Übersicht und Rückgängig bei vielen Umsätzen."""
    bau = Auszugsbau("2020-01-01")
    texte = (ANLAGE, "Von Anlagekonto", "Umgetauscht in USD", "To Robo portfolio")
    for i in range(HOECHSTENS_ZEILEN):
        bau.uhr += timedelta(minutes=61)
        bau.zeile(f"{i % 7 - 3}.50", texte[i // 10 % 4] if i % 10 == 0 else f"Laden {i % 800}")
    daten = bau.daten()
    dauer: dict[str, float] = {}

    def gemessen(was: str, start: float) -> None:
        dauer[was] = round(time.monotonic() - start, 1)

    start = time.monotonic()
    vorschlaege = vorschau(client, daten)["gegenseiten"]
    gemessen("vorschau", start)
    assert sum(v["anzahl"] for v in vorschlaege) == HOECHSTENS_ZEILEN // 10
    start = time.monotonic()
    antwort = client.post(f"{K}/auszuege", json=anfrage(daten))
    gemessen("einlesen", start)
    assert antwort.status_code == 201, antwort.text
    start = time.monotonic()
    v = vorschlag(client, "Revolut Anlagekonto")
    gemessen("uebersicht", start)
    start = time.monotonic()
    ergebnis = beantworte(client, neu(v))
    gemessen("antworten", start)
    assert ergebnis["eingeordnet"] == v["anzahl"] == HOECHSTENS_ZEILEN // 20
    start = time.monotonic()
    plan = vorschau(client, daten)
    gemessen("zweite_vorschau", start)
    assert len(plan["gegenseiten"]) == len(vorschlaege) - 1
    start = time.monotonic()
    offene(client)
    gemessen("zuordnen", start)
    start = time.monotonic()
    assert nimm_zurueck(client, ergebnis["id"])["umsaetze"] == ergebnis["eingeordnet"]
    gemessen("rueckgaengig", start)
    logging.getLogger(__name__).info("Eigene Konten als Gegenseite: %s", dauer)
    # Ob das Buchen mit der Menge zu langsam wird, prüft tests/kern/ledger/test_abfrageplaene.py
    # ohne Uhr; diese Grenzen fangen nur grobe Ausreißer ab.
    grenzen = {"vorschau": 30, "zweite_vorschau": 30, "einlesen": 120}
    zu_langsam = {w: s for w, s in dauer.items() if s >= grenzen.get(w, 15)}
    assert not zu_langsam


def test_nichts_bleibt_liegen(umgebung: Umgebung, client: TestClient) -> None:
    """Was ein mitgenommener Umsatz vorher hatte, verschwindet, sobald es niemand mehr braucht."""
    giro = neues_konto(client)
    umsatz = neuer_umsatz(client, giro, "-10.00", gegenueber=ANLAGE)
    kategorie = kategorien(client)["Lebensmittel"]["id"]
    assert setze(client, umsatz, (kategorie, "-10.00")).status_code == 204
    beantworte(client, neu(vorschlag(client, "Revolut Anlagekonto")) | {"mitnehmen": True})
    with umgebung.fabrik() as session:
        assert session.scalar(select(func.count()).select_from(GegenseiteVorher)) == 1
    assert loese(client, umsatz) == 204
    with umgebung.fabrik() as session:
        assert session.scalar(select(func.count()).select_from(GegenseiteVorher)) == 0
    # Eine gelöste Umschichtung fragt nicht wieder; die Person hat für diesen Umsatz entschieden.
    assert uebersicht(client)["vorschlaege"] == []
