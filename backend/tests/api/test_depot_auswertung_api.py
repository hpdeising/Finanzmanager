# SPDX-License-Identifier: AGPL-3.0-or-later
"""Ein Depot über die Schnittstelle auswerten (Fachkonzept Kap. 4.5, 5.7, 11.1, 12; E-82).

Alle Namen, Wertpapiere und Beträge sind erfunden; das Länderkürzel ZZ ist nicht vergeben.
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
from sqlalchemy import Engine, insert, select, text

from app.kern.audit import AuditEintrag
from app.module.depot.db import DepotVorgang, KursZeile
from tests.anmeldung import ANMELDENAME, richte_ein
from tests.api.test_depot_api import (
    AKTIE,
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

STICHTAG = "2025-12-31"
NICHTS = {"angekommen": "0.00", "davor": "0.00"}


@pytest.fixture
def umgebung(app_engine: Engine, tmp_path: Path) -> Iterator[Umgebung]:
    with offene_umgebung(app_engine, tmp_path) as offen:
        yield offen


@pytest.fixture
def client(umgebung: Umgebung) -> TestClient:
    richte_ein(umgebung.client)
    return umgebung.client


def werte_aus(client: TestClient, depot_id: str, stichtag: str = STICHTAG) -> Any:
    antwort = client.get(f"{P}/depots/{depot_id}/auswertung", params={"stichtag": stichtag})
    assert antwort.status_code == 200, antwort.text
    assert antwort.headers["cache-control"] == "no-store"
    return antwort.json()


def summe(client: TestClient, depot_id: str, *papiere: str) -> Any:
    antwort = client.post(
        f"{P}/depots/{depot_id}/auswertung/summe",
        params={"stichtag": STICHTAG},
        json={"wertpapiere": papiere},
    )
    assert antwort.status_code == 200, antwort.text
    return antwort.json()


def setze(client: TestClient, depot_id: str, was: str, wert: str | None) -> int:
    name = "betrag" if was == "ziel" else "prozent"
    return client.put(f"{P}/depots/{depot_id}/{was}", json={name: wert}).status_code


def test_kennzahlen_zeilen_und_summe(client: TestClient) -> None:
    """10 Stück zu 75 € und 5 zu 50 €; die Aktie ist im Depot, ein drittes Papier verkauft."""
    depot = neues_depot(client)
    welt, aktie = neues_papier(client), neues_papier(client, AKTIE, "Aktie", "aktie")
    weg = neues_papier(client, "ZZ00TESTANL9", "Verkauft", "fonds")
    angelegt(sende(client, depot, "kauf", welt, stueck="10", betrag="600.00"))
    angelegt(sende(client, depot, "kauf", aktie, stueck="5", betrag="300.00"))
    angelegt(sende(client, depot, "kauf", weg, stueck="1", betrag="10.00"))
    angelegt(sende(client, depot, "verkauf", weg, tag="2025-05-02", stueck="1", betrag="12.00"))
    angelegt(
        sende(
            client,
            depot,
            "ausschuettung",
            welt,
            tag="2025-03-03",
            betrag="24.00",
            gebuehr="0.50",
            steuer="5.50",
        )
    )
    angelegt(sende(client, depot, "ausschuettung", weg, tag="2025-04-01", betrag="6.00"))
    for tag, kurs in (("2025-10-01", "70"), ("2025-10-20", "72.5"), ("2025-12-30", "75")):
        setze_kurs(client, welt, tag, kurs)
    setze_kurs(client, aktie, "2025-12-30", "50")

    a = werte_aus(client, depot)
    assert (a["stichtag"], a["beginn"], a["erster_vorgang"]) == (
        STICHTAG,
        "2025-01-01",
        "2025-02-03",
    )
    zeilen = {z["wertpapier_id"]: z for z in a["zeilen"]}
    assert set(zeilen) == {welt, aktie}
    assert zeilen[welt] == {
        "wertpapier_id": welt,
        "anteil": {"genau": "75", "anzeige": "75"},
        "gewinn_prozent": {"genau": "25", "anzeige": "25"},
        "schnitt": "60",
        "ausschuettungen": {"angekommen": "18.00", "davor": "24.00"},
        "ertrag_kurswert": {
            "angekommen": {"genau": "2.4", "anzeige": "2.4"},
            "davor": {"genau": "3.2", "anzeige": "3.2"},
        },
        "ertrag_einstand": {
            "angekommen": {"genau": "3", "anzeige": "3"},
            "davor": {"genau": "4", "anzeige": "4"},
        },
        "zusammen": {"angekommen": "168.00", "davor": "174.00"},
        "ueber_grenze": False,
        "kurse": [
            [{"tag": "2025-10-01", "kurs": "70"}, {"tag": "2025-10-20", "kurs": "72.5"}],
            [{"tag": "2025-12-30", "kurs": "75"}],
        ],
    }
    assert a["summe"] == {
        "kurswert": "1000.00",
        "anteil": {"genau": "100", "anzeige": "100"},
        "einstand": "900.00",
        "gewinn": "100.00",
        "gewinn_prozent": {"genau": "11.11111111", "anzeige": "11.1"},
        "ausschuettungen": {"angekommen": "18.00", "davor": "24.00"},
    }
    assert a["summe"]["kurswert"] == lies(client, depot, stichtag=STICHTAG)["kurswert"]
    assert a["groesstes"] == welt
    assert a["ausschuettungen"] == {"angekommen": "24.00", "davor": "30.00"}
    assert a["im_monat"] == {"angekommen": "2.00", "davor": "2.50"}
    assert a["im_monat_vorjahr"] is None
    assert a["nicht_mehr"] == {
        "anzahl": 1,
        "ausschuettungen": {"angekommen": "6.00", "davor": "6.00"},
    }
    [jahr] = a["jahre"]
    assert (jahr["jahr"], jahr["summe"]) == (2025, a["ausschuettungen"])
    assert jahr["monate"][:4] == [
        NICHTS,
        NICHTS,
        {"angekommen": "18.00", "davor": "24.00"},
        {"angekommen": "6.00", "davor": "6.00"},
    ]
    assert (a["ziel"], a["ziel_angekommen"], a["ziel_davor"], a["grenze"]) == (None,) * 4
    # Beide Wertpapiere haben erst Monate nach ihrem Kauf einen Kurs.
    assert (a["ueber_grenze"], a["aeltere_kurse_fehlen"]) == (0, True)

    teil = summe(client, depot, aktie, str(uuid.uuid4()), weg)
    assert (teil["kurswert"], teil["gewinn"]) == ("250.00", "-50.00")
    assert teil["anteil"] == {"genau": "25", "anzeige": "25"}
    assert summe(client, depot)["kurswert"] is None

    # In der Vergangenheit: vor dem Verkauf und ohne einen Kurs.
    frueher = werte_aus(client, depot, "2025-04-30")
    assert len(frueher["zeilen"]) == 3
    assert (frueher["summe"]["kurswert"], frueher["nicht_mehr"]["anzahl"]) == (None, 0)
    assert all(z["kurse"] == [] for z in frueher["zeilen"])


def test_teilung_aus_einem_anderen_depot_bereinigt_die_linie(client: TestClient) -> None:
    papier = neues_papier(client)
    eines, anderes = neues_depot(client), neues_depot(client, "Zweites")
    for depot in (eines, anderes):
        angelegt(sende(client, depot, "kauf", papier, stueck="1", betrag="80.00"))
    angelegt(sende(client, anderes, "teilung", papier, tag="2025-06-02", neu="4", alt="1"))
    storniert = angelegt(
        sende(client, anderes, "teilung", papier, tag="2025-06-02", neu="3", alt="1")
    )
    assert client.post(f"{P}/vorgaenge/{storniert}/storno").status_code == 204
    setze_kurs(client, papier, "2025-05-30", "100")
    setze_kurs(client, papier, "2025-06-02", "26")
    [zeile] = werte_aus(client, eines)["zeilen"]
    assert [[k["kurs"] for k in teil] for teil in zeile["kurse"]] == [["25", "26"]]
    # Vor der Teilung gilt der Kurs, wie er war.
    [frueher] = werte_aus(client, eines, "2025-05-31")["zeilen"]
    assert frueher["kurse"] == [[{"tag": "2025-05-30", "kurs": "100"}]]


def test_ziel_und_grenze_setzen_aendern_entfernen(client: TestClient) -> None:
    depot, papier = neues_depot(client), neues_papier(client)
    angelegt(sende(client, depot, "kauf", papier, stueck="10", betrag="900.00"))
    angelegt(sende(client, depot, "ausschuettung", papier, betrag="24.00", steuer="6.00"))
    setze_kurs(client, papier, "2025-12-30", "100")
    assert (setze(client, depot, "ziel", "10"), setze(client, depot, "grenze", "12.5")) == (
        204,
        204,
    )
    a = werte_aus(client, depot)
    assert (a["ziel"], a["grenze"], a["ueber_grenze"]) == ("10.00", "12.5", 1)
    assert a["zeilen"][0]["ueber_grenze"] is True
    assert a["ziel_angekommen"] == {
        "erreicht": 15,
        "ueberschlag": "6700.00",
        "ertrag": {"genau": "1.8", "anzeige": "1.8"},
    }
    assert a["ziel_davor"]["ueberschlag"] == "5000.00"
    # Eine Änderung am Depot lässt beide stehen.
    assert client.put(f"{P}/depots/{depot}", json={"name": "Neu"}).status_code == 204
    assert werte_aus(client, depot)["ziel"] == "10.00"
    assert setze(client, depot, "ziel", None) == 204
    assert setze(client, depot, "grenze", None) == 204
    a = werte_aus(client, depot)
    assert (a["ziel"], a["ziel_angekommen"], a["grenze"], a["ueber_grenze"]) == (
        None,
        None,
        None,
        0,
    )


@pytest.mark.parametrize(
    ("was", "wert"),
    [
        ("ziel", "0"),
        ("ziel", "-1"),
        ("ziel", "1.005"),
        ("ziel", "1000000000000000"),
        ("grenze", "0"),
        ("grenze", "100"),
        ("grenze", "-5"),
        ("grenze", "12.345"),
    ],
)
def test_ungueltiges_ziel_und_ungueltige_grenze(client: TestClient, was: str, wert: str) -> None:
    depot = neues_depot(client)
    assert setze(client, depot, was, wert) == 422
    assert werte_aus(client, depot)[was] is None


def test_leeres_und_geschlossenes_depot(client: TestClient) -> None:
    depot = neues_depot(client)
    a = werte_aus(client, depot)
    assert (a["zeilen"], a["jahre"], a["erster_vorgang"], a["groesstes"]) == ([], [], None, None)
    assert (a["im_monat"], a["im_monat_vorjahr"], a["aeltere_kurse_fehlen"]) == (
        NICHTS,
        None,
        False,
    )
    papier = neues_papier(client)
    angelegt(sende(client, depot, "kauf", papier, stueck="1", betrag="5.00"))
    angelegt(sende(client, depot, "ausschuettung", papier, betrag="12.00"))
    angelegt(sende(client, depot, "verkauf", papier, tag="2025-03-03", stueck="1", betrag="5.00"))
    geschlossen = {"name": "Alt", "geschlossen_am": "2025-03-31"}
    assert client.put(f"{P}/depots/{depot}", json=geschlossen).status_code == 204
    a = werte_aus(client, depot)
    assert (a["zeilen"], a["im_monat"]["angekommen"]) == ([], "1.00")
    assert a["nicht_mehr"]["anzahl"] == 1


@pytest.mark.parametrize("betriebsart", ["haushalt_gemeinsam", "haushalt_getrennt"])
def test_niemand_sonst_sieht_auswertung_ziel_und_grenze(
    umgebung: Umgebung, betriebsart: str
) -> None:
    client = umgebung.client
    zu_zweit(client, betriebsart)
    als(client, ANMELDENAME)
    depot = neues_depot(client)
    assert setze(client, depot, "ziel", "10") == 204
    als(client, GAST)
    antworten = [
        client.get(f"{P}/depots/{depot}/auswertung").status_code,
        client.post(f"{P}/depots/{depot}/auswertung/summe", json={"wertpapiere": []}).status_code,
        setze(client, depot, "ziel", "20"),
        setze(client, depot, "grenze", "20"),
    ]
    assert antworten == [404] * 4
    als(client, ANMELDENAME)
    a = werte_aus(client, depot)
    assert (a["ziel"], a["grenze"]) == ("10.00", None)


def test_ziel_und_grenze_nicht_im_protokoll(
    umgebung: Umgebung, client: TestClient, caplog: pytest.LogCaptureFixture
) -> None:
    """Das Audit-Log nennt die geänderten Felder, nie den Wert (Kap. 11.1)."""
    caplog.set_level(logging.DEBUG)
    depot = neues_depot(client)
    assert setze(client, depot, "ziel", "4711.23") == 204
    assert setze(client, depot, "grenze", "47.11") == 204
    assert setze(client, depot, "ziel", "4711.234") == 422
    with umgebung.fabrik() as session:
        session.execute(text("SET CONSTRAINTS ALL IMMEDIATE"))
        eintraege = session.scalars(
            select(AuditEintrag).where(AuditEintrag.entitaet_typ == "depot")
        ).all()
    felder = " ".join(str(e.felder) for e in eintraege)
    assert "ziel_monat" in felder
    assert "anteil_grenze" in felder
    for wert in ("4711.23", "47.11"):
        assert wert not in felder
        assert wert not in caplog.text


# --- Zeitmessung ----------------------------------------------------------------------------------


def test_sechzig_wertpapiere_mit_fuenftausend_vorgaengen(
    umgebung: Umgebung, client: TestClient
) -> None:
    """Auswertung und Summe bleiben schnell: 60 Wertpapiere, 5.000 Vorgänge und Tageskurse für
    zwölf Monate. Die Zeilen entstehen ohne Buchungen direkt in der Datenbank."""
    depot = neues_depot(client)
    papiere = [neues_papier(client, erfundene_isin(n), f"Papier {n}") for n in range(60)]
    ende = date.fromisoformat(STICHTAG)
    vorgaenge = [
        {
            "depot_id": uuid.UUID(depot),
            "wertpapier_id": uuid.UUID(papiere[n % 60]),
            "art": "ausschuettung" if n // 60 % 3 == 2 else "kauf",
            "tag": ende - timedelta(days=n % 1_500),
            "laufnummer": n + 1,
            "stueck": None if n // 60 % 3 == 2 else Decimal("1.25"),
            "betrag": Decimal("12.34"),
            "gebuehr": Decimal(0),
            "steuer": Decimal("1.11") if n // 60 % 3 == 2 else Decimal(0),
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
        for tag in range(365)
    ]
    with umgebung.fabrik() as session, session.begin():
        session.execute(insert(DepotVorgang), vorgaenge)
        session.execute(insert(KursZeile), kurse)
    beginn = time.perf_counter()
    a = werte_aus(client, depot)
    zwischen = time.perf_counter()
    assert summe(client, depot, *papiere) == a["summe"]
    fertig = time.perf_counter()
    import sys

    sys.stderr.write(f"ZEIT {zwischen - beginn:.2f} {fertig - zwischen:.2f}\n")
    assert len(a["zeilen"]) == 60
    assert all(sum(len(teil) for teil in z["kurse"]) == 365 for z in a["zeilen"])
    assert zwischen - beginn < 5
    assert fertig - zwischen < 5
