# SPDX-License-Identifier: AGPL-3.0-or-later
"""Auszüge mit Vorlage über die Schnittstelle (Fachkonzept Kap. 4.5, 5.7, 8, 11.1; E-74).

Alle Kürzel, Wertpapiere und Beträge sind erfunden; das Länderkürzel ZZ ist nicht vergeben.
"""

import base64
import logging
import time
from collections.abc import Callable, Iterator, Sequence
from datetime import datetime, timedelta
from decimal import Decimal
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import Engine, func, select, text

from app.kern.audit import AuditEintrag
from app.kern.ledger import Buchung
from app.module.depot.db import AuszugskuerzelZeile, DepotVorgang
from tests.anmeldung import ANMELDENAME, richte_ein
from tests.api.test_depot_api import (
    AKTIE,
    WELT,
    P,
    angelegt,
    lies,
    neues_depot,
    neues_papier,
    sende,
)
from tests.api.test_konten_api import offene_umgebung
from tests.api.test_rechte_api import GAST, als, zu_zweit
from tests.api.test_schluesselwechsel_api import Umgebung, entferne, zu_dritt
from tests.exceldatei import (
    MIT_PASSWORT,
    Blatt,
    Roh,
    Zelle,
    aufgeteilt,
    mappe,
    nicht_aufgeteilt,
)
from tests.module.depot.test_auszug_revolut import KOPF

ZEILE = "{zeit},{kuerzel},{art},{stueck},EUR {preis},EUR {gesamt},EUR,1.0000"
KAUF_1 = "2025-03-03T09:15:00.123456Z,ABCD,BUY - MARKET,0.50000000,EUR 10.00,EUR 5,EUR,1.0000"
KAUF_2 = "2025-03-04T09:15:00.123Z,WXYZ,BUY - MARKET,0.20000000,USD 25.00,USD 6.10,USD,1.1000"
KAUF_3 = "2025-03-04T14:15:00Z,ABCD,BUY - MARKET,1,EUR 10.00,EUR 10.00,EUR,1.0000"
VERKAUF = "2025-03-05T09:15:00Z,ABCD,SELL - MARKET,0.25,EUR 12.00,EUR 2.50,EUR,1.0000"
DIVIDENDE = "2025-03-06T09:15:00Z,WXYZ,DIVIDEND,,,USD 1.10,USD,1.1000"
EINZAHLUNG = "2025-03-01T09:15:00Z,,CASH TOP-UP,,,EUR 100,EUR,1.0000"
AUSZAHLUNG = "2025-03-07T09:15:00Z,,CASH WITHDRAWAL,,,EUR -20,EUR,1.0000"
UNBEKANNT = "2025-03-07T10:15:00Z,ABCD,BUY - LIMIT,1,EUR 10.00,EUR 10.00,EUR,1.0000"
KAPUTT = "2025-03-07T11:15:00Z,ABCD,BUY - MARKET,1,USD 10.00,EUR 10.00,EUR,1.0000"
ALLE = (EINZAHLUNG, KAUF_1, KAUF_2, KAUF_3, VERKAUF, DIVIDENDE, AUSZAHLUNG, UNBEKANNT, KAPUTT)


@pytest.fixture
def umgebung(app_engine: Engine, tmp_path: Path) -> Iterator[Umgebung]:
    with offene_umgebung(app_engine, tmp_path) as offen:
        yield offen


@pytest.fixture
def client(umgebung: Umgebung) -> TestClient:
    richte_ein(umgebung.client)
    return umgebung.client


def datei(zeilen: Sequence[str]) -> dict[str, Any]:
    inhalt = "\n".join((KOPF, *zeilen, "")).encode()
    return {"vorlage": "revolut", "datei": base64.b64encode(inhalt).decode()}


def ansehen(client: TestClient, depot: str, zeilen: Sequence[str]) -> Any:
    antwort = client.post(f"{P}/depots/{depot}/auszug/vorschau", json=datei(zeilen))
    assert antwort.status_code == 200, antwort.text
    assert antwort.headers["cache-control"] == "no-store"
    return antwort.json()


def uebernimm(
    client: TestClient, depot: str, zeilen: Sequence[str], wahl: Sequence[dict[str, Any] | int]
) -> Any:
    gewaehlt = [{"nummer": w} if isinstance(w, int) else w for w in wahl]
    return client.post(f"{P}/depots/{depot}/auszug", json=datei(zeilen) | {"zeilen": gewaehlt})


def ordne_zu(client: TestClient, kuerzel: str, papier: str | None) -> None:
    antwort = client.put(
        f"{P}/auszuege/kuerzel",
        json={"vorlage": "revolut", "kuerzel": kuerzel, "wertpapier_id": papier},
    )
    assert antwort.status_code == 200, antwort.text
    assert antwort.json() == {"wertpapier_id": papier}


def staende(vorschau: Any) -> dict[int, str]:
    return {z["nummer"]: z["stand"] for z in vorschau["zeilen"]}


def neue(vorschau: Any) -> list[int]:
    return [nummer for nummer, stand in staende(vorschau).items() if stand == "neu"]


def bestand(vorschau_bestand: Any) -> dict[str, tuple[str, str | None]]:
    return {b["wertpapier_id"]: (b["vorher"], b["nachher"]) for b in vorschau_bestand}


@pytest.fixture
def eingerichtet(client: TestClient) -> tuple[str, str, str]:
    """Depot und je ein Wertpapier für ABCD und WXYZ."""
    depot, welt = neues_depot(client), neues_papier(client)
    aktie = neues_papier(client, AKTIE, "Test AG", "aktie")
    ordne_zu(client, "ABCD", welt)
    ordne_zu(client, "WXYZ", aktie)
    return depot, welt, aktie


# --- Erkennen und zuordnen ----------------------------------------------------------------------


def test_vorlage_wird_erkannt(client: TestClient) -> None:
    def erkenne(inhalt: bytes) -> Any:
        return client.post(
            f"{P}/auszuege/erkennen", json={"datei": base64.b64encode(inhalt).decode()}
        )

    assert erkenne(f"{KOPF}\n".encode()).json() == {"vorlage": "revolut"}
    assert erkenne(b"Datum;ISIN\n").json() == {"vorlage": None}
    for unlesbar in (b"PK\x03\x04" + b"\x00" * 50, MIT_PASSWORT):
        assert erkenne(unlesbar).status_code == 422
    assert erkenne(b"x" * (5 * 1024 * 1024 + 1)).status_code == 413


def test_kuerzel_neu_anlegen_aendern_und_entfernen(client: TestClient) -> None:
    depot = neues_depot(client)
    vorschau = ansehen(client, depot, [KAUF_1, KAUF_2, KAUF_3])
    assert vorschau["kuerzel"] == [
        {"kuerzel": "ABCD", "wertpapier_id": None, "zeilen": 2, "waehrungen": ["EUR"]},
        {"kuerzel": "WXYZ", "wertpapier_id": None, "zeilen": 1, "waehrungen": ["USD"]},
    ]
    assert set(staende(vorschau).values()) == {"ohne_wertpapier"}

    grund = {"vorlage": "revolut", "kuerzel": "ABCD"}
    neu = {"isin": WELT, "name": "Welt-Fonds", "art": "etf"}
    antwort = client.put(f"{P}/auszuege/kuerzel", json=grund | {"neu": neu})
    papier = antwort.json()["wertpapier_id"]
    assert ansehen(client, depot, [KAUF_1])["kuerzel"][0]["wertpapier_id"] == papier
    # Dieselbe ISIN noch einmal anzulegen geht nicht; das vorhandene Wertpapier lässt sich wählen.
    doppelt = client.put(f"{P}/auszuege/kuerzel", json=grund | {"kuerzel": "WXYZ", "neu": neu})
    assert doppelt.status_code == 409
    ordne_zu(client, "WXYZ", papier)
    aktie = neues_papier(client, AKTIE, "Test AG", "aktie")
    ordne_zu(client, "ABCD", aktie)
    kuerzel = ansehen(client, depot, [KAUF_1, KAUF_2])["kuerzel"]
    assert [k["wertpapier_id"] for k in kuerzel] == [aktie, papier]
    ordne_zu(client, "ABCD", None)
    ordne_zu(client, "ABCD", None)
    assert ansehen(client, depot, [KAUF_1])["kuerzel"][0]["wertpapier_id"] is None
    beides = grund | {"neu": neu, "wertpapier_id": aktie}
    assert client.put(f"{P}/auszuege/kuerzel", json=beides).status_code == 422
    # Mit dem Wertpapier verschwindet die Zuordnung.
    assert client.delete(f"{P}/wertpapiere/{papier}").status_code == 204
    assert ansehen(client, depot, [KAUF_2])["kuerzel"][0]["wertpapier_id"] is None


# --- Vorschau und Übernahme ---------------------------------------------------------------------


def test_vorschau_zaehlt_jede_zeile(client: TestClient, eingerichtet: tuple[str, str, str]) -> None:
    depot, welt, aktie = eingerichtet
    vorschau = ansehen(client, depot, ALLE)
    assert staende(vorschau) == dict.fromkeys(range(3, 8), "neu")
    assert [f["nummer"] for f in vorschau["fehler"]] == [10]
    assert vorschau["ein_auszahlungen"] == 2
    assert vorschau["unbekannt"] == [{"art": "BUY - LIMIT", "anzahl": 1}]
    assert bestand(vorschau["bestand"]) == {welt: ("0", "1.25"), aktie: ("0", "0.2")}
    [dollar] = [z for z in vorschau["zeilen"] if z["nummer"] == 4]
    assert (dollar["gesamt"], dollar["betrag"], dollar["gebuehr"]) == ("5.55", "4.55", "1.00")
    assert (dollar["fremdwaehrung"], dollar["umrechnungskurs"]) == ("USD", "1.1")


def test_uebernahme_und_betraege(client: TestClient, eingerichtet: tuple[str, str, str]) -> None:
    """Verkauf: 0,25 mal 12 sind 3,00, gutgeschrieben 2,50, also Gebühr 0,50."""
    depot, welt, aktie = eingerichtet
    antwort = uebernimm(client, depot, ALLE, [3, 4, 5, 6, 7])
    assert (antwort.status_code, antwort.json()) == (201, {"anzahl": 5})
    daten = lies(client, depot)
    assert [(v["tag"], v["art"], v["geldfluss"]) for v in daten["vorgaenge"]] == [
        ("2025-03-06", "ausschuettung", "1.00"),
        ("2025-03-05", "verkauf", "2.50"),
        ("2025-03-04", "kauf", "-10.00"),
        ("2025-03-04", "kauf", "-5.55"),
        ("2025-03-03", "kauf", "-5.00"),
    ]
    kauf, verkauf = daten["vorgaenge"][3], daten["vorgaenge"][1]
    assert (kauf["betrag"], kauf["gebuehr"]) == ("4.55", "1.00")
    assert (kauf["fremdwaehrung"], kauf["umrechnungskurs"]) == ("USD", "1.1")
    assert (verkauf["betrag"], verkauf["gebuehr"]) == ("3.00", "0.50")
    assert {p["wertpapier_id"]: p["stueck"] for p in daten["positionen"]} == {
        welt: "1.25",
        aktie: "0.2",
    }


def test_gebuehr_abwaehlen(client: TestClient, eingerichtet: tuple[str, str, str]) -> None:
    depot = eingerichtet[0]
    antwort = uebernimm(client, depot, [KAUF_2], [{"nummer": 2, "ohne_gebuehr": True}])
    assert antwort.status_code == 201
    [kauf] = lies(client, depot)["vorgaenge"]
    assert (kauf["betrag"], kauf["gebuehr"], kauf["geldfluss"]) == ("5.55", "0.00", "-5.55")
    # Auch ohne die Gebühr ist es dieselbe Zeile.
    assert staende(ansehen(client, depot, [KAUF_2])) == {2: "vorhanden"}


def test_alle_oder_keine(
    umgebung: Umgebung, client: TestClient, eingerichtet: tuple[str, str, str]
) -> None:
    depot = eingerichtet[0]
    zeilen = [KAUF_1, VERKAUF.replace("0.25", "2")]
    vorschau = ansehen(client, depot, zeilen)
    assert vorschau["bestand"][0]["nachher"] is None
    assert vorschau["bestand"][0]["ueberschritten_am"] == "2025-03-05"
    antwort = uebernimm(client, depot, zeilen, [2, 3])
    assert antwort.status_code == 409
    assert lies(client, depot)["vorgaenge"] == []
    with umgebung.fabrik() as session:
        assert session.scalar(select(func.count()).select_from(Buchung)) == 0


@pytest.mark.parametrize("wahl", [[], [99], [2, 2], [10], [9]])
def test_nur_zeilen_der_vorschau(
    client: TestClient, eingerichtet: tuple[str, str, str], wahl: list[int]
) -> None:
    """Zeile 9 hat eine unbekannte Art, Zeile 10 einen Fehler, Zeile 99 gibt es nicht."""
    assert uebernimm(client, eingerichtet[0], ALLE, wahl).status_code == 422


def test_uebersprungenes_kuerzel(client: TestClient, eingerichtet: tuple[str, str, str]) -> None:
    depot = eingerichtet[0]
    ordne_zu(client, "WXYZ", None)
    vorschau = ansehen(client, depot, [KAUF_1, KAUF_2])
    assert staende(vorschau) == {2: "neu", 3: "ohne_wertpapier"}
    assert uebernimm(client, depot, [KAUF_1, KAUF_2], [2, 3]).status_code == 422
    assert uebernimm(client, depot, [KAUF_1, KAUF_2], [2]).status_code == 201


def test_bestand_folgt_der_auswahl(client: TestClient, eingerichtet: tuple[str, str, str]) -> None:
    depot, welt, aktie = eingerichtet
    angelegt(sende(client, depot, "kauf", welt, tag="2025-03-01", stueck="3", betrag="30.00"))

    def danach(wahl: list[int]) -> Any:
        antwort = client.post(
            f"{P}/depots/{depot}/auszug/bestand",
            json=datei(ALLE) | {"zeilen": [{"nummer": n} for n in wahl]},
        )
        assert antwort.status_code == 200, antwort.text
        return bestand(antwort.json())

    assert danach([]) == {welt: ("3", "3")}
    assert danach([3, 4]) == {welt: ("3", "3.5"), aktie: ("0", "0.2")}
    assert danach([6]) == {welt: ("3", "2.75")}


# --- Erneutes Einlesen --------------------------------------------------------------------------


def test_ueberlappendes_einlesen(client: TestClient, eingerichtet: tuple[str, str, str]) -> None:
    depot, welt, aktie = eingerichtet
    assert uebernimm(client, depot, [KAUF_1, KAUF_2], [2, 3]).status_code == 201
    vorschau = ansehen(client, depot, ALLE)
    assert staende(vorschau) == {3: "vorhanden", 4: "vorhanden", 5: "neu", 6: "neu", 7: "neu"}
    assert bestand(vorschau["bestand"]) == {welt: ("0.5", "1.25"), aktie: ("0.2", "0.2")}
    # Ohne ausdrücklichen Wunsch kommt eine Zeile nicht zweimal, auch bei alter Vorschau.
    assert uebernimm(client, depot, ALLE, [3, 5]).status_code == 409
    assert uebernimm(client, depot, ALLE, neue(vorschau)).status_code == 201
    assert set(staende(ansehen(client, depot, ALLE)).values()) == {"vorhanden"}
    assert len(lies(client, depot)["vorgaenge"]) == 5
    nochmal = uebernimm(client, depot, ALLE, [{"nummer": 3, "nochmal": True}])
    assert nochmal.status_code == 201


def test_zuordnung_aendern_macht_nichts_neu(
    client: TestClient, eingerichtet: tuple[str, str, str]
) -> None:
    depot, _, aktie = eingerichtet
    assert uebernimm(client, depot, [KAUF_1], [2]).status_code == 201
    for papier in (aktie, None):
        ordne_zu(client, "ABCD", papier)
        assert staende(ansehen(client, depot, [KAUF_1])) == {2: "vorhanden"}


def test_mehrere_gleiche_kaeufe_am_tag_sind_keine_dubletten(
    client: TestClient, eingerichtet: tuple[str, str, str]
) -> None:
    """Auch völlig gleiche Zeilen zählen einzeln."""
    depot = eingerichtet[0]
    spaeter = KAUF_3.replace("14:15", "15:15")
    assert staende(ansehen(client, depot, [KAUF_3, KAUF_3, spaeter])) == dict.fromkeys(
        (2, 3, 4), "neu"
    )
    assert uebernimm(client, depot, [KAUF_3, spaeter], [2, 3]).status_code == 201
    assert staende(ansehen(client, depot, [KAUF_3, KAUF_3, spaeter])) == {
        2: "vorhanden",
        3: "neu",
        4: "vorhanden",
    }


def test_von_hand_erfasst_ist_eine_moegliche_dublette(
    client: TestClient, eingerichtet: tuple[str, str, str]
) -> None:
    """Es zählt, was abgebucht wurde; ein Vorgang von Hand steht nur für eine Zeile."""
    depot, welt, _ = eingerichtet
    angelegt(sende(client, depot, "kauf", welt, tag="2025-03-04", stueck="1", betrag="10.00"))
    spaeter = KAUF_3.replace("14:15", "15:15")
    vorschau = ansehen(client, depot, [KAUF_3, spaeter])
    assert staende(vorschau) == {2: "moegliche_dublette", 3: "neu"}
    assert bestand(vorschau["bestand"]) == {welt: ("1", "2")}
    assert uebernimm(client, depot, [KAUF_3, spaeter], [2, 3]).status_code == 201


def test_storno_kommt_nicht_zurueck_und_korrektur_bleibt_erkannt(
    client: TestClient, eingerichtet: tuple[str, str, str]
) -> None:
    depot, welt, _ = eingerichtet
    zeilen = [KAUF_1, KAUF_3]
    assert uebernimm(client, depot, zeilen, [2, 3]).status_code == 201
    dritter, erster = (v["id"] for v in lies(client, depot)["vorgaenge"])
    assert client.post(f"{P}/vorgaenge/{erster}/storno").status_code == 204
    neu = {"art": "kauf", "wertpapier_id": welt, "stueck": "2", "betrag": "10.00"}
    # Erst am selben Tag, dann an einem anderen: Die Zeile bleibt beide Male erkannt.
    for tag in ("2025-03-04", "2025-03-02"):
        antwort = client.put(f"{P}/vorgaenge/{dritter}", json=neu | {"tag": tag})
        assert antwort.status_code == 200, antwort.text
        dritter = antwort.json()["id"]
        assert staende(ansehen(client, depot, zeilen)) == {2: "vorhanden", 3: "vorhanden"}


def test_merkmal_gilt_je_depot(client: TestClient, eingerichtet: tuple[str, str, str]) -> None:
    assert uebernimm(client, eingerichtet[0], [KAUF_1], [2]).status_code == 201
    zweites = neues_depot(client, "Zweites")
    assert staende(ansehen(client, zweites, [KAUF_1])) == {2: "neu"}


def test_reihenfolge_am_tag_folgt_der_uhrzeit(
    client: TestClient, eingerichtet: tuple[str, str, str]
) -> None:
    """Der Kauf vom Morgen kommt erst mit dem zweiten Auszug, gilt aber vor dem Verkauf."""
    depot, welt, _ = eingerichtet
    vorrat = ZEILE.format(
        zeit="2025-03-01T08:00:00Z", kuerzel="ABCD", art="BUY - MARKET", stueck=1, preis=1, gesamt=1
    )
    morgens, mittags, abends = (
        ZEILE.format(
            zeit=f"2025-03-04T{stunde}:00:00Z",
            kuerzel="ABCD",
            art=art,
            stueck=stueck,
            preis="10.00",
            gesamt=f"{stueck}0.00",
        )
        for stunde, art, stueck in (
            ("08", "BUY - MARKET", 2),
            ("12", "SELL - MARKET", 1),
            ("18", "BUY - MARKET", 4),
        )
    )
    alle = [abends, mittags, morgens, vorrat]  # die neueste Zeile oben
    assert uebernimm(client, depot, alle, [2, 3, 5]).status_code == 201
    angelegt(sende(client, depot, "kauf", welt, tag="2025-03-04", stueck="8", betrag="80.00"))
    assert uebernimm(client, depot, alle, [4]).status_code == 201
    daten = lies(client, depot)
    # Der Vorgang von Hand behält seinen Platz zwischen ihnen.
    assert [v["stueck"] for v in reversed(daten["vorgaenge"])] == ["1", "2", "1", "8", "4"]
    verkauf = next(v for v in daten["vorgaenge"] if v["art"] == "verkauf")
    assert client.post(f"{P}/vorgaenge/{verkauf['id']}/storno").status_code == 204


def test_bestand_reicht_erst_mit_dem_kauf_vom_morgen(
    client: TestClient, eingerichtet: tuple[str, str, str]
) -> None:
    """Kauf und Verkauf am selben Tag, in der Datei verkehrt herum."""
    depot = eingerichtet[0]
    kauf = KAUF_3.replace("14:15", "08:00")
    verkauf = VERKAUF.replace("2025-03-05T09:15", "2025-03-04T09:15")
    assert uebernimm(client, depot, [verkauf, kauf], [2, 3]).status_code == 201


# --- Personen, Verschlüsselung, Größe -----------------------------------------------------------


@pytest.mark.parametrize("betriebsart", ["haushalt_gemeinsam", "haushalt_getrennt"])
def test_niemand_nutzt_zuordnungen_einer_anderen_person(
    umgebung: Umgebung, betriebsart: str
) -> None:
    client = umgebung.client
    zu_zweit(client, betriebsart)
    als(client, ANMELDENAME)
    depot, papier = neues_depot(client), neues_papier(client)
    ordne_zu(client, "ABCD", papier)

    als(client, GAST)
    fremd = {"vorlage": "revolut", "kuerzel": "ABCD", "wertpapier_id": papier}
    assert client.put(f"{P}/auszuege/kuerzel", json=fremd).status_code == 404
    for weg in ("/vorschau", "/bestand", ""):
        rumpf = datei([KAUF_1]) | ({} if weg == "/vorschau" else {"zeilen": [{"nummer": 2}]})
        assert client.post(f"{P}/depots/{depot}/auszug{weg}", json=rumpf).status_code == 404
    eigenes = neues_depot(client, "Eigenes")
    assert ansehen(client, eigenes, [KAUF_1])["kuerzel"][0]["wertpapier_id"] is None
    # Dasselbe Kürzel darf bei jeder Person etwas anderes heißen.
    ordne_zu(client, "ABCD", neues_papier(client, AKTIE, "Test AG", "aktie"))

    als(client, ANMELDENAME)
    assert ansehen(client, depot, [KAUF_1])["kuerzel"][0]["wertpapier_id"] == papier
    assert uebernimm(client, depot, [KAUF_1], [2]).status_code == 201

    als(client, GAST)
    assert staende(ansehen(client, eigenes, [KAUF_1])) == {2: "neu"}


def test_schluesselwechsel_behaelt_merkmale_und_kuerzel(umgebung: Umgebung) -> None:
    zu_dritt(umgebung)
    client = umgebung.client
    depot, papier = neues_depot(client), neues_papier(client)
    ordne_zu(client, "ABCD", papier)
    assert uebernimm(client, depot, [KAUF_1], [2]).status_code == 201
    assert entferne(client, "jonas").status_code in {200, 204}
    als(client, ANMELDENAME)
    vorschau = ansehen(client, depot, [KAUF_1, KAUF_3])
    assert staende(vorschau) == {2: "vorhanden", 3: "neu"}
    assert vorschau["kuerzel"][0]["wertpapier_id"] == papier


def test_nichts_im_klartext_und_nichts_im_protokoll(
    umgebung: Umgebung,
    client: TestClient,
    eingerichtet: tuple[str, str, str],
    caplog: pytest.LogCaptureFixture,
) -> None:
    depot = eingerichtet[0]
    with caplog.at_level(logging.DEBUG):
        ansehen(client, depot, ALLE)
        assert uebernimm(client, depot, ALLE, [3, 4]).status_code == 201
        assert uebernimm(client, depot, ALLE, [3, 4]).status_code == 409
    geheim = ("ABCD", "WXYZ", "09:15:00", "BUY - MARKET")
    assert not any(wort in caplog.text for wort in (*geheim, WELT, AKTIE, "5.55"))
    with umgebung.fabrik() as session:
        merkmale = session.scalars(select(DepotVorgang.merkmal)).all()
        kuerzel = session.scalars(select(AuszugskuerzelZeile.kuerzel)).all()
        assert (len(merkmale), len(kuerzel)) == (2, 2)
        for inhalt in (*merkmale, *kuerzel):
            assert inhalt is not None
            assert not any(wort.encode() in inhalt for wort in geheim)
        # Das Audit-Log schreibt am Ende der Transaktion; in dieser hier vorgezogen.
        session.execute(text("SET CONSTRAINTS ALL IMMEDIATE"))
        eintraege = session.scalars(select(AuditEintrag)).all()
        protokoll = " ".join(f"{e.entitaet_typ} {e.felder}" for e in eintraege)
    assert "auszug_kuerzel" in protokoll
    assert not any(wort in protokoll for wort in geheim)


def test_fuenftausend_zeilen(client: TestClient, eingerichtet: tuple[str, str, str]) -> None:
    """Vorschau, Übernahme und erneute Vorschau bleiben in erträglicher Zeit."""
    depot, welt, _ = eingerichtet
    beginn = datetime(2020, 1, 1, 8)  # noqa: DTZ001 - nur zum Schreiben der Zeilen
    zeilen = [
        ZEILE.format(
            zeit=f"{(beginn + timedelta(hours=7 * i)).isoformat()}Z",
            kuerzel="ABCD",
            art="SELL - MARKET" if i % 10 == 9 else "BUY - MARKET",
            stueck="0.50000000",
            preis="10.00",
            gesamt="5.00",
        )
        for i in range(5_000)
    ]
    start = time.monotonic()
    vorschau = ansehen(client, depot, zeilen)
    nach_vorschau = time.monotonic()
    assert uebernimm(client, depot, zeilen, neue(vorschau)).json() == {"anzahl": 5_000}
    nach_uebernahme = time.monotonic()
    assert set(staende(ansehen(client, depot, zeilen)).values()) == {"vorhanden"}
    ende = time.monotonic()
    zeiten = nach_vorschau - start, nach_uebernahme - nach_vorschau, ende - nach_uebernahme
    logging.getLogger(__name__).info("Vorschau, Übernahme, erneut: %.1f s, %.1f s, %.1f s", *zeiten)
    [position] = lies(client, depot)["positionen"]
    assert (position["wertpapier_id"], Decimal(position["stueck"])) == (welt, Decimal(2_000))
    # Großzügige Grenzen: Sie fangen eine Rechnung ab, die mit den Zeilen quadratisch wächst.
    assert zeiten[0] < 15
    assert zeiten[1] < 45
    assert zeiten[2] < 15


# --- Aus Excel (E-79) ---------------------------------------------------------------------------


def als_csv(zeilen: Sequence[str]) -> bytes:
    return "\n".join((KOPF, *zeilen, "")).encode()


def umgewandelt(zeilen: Sequence[str]) -> bytes:
    def wandle(spalte: str, text: str) -> Zelle:
        return Roh(repr(float(text))) if spalte in ("Quantity", "FX Rate") else text

    return aufgeteilt(als_csv(zeilen), wandle=wandle)


@pytest.mark.parametrize("fall", [nicht_aufgeteilt, None])
@pytest.mark.parametrize("excel_zuerst", [False, True])
def test_derselbe_auszug_als_csv_und_aus_excel(
    client: TestClient,
    eingerichtet: tuple[str, str, str],
    fall: Callable[[bytes], bytes] | None,
    *,
    excel_zuerst: bool,
) -> None:
    depot, *_ = eingerichtet
    dateien = [als_csv(ALLE), fall(als_csv(ALLE)) if fall else umgewandelt(ALLE)]
    if excel_zuerst:
        dateien.reverse()

    def sende_datei(pfad: str, inhalt: bytes, **mehr: Any) -> Any:
        eingabe = {"vorlage": "revolut", "datei": base64.b64encode(inhalt).decode()} | mehr
        antwort = client.post(f"{P}/{pfad}", json=eingabe)
        assert antwort.status_code < 300, antwort.text
        return antwort.json()

    erste, zweite = (sende_datei(f"depots/{depot}/auszug/vorschau", d) for d in dateien)
    assert erste == zweite
    zeilen = [{"nummer": n} for n in neue(erste)]
    assert sende_datei(f"depots/{depot}/auszug", dateien[0], zeilen=zeilen) == {"anzahl": 5}
    danach = sende_datei(f"depots/{depot}/auszug/vorschau", dateien[1])
    assert set(staende(danach).values()) == {"vorhanden"}


def test_blatt_waehlen(client: TestClient, eingerichtet: tuple[str, str, str]) -> None:
    depot, *_ = eingerichtet
    zeilen = [z.split(",") for z in als_csv([KAUF_1]).decode().splitlines()]
    inhalt = base64.b64encode(mappe(Blatt(zeilen, "Eins"), Blatt(zeilen, "Zwei"))).decode()
    eingabe: dict[str, Any] = {"vorlage": "revolut", "datei": inhalt}
    pfad = f"{P}/depots/{depot}/auszug/vorschau"
    antwort = client.post(pfad, json=eingabe)
    assert (antwort.status_code, "Wähle das Blatt" in antwort.json()["detail"]) == (422, True)
    assert neue(client.post(pfad, json=eingabe | {"blatt": 2}).json()) == [2]
    assert client.post(pfad, json=eingabe | {"blatt": 3}).status_code == 422
    erkannt = client.post(f"{P}/auszuege/erkennen", json={"datei": inhalt, "blatt": 1})
    assert erkannt.json() == {"vorlage": "revolut"}


def test_fuenftausend_zeilen_aus_excel(
    client: TestClient, eingerichtet: tuple[str, str, str]
) -> None:
    depot, *_ = eingerichtet
    beginn = datetime(2020, 1, 1, 8)  # noqa: DTZ001 - nur zum Schreiben der Zeilen
    zeilen = [
        ZEILE.format(
            zeit=f"{(beginn + timedelta(hours=7 * i)).isoformat()}Z",
            kuerzel="ABCD",
            art="BUY - MARKET",
            stueck="0.50000000",
            preis="10.00",
            gesamt="5.00",
        )
        for i in range(5_000)
    ]
    inhalt = base64.b64encode(umgewandelt(zeilen)).decode()
    start = time.monotonic()
    antwort = client.post(
        f"{P}/depots/{depot}/auszug/vorschau", json={"vorlage": "revolut", "datei": inhalt}
    )
    dauer = time.monotonic() - start
    logging.getLogger(__name__).info("Vorschau aus Excel: %.1f s", dauer)
    assert len(neue(antwort.json())) == 5_000
    assert dauer < 20
