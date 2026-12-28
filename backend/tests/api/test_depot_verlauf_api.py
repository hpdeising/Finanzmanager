# SPDX-License-Identifier: AGPL-3.0-or-later
"""Wertverlauf aller Depots über die Schnittstelle (Fachkonzept Kap. 5.7, 10, 11.1, 12; E-83).

Alle Namen, Wertpapiere und Beträge sind erfunden. Gerechnet wird immer für heute, deshalb zählen
die Tage hier von heute zurück.
"""

import logging
import time
import uuid
from collections.abc import Iterator
from datetime import date, timedelta
from decimal import Decimal
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import Engine, event, func, insert, select, update

from app.kern.zeit import heute
from app.module.depot.db import DepotVorgang, KursZeile, WertpapierZeile
from tests.anmeldung import ANMELDENAME, richte_ein
from tests.api.test_depot_api import (
    AKTIE,
    WELT,
    P,
    angelegt,
    erfundene_isin,
    lies,
    neues_depot,
    neues_papier,
    sende,
    setze_kurs,
)
from tests.api.test_konten_api import offene_umgebung
from tests.api.test_rechte_api import GAST, als, zu_zweit
from tests.api.test_schluesselwechsel_api import Umgebung

W = f"{P}/dashboard"
KENNUNG = "depot.verlauf"


@pytest.fixture
def umgebung(app_engine: Engine, tmp_path: Path) -> Iterator[Umgebung]:
    with offene_umgebung(app_engine, tmp_path) as offen:
        yield offen


@pytest.fixture
def client(umgebung: Umgebung) -> TestClient:
    richte_ein(umgebung.client)
    return umgebung.client


def vor(tage: int) -> str:
    return (heute() - timedelta(days=tage)).isoformat()


def hole(client: TestClient, pfad: str) -> Any:
    antwort = client.get(f"{W}/{pfad}")
    assert antwort.status_code == 200, antwort.text
    assert antwort.headers["cache-control"] == "no-store"
    return antwort.json()


def linie(verlauf: Any, zeitraum: str) -> Any:
    [ergebnis] = [z for z in verlauf["linien"] if z["zeitraum"] == zeitraum]
    return ergebnis


def widgets(client: TestClient) -> list[tuple[str, str]]:
    return [(w["bereich"], w["kennung"]) for w in client.get("/api/dashboard").json()]


def kauf(client: TestClient, depot: str, papier: str, tage: int, **werte: str) -> str:
    return angelegt(sende(client, depot, "kauf", papier, tag=vor(tage), **werte))


def test_erscheint_erst_mit_einem_vorgang(client: TestClient) -> None:
    """Zwischen Aufgaben und Tabellen; ein stornierter Vorgang zählt nicht."""
    assert KENNUNG not in {k for _, k in widgets(client)}
    depot, papier = neues_depot(client), neues_papier(client)
    assert KENNUNG not in {k for _, k in widgets(client)}
    erster = kauf(client, depot, papier, 3, stueck="1", betrag="5.00")
    alle = widgets(client)
    stelle = alle.index(("verlauf", KENNUNG))
    assert {b for b, _ in alle[:stelle]} == {"aufgaben"}
    assert alle[stelle + 1][0] == "tabelle"
    assert client.post(f"{P}/vorgaenge/{erster}/storno").status_code in {200, 204}
    assert KENNUNG not in {k for _, k in widgets(client)}
    assert hole(client, "verlauf")["linien"] == []


def test_kopf_ist_die_summe_der_depots(client: TestClient) -> None:
    """Dasselbe Wertpapier in zwei Depots; ein Kurs, der älter als 31 Tage ist, zählt oben mit."""
    eins, zwei = neues_depot(client), neues_depot(client, "Spielgeld")
    welt, aktie = neues_papier(client), neues_papier(client, AKTIE, "Aktie", "aktie")
    kauf(client, eins, welt, 60, stueck="10", betrag="600.00", gebuehr="1.50")
    kauf(client, zwei, welt, 20, stueck="0.333", betrag="25.00")
    kauf(client, zwei, aktie, 50, stueck="2", betrag="90.00")
    setze_kurs(client, welt, vor(55), "61")
    setze_kurs(client, welt, vor(0), "70.01")
    setze_kurs(client, aktie, vor(40), "44")

    v = hole(client, "verlauf")
    depots = [lies(client, d, stichtag=vor(0)) for d in (eins, zwei)]
    assert [d["kurswert"] for d in depots] == ["700.10", "111.31"]
    # Im Test entstehen beide im selben Augenblick; ihre Reihenfolge ist dann nicht festgelegt.
    assert {d["id"]: d["kurswert"] for d in v["je_depot"]} == {eins: "700.10", zwei: "111.31"}
    assert v["summe"]["kurswert"] == "811.41"
    assert v["summe"]["einstand"] == "716.50"
    assert v["summe"]["gewinn"] == "94.91"
    assert v["summe"]["gewinn_prozent"]["anzeige"] == "13.2"
    assert (v["ohne_kurs"], v["alter_kurs"], v["stichtag"]) == ([], 1, vor(0))
    [vermoegen] = [
        z["betrag"] for z in client.get("/api/vermoegen").json()["zeilen"] if z["name"] == "Depot"
    ]
    assert vermoegen == v["summe"]["kurswert"]
    namen = hole(client, "depots")
    assert {d["id"]: d["name"] for d in namen} == {eins: "Altersvorsorge", zwei: "Spielgeld"}
    assert [d["id"] for d in namen] == [d["id"] for d in v["je_depot"]]


def test_linien_mit_luecke(client: TestClient) -> None:
    depot, papier = neues_depot(client), neues_papier(client)
    kauf(client, depot, papier, 50, stueck="2", betrag="20.00")
    setze_kurs(client, papier, vor(50), "11")
    setze_kurs(client, papier, vor(7), "12.5")
    v = hole(client, "verlauf")
    assert [z["zeitraum"] for z in v["linien"]] == ["halbjahr", "jahr", "gesamt"]
    halbjahr = linie(v, "halbjahr")
    assert halbjahr["punkte"] == linie(v, "jahr")["punkte"]
    assert [(p["tag"], p["kurswert"], p["einstand"]) for p in halbjahr["punkte"]] == [
        (vor(50), "22.00", "20.00"),
        (vor(49), "22.00", "20.00"),
        (vor(42), "22.00", "20.00"),
        (vor(35), "22.00", "20.00"),
        (vor(28), "22.00", "20.00"),
        (vor(21), "22.00", "20.00"),
        (vor(14), None, None),
        (vor(7), "25.00", "20.00"),
        (vor(0), "25.00", "20.00"),
    ]
    kennung = {"id": papier, "isin": WELT, "name": "Welt-Fonds", "art": "etf"}
    assert halbjahr["luecken"] == [{"papier": kennung, "ab": vor(14), "punkte": 1}]
    assert (halbjahr["ohne_kurs"], halbjahr["nachladbar"]) == ([], True)
    assert halbjahr["punkte"][-1]["gewinn"] == "5.00"
    assert halbjahr["punkte"][-1]["gewinn_prozent"]["anzeige"] == "25"


def test_papiere_ohne_kurs_mit_namen(
    umgebung: Umgebung, client: TestClient, caplog: pytest.LogCaptureFixture
) -> None:
    """Die Namen kommen erst mit dem Verlauf, auch ein nicht lesbarer, und in kein Protokoll."""
    caplog.set_level(logging.DEBUG)
    depot, fonds = neues_depot(client), neues_papier(client)
    anleihe = neues_papier(client, erfundene_isin(1), "Musteranleihe", "anleihe")
    unlesbar = neues_papier(client, AKTIE, "Unlesbar", "aktie")
    for papier in (fonds, anleihe, unlesbar):
        kauf(client, depot, papier, 14, stueck="1", betrag="10.00")
    setze_kurs(client, fonds, vor(0), "11")
    with umgebung.fabrik() as session, session.begin():
        session.execute(
            update(WertpapierZeile)
            .where(WertpapierZeile.id == uuid.UUID(unlesbar))
            .values(name=b"kaputt")
        )
    caplog.clear()
    v = hole(client, "verlauf")
    jahr = linie(v, "jahr")
    assert [(f["papier"]["name"], f["ab"], f["punkte"]) for f in jahr["luecken"]] == [
        ("Welt-Fonds", vor(14), 2)
    ]
    # Bei gleicher Zahl nach Namen; für den nicht lesbaren steht die ISIN.
    erwartet = [
        {"id": anleihe, "isin": erfundene_isin(1), "name": "Musteranleihe", "art": "anleihe"},
        {"id": unlesbar, "isin": AKTIE, "name": None, "art": "aktie"},
    ]
    assert [f["papier"] for f in jahr["ohne_kurs"]] == erwartet == v["ohne_kurs"]
    assert {(f["ab"], f["punkte"]) for f in jahr["ohne_kurs"]} == {(vor(14), 3)}
    assert "Welt-Fonds" not in client.get("/api/dashboard").text
    assert "Welt-Fonds" not in client.get(f"{W}/depots").text
    for wert in ("Welt-Fonds", "Musteranleihe", WELT, AKTIE, erfundene_isin(1)):
        assert wert not in caplog.text


def test_geschlossenes_depot_zaehlt_bis_zur_letzten_bewegung(client: TestClient) -> None:
    offen, zu = neues_depot(client), neues_depot(client, "Alt")
    papier = neues_papier(client)
    kauf(client, offen, papier, 28, stueck="1", betrag="10.00")
    kauf(client, zu, papier, 28, stueck="3", betrag="30.00")
    angelegt(sende(client, zu, "verkauf", papier, tag=vor(10), stueck="3", betrag="33.00"))
    schliessen = {"name": "Alt", "geschlossen_am": vor(9)}
    assert client.put(f"{P}/depots/{zu}", json=schliessen).status_code in {200, 204}
    setze_kurs(client, papier, vor(28), "10")
    v = hole(client, "verlauf")
    assert [p["kurswert"] for p in linie(v, "jahr")["punkte"]] == [
        "40.00",
        "40.00",
        "40.00",
        "10.00",
        "10.00",
    ]
    assert [d["id"] for d in hole(client, "depots")] == [offen]


@pytest.mark.parametrize("betriebsart", ["haushalt_gemeinsam", "haushalt_getrennt"])
def test_nur_die_eigenen_depots(umgebung: Umgebung, betriebsart: str) -> None:
    client = umgebung.client
    zu_zweit(client, betriebsart)
    depot, papier = neues_depot(client), neues_papier(client)
    kauf(client, depot, papier, 8, stueck="1", betrag="5.00")
    setze_kurs(client, papier, vor(8), "6")
    assert ("verlauf", KENNUNG) in widgets(client)
    als(client, GAST)
    assert ("verlauf", KENNUNG) not in widgets(client)
    assert hole(client, "depots") == []
    fremd = hole(client, "verlauf")
    assert (fremd["linien"], fremd["je_depot"], fremd["ohne_kurs"]) == ([], [], [])
    assert fremd["summe"]["kurswert"] == "0.00"
    # Auch mit einem eigenen Depot steckt nichts von der anderen Person darin.
    eigenes, eigenes_papier = neues_depot(client), neues_papier(client)
    kauf(client, eigenes, eigenes_papier, 1, stueck="1", betrag="2.00")
    setze_kurs(client, eigenes_papier, vor(1), "3")
    assert hole(client, "verlauf")["summe"]["kurswert"] == "3.00"
    als(client, ANMELDENAME)
    assert hole(client, "verlauf")["summe"]["kurswert"] == "6.00"


def test_ohne_anmeldung(umgebung: Umgebung) -> None:
    richte_ein(umgebung.client)
    umgebung.client.cookies.clear()
    for pfad in ("depots", "verlauf"):
        assert umgebung.client.get(f"{W}/{pfad}").status_code == 401


# --- Zeitmessung ----------------------------------------------------------------------------------


def test_drei_depots_mit_fuenftausend_vorgaengen(umgebung: Umgebung, client: TestClient) -> None:
    """60 Wertpapiere, 5.000 Vorgänge und Tageskurse über drei Jahre. Worauf die Übersicht wartet,
    ist je eine Abfrage: das Register mit seiner Bedingung und die Namen der Depots."""
    depots = [neues_depot(client, f"Depot {n}") for n in range(3)]
    papiere = [neues_papier(client, erfundene_isin(n), f"Papier {n}") for n in range(60)]
    ende = heute()
    vorgaenge = [
        {
            "depot_id": uuid.UUID(depots[n % 3]),
            "wertpapier_id": uuid.UUID(papiere[n % 60]),
            "art": "verkauf" if n // 60 % 5 == 4 else "kauf",
            "tag": ende - timedelta(days=(5_000 - n) * 1_095 // 5_000),
            "laufnummer": n + 1,
            "stueck": Decimal("1.25"),
            "betrag": Decimal("12.34"),
            "gebuehr": Decimal(0),
            "steuer": Decimal(0),
        }
        for n in range(5_000)
    ]
    kurse = [
        {
            "wertpapier_id": uuid.UUID(p),
            "tag": ende - timedelta(days=tag),
            "kurs": Decimal(10) + Decimal(tag) / 100,
        }
        for p in papiere
        for tag in range(1_096)
    ]
    with umgebung.fabrik() as session, session.begin():
        session.execute(insert(DepotVorgang), vorgaenge)
        session.execute(insert(KursZeile), kurse)
        assert session.scalar(select(func.count()).select_from(KursZeile)) == 65_760

    beginn = time.perf_counter()
    assert ("verlauf", KENNUNG) in widgets(client)
    assert len(hole(client, "depots")) == 3
    platz = time.perf_counter()
    v = hole(client, "verlauf")
    fertig = time.perf_counter()

    assert len(linie(v, "gesamt")["punkte"]) in {37, 38}
    for z in v["linien"]:
        assert (z["luecken"], z["ohne_kurs"]) == ([], [])
        werte = {k: w for k, w in z["punkte"][-1].items() if k != "tag"}
        assert werte == v["summe"]
    assert platz - beginn < 1
    assert fertig - platz < 5


def test_die_namen_brauchen_keine_vorgaenge(umgebung: Umgebung, client: TestClient) -> None:
    """Was den Platz bestimmt, liest weder Vorgänge noch Kurse, gleich wie viele es gibt."""
    depot, papier = neues_depot(client), neues_papier(client)
    kauf(client, depot, papier, 8, stueck="1", betrag="5.00")
    befehle: list[str] = []

    def merke(_c: object, _k: object, befehl: str, *_: object) -> None:
        befehle.append(befehl)

    maschine = umgebung.fabrik.kw["bind"]
    event.listen(maschine, "before_cursor_execute", merke)
    try:
        hole(client, "depots")
    finally:
        event.remove(maschine, "before_cursor_execute", merke)
    assert any("FROM depot" in b for b in befehle)
    assert not any("depot_vorgang" in b or "FROM kurs" in b for b in befehle)


def test_datum_der_punkte_ist_immer_im_zeitraum(client: TestClient) -> None:
    depot, papier = neues_depot(client), neues_papier(client)
    kauf(client, depot, papier, 900, stueck="1", betrag="5.00")
    v = hole(client, "verlauf")
    for z, tage in (("halbjahr", 185), ("jahr", 367), ("gesamt", 900)):
        punkte = [date.fromisoformat(p["tag"]) for p in linie(v, z)["punkte"]]
        assert punkte == sorted(punkte)
        assert (punkte[0] >= heute() - timedelta(days=tage), punkte[-1]) == (True, heute())
        # Ohne einen einzigen Kurs ist alles Lücke, und das Widget nennt das Wertpapier.
        assert all(p["kurswert"] is None for p in linie(v, z)["punkte"])
        assert (linie(v, z)["luecken"], len(linie(v, z)["ohne_kurs"])) == ([], 1)
