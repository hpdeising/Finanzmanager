# SPDX-License-Identifier: AGPL-3.0-or-later
"""Falsches Wertpapier früher erkennen, über die Schnittstelle (Fachkonzept Kap. 5.7, 5.9; E-81).

Anbieter und EZB sind nachgestellte Server auf diesem Rechner; kein Test ruft echte auf. Alle
Wertpapiere, Kennungen, Kurse und Wechselkurse sind erfunden.
"""

import base64
import logging
from collections.abc import Iterator, Sequence
from decimal import Decimal
from pathlib import Path
from typing import Any, cast

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from hypothesis import HealthCheck, given, settings
from hypothesis import strategies as st
from sqlalchemy import Engine

from app.kern.wechselkurse import ezb as kern_ezb
from app.module.depot.kursabruf import eodhd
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
    setze_kurs,
)
from tests.api.test_depot_auszug_api import (
    DIVIDENDE,
    KAUF_1,
    KAUF_2,
    KAUF_3,
    ansehen,
    datei,
    neue,
    uebernimm,
)
from tests.api.test_depot_auszug_api import ordne_zu as ordne_kuerzel_zu
from tests.api.test_depot_kursabruf_api import (
    HEUTE,
    KENNUNG,
    K,
    eingerichtet,
    kurse,
    mit_bestand,
    ordne_zu,
    pfad,
    rufe_ab,
    schalte_ein,
    stelle_tag,
    zeilen,
)
from tests.api.test_depot_waehrung_api import KURSTAFEL, TREFFER, mit_dollar
from tests.api.test_konten_api import offene_umgebung
from tests.api.test_schluesselwechsel_api import Umgebung, als, zu_dritt
from tests.kern.sprachmodell.anbieter import Server, als_json, ausgang, nachgestellter_anbieter
from tests.kern.wechselkurse.ezb import antwort as ezb_antwort

EURO_TREFFER = TREFFER | {"Currency": "EUR"}


@pytest.fixture
def umgebung(app_engine: Engine, tmp_path: Path) -> Iterator[Umgebung]:
    with offene_umgebung(app_engine, tmp_path) as offen:
        yield offen


@pytest.fixture
def server(umgebung: Umgebung, monkeypatch: pytest.MonkeyPatch) -> Iterator[Server]:
    with nachgestellter_anbieter() as server:
        cast("FastAPI", umgebung.client.app).state.ausgang = ausgang()
        monkeypatch.setattr(eodhd, "ADRESSE", f"http://kurse.test:{server.port}/api")
        stelle_tag(monkeypatch, HEUTE)
        yield server


@pytest.fixture
def ezb(monkeypatch: pytest.MonkeyPatch) -> Iterator[Server]:
    with nachgestellter_anbieter() as server:
        monkeypatch.setattr(kern_ezb, "ADRESSE", f"http://ezb.test:{server.port}/")
        yield server


@pytest.fixture
def client(umgebung: Umgebung) -> TestClient:
    richte_ein(umgebung.client)
    return umgebung.client


def umgerechnet(client: TestClient, papier: str) -> list[tuple[Any, ...]]:
    """Tag und Kurs in Euro, dann alle Angaben zur Umrechnung."""
    gelesen = client.get(f"{P}/wertpapiere/{papier}/kurse").json()
    return [(k["tag"], k["kurs"], *(k["umrechnung"] or {}).values()) for k in gelesen]


def probiere(client: TestClient, papier: str) -> Any:
    antwort = client.post(f"{K}/test", json={"wertpapier_id": papier, "kennung": KENNUNG})
    assert antwort.status_code == 200, antwort.text
    return antwort.json()


def eigener_kurs(client: TestClient, tag: str, kurs: str, waehrung: str = "TWD") -> Any:
    antwort = client.post(
        "/api/wechselkurse/eigene", json={"waehrung": waehrung, "tag": tag, "kurs": kurs}
    )
    assert antwort.status_code == 201, antwort.text
    return antwort.json()["eigene"]


# --- Vergleich mit dem letzten Handel -----------------------------------------------------------


def test_warnung_beim_testen_sperrt_nichts(client: TestClient, server: Server) -> None:
    """Gekauft wurden zwei Stück für 20,00 €."""
    papier = mit_bestand(client)
    schalte_ein(client)
    server.antwortet(
        als_json([EURO_TREFFER]),
        zeilen(("2025-06-10", 29.99)),
        zeilen(("2025-06-10", 30)),
    )
    assert probiere(client, papier)["auffaellig"] is None
    assert probiere(client, papier)["auffaellig"] == {
        "preis": "10",
        "tag": "2025-02-03",
        "art": "kauf",
        "faktor": "3",
        "kurs_hoeher": True,
        "bereinigt": False,
    }
    assert ordne_zu(client, papier).status_code == 204


def test_vergleich_ueber_alle_depots_mit_teilung(client: TestClient, server: Server) -> None:
    papier = mit_bestand(client)
    zweites = neues_depot(client, "Zweitdepot")
    angelegt(sende(client, zweites, "teilung", papier, tag="2025-03-03", neu="10", alt="1"))
    schalte_ein(client)
    server.antwortet(als_json([EURO_TREFFER]), zeilen(("2025-06-10", 10)))
    auffaellig = probiere(client, papier)["auffaellig"]
    assert (auffaellig["preis"], auffaellig["bereinigt"]) == ("1", True)
    # Ein stornierter Handel zählt nicht mehr.
    spaeter = angelegt(
        sende(client, zweites, "kauf", papier, tag="2025-04-01", stueck="1", betrag="9.00")
    )
    server.antwortet(*[zeilen(("2025-06-10", 10))] * 2)
    assert probiere(client, papier)["auffaellig"] is None
    assert client.post(f"{P}/vorgaenge/{spaeter}/storno").status_code == 204
    assert probiere(client, papier)["auffaellig"]["preis"] == "1"


def test_nur_einbuchung_wird_nicht_verglichen(client: TestClient, server: Server) -> None:
    depot, papier = neues_depot(client), neues_papier(client)
    angelegt(sende(client, depot, "einbuchung", papier, stueck="2", einstand="20.00"))
    schalte_ein(client)
    server.antwortet(als_json([EURO_TREFFER]), zeilen(("2025-06-10", 5_000)))
    assert probiere(client, papier)["auffaellig"] is None


def test_verglichen_wird_in_euro(client: TestClient, server: Server, ezb: Server) -> None:
    """36 Dollar sind am 6. Juni 28,80 €, 38 Dollar 30,40 €."""
    papier = mit_dollar(client)
    ezb.antwortet(ezb_antwort(KURSTAFEL))
    server.antwortet(
        als_json([TREFFER]),
        zeilen(("2025-06-06", 36)),
        zeilen(("2025-06-06", 38)),
    )
    assert probiere(client, papier)["auffaellig"] is None
    assert probiere(client, papier)["auffaellig"]["faktor"] == "3"


# --- Vergleich beim Einlesen eines Auszugs ------------------------------------------------------


def _probiere_mit_auszug(
    client: TestClient, papier: str, kuerzel: str, auszug: Sequence[str]
) -> Any:
    eingabe = {"wertpapier_id": papier, "kennung": KENNUNG}
    antwort = client.post(
        f"{K}/test", json=eingabe | {"auszug": datei(auszug) | {"kuerzel": kuerzel}}
    )
    assert antwort.status_code == 200, antwort.text
    return antwort.json()["auffaellig"]


@pytest.fixture
def erster_auszug(client: TestClient, server: Server) -> str:
    """Ein Wertpapier ohne jeden Vorgang; die Quelle nennt seine Kurse in Euro."""
    papier = neues_papier(client)
    schalte_ein(client)
    server.antwortet(als_json([EURO_TREFFER]))
    _suche(client, begriff=WELT)
    return papier


def test_erster_auszug_in_euro(client: TestClient, server: Server, erster_auszug: str) -> None:
    """Im Depot steht noch nichts; der jüngste Kauf der Datei lag bei 10,00 €."""
    server.antwortet(*[zeilen(("2025-06-10", kurs)) for kurs in (29.99, 100.4, 100.4)])
    assert _probiere_mit_auszug(client, erster_auszug, "ABCD", [KAUF_1, KAUF_3]) is None
    assert _probiere_mit_auszug(client, erster_auszug, "ABCD", [KAUF_3, KAUF_1]) == {
        "preis": "10",
        "tag": "2025-03-04",
        "art": "kauf",
        "faktor": "10",
        "kurs_hoeher": True,
        "bereinigt": False,
    }
    # Ohne den Auszug gibt es nichts zu vergleichen.
    assert probiere(client, erster_auszug)["auffaellig"] is None


def test_erster_auszug_in_fremder_waehrung(
    client: TestClient, server: Server, erster_auszug: str
) -> None:
    """5,50 Dollar sind zum Kurs der Zeile 5,00 €, für 0,2 Stück also 25,00 € je Stück."""
    dollar = KAUF_2.replace("USD 25.00,USD 6.10", "USD 27.50,USD 5.50")
    server.antwortet(*[zeilen(("2025-06-10", kurs)) for kurs in (74.99, 75)])
    assert _probiere_mit_auszug(client, erster_auszug, "WXYZ", [KAUF_1, dollar]) is None
    auffaellig = _probiere_mit_auszug(client, erster_auszug, "WXYZ", [KAUF_1, dollar])
    assert (auffaellig["preis"], auffaellig["faktor"]) == ("25", "3")


@pytest.mark.parametrize(
    "auszug",
    [
        [KAUF_1, DIVIDENDE],
        [KAUF_1, KAUF_2.removesuffix("1.1000")],
        [KAUF_1],
    ],
    ids=["nur_ausschuettungen", "ohne_wechselkurs", "nur_andere_kuerzel"],
)
def test_ohne_handel_im_auszug_kein_vergleich(
    client: TestClient, server: Server, erster_auszug: str, auszug: list[str]
) -> None:
    server.antwortet(zeilen(("2025-06-10", 5_000)))
    assert _probiere_mit_auszug(client, erster_auszug, "WXYZ", auszug) is None


def test_juengster_handel_aus_datei_und_depot(client: TestClient, server: Server) -> None:
    """Depot: 3. Februar zu 10,00 €. Datei: davor oder danach zu 100,00 €."""
    papier = mit_bestand(client)
    schalte_ein(client)
    server.antwortet(als_json([EURO_TREFFER]), *[zeilen(("2025-06-10", 100))] * 4)
    teuer = "{}T09:15:00Z,ABCD,BUY - MARKET,1,EUR 100.00,EUR 100.00,EUR,1.0000"

    def vergleich(tag: str) -> Any:
        return _probiere_mit_auszug(client, papier, "ABCD", [teuer.format(tag)])

    assert vergleich("2025-02-02")["preis"] == "10"
    assert vergleich("2025-02-03")["preis"] == "10"  # Am selben Tag geht das Depot vor.
    assert vergleich("2025-02-04") is None
    # Ohne den Auszug zählt wieder nur das Depot: Gespeichert ist von der Datei nichts.
    assert probiere(client, papier)["auffaellig"]["preis"] == "10"


def test_schon_uebernommene_zeilen_zaehlen_nach_neuer_zuordnung(
    client: TestClient, server: Server, erster_auszug: str
) -> None:
    """Das Kürzel stand erst beim falschen Papier; der Vergleich mit dem neuen gilt trotzdem."""
    depot, falsches = neues_depot(client), neues_papier(client, AKTIE, "Test AG", "aktie")
    ordne_kuerzel_zu(client, "ABCD", falsches)
    assert uebernimm(client, depot, [KAUF_1], [2]).status_code == 201
    server.antwortet(zeilen(("2025-06-10", 30)))
    assert _probiere_mit_auszug(client, erster_auszug, "ABCD", [KAUF_1])["preis"] == "10"


def test_unlesbarer_auszug_fragt_die_quelle_nicht(
    client: TestClient, server: Server, erster_auszug: str, caplog: pytest.LogCaptureFixture
) -> None:
    grund = {"wertpapier_id": erster_auszug, "kennung": KENNUNG}
    auszug = datei([KAUF_1]) | {"kuerzel": "ABCD"}
    kaputt = base64.b64encode(b"Datum;ISIN\nGEHEIM;ABCD\n").decode()
    vorher = len(server.anfragen)
    with caplog.at_level(logging.DEBUG):
        antwort = client.post(f"{K}/test", json=grund | {"auszug": auszug | {"datei": kaputt}})
        ohne_kuerzel = client.post(f"{K}/test", json=grund | {"auszug": auszug | {"kuerzel": ""}})
    assert (antwort.status_code, ohne_kuerzel.status_code) == (422, 422)
    assert len(server.anfragen) == vorher
    for text in (caplog.text, antwort.text, ohne_kuerzel.text):
        assert "GEHEIM" not in text
        assert kaputt not in text
        assert auszug["datei"] not in text


def test_auszug_geht_nicht_an_die_quelle(
    client: TestClient, server: Server, erster_auszug: str
) -> None:
    server.antwortet(zeilen(("2025-06-10", 30)))
    vorher = len(server.anfragen)
    _probiere_mit_auszug(client, erster_auszug, "ABCD", [KAUF_1])
    [anfrage] = server.anfragen[vorher:]
    assert not anfrage.koerper
    assert "ABCD" not in anfrage.pfad


@pytest.fixture
def mit_kurs_von_hand(client: TestClient, server: Server) -> TestClient:
    setze_kurs(client, eingerichtet(client), "2025-06-05", "10.50")
    server.antwortet(als_json([EURO_TREFFER]))  # Danach ist der Treffer gemerkt.
    _suche(client, begriff=WELT)
    return client


@settings(
    max_examples=12, deadline=None, suppress_health_check=[HealthCheck.function_scoped_fixture]
)
@given(kurs=st.decimals("0.01", "1000", places=2))
def test_warnung_aendert_weder_bestand_noch_einstand_noch_kurse(
    mit_kurs_von_hand: TestClient, server: Server, kurs: Decimal
) -> None:
    client = mit_kurs_von_hand
    [papier] = [p["id"] for p in client.get(f"{P}/wertpapiere").json()]
    [depot] = [d["id"] for d in client.get(f"{P}/depots").json()]

    def stand() -> tuple[Any, ...]:
        abruf = client.get(K).json()["papiere"]
        return lies(client, depot), kurse(client, papier), abruf

    vorher = stand()
    server.antwortet(zeilen(("2025-06-10", str(kurs))))
    auffaellig = probiere(client, papier)["auffaellig"]
    assert (auffaellig is not None) == (kurs >= 30 or kurs * 3 <= 10)
    assert stand() == vorher


# --- Treffer ordnen und Suche nach dem Namen ----------------------------------------------------


def _boersen(*angaben: tuple[str, str, str]) -> list[dict[str, str]]:
    return [
        {"Code": kuerzel, "Exchange": boerse, "Name": "Muster", "Currency": waehrung}
        for kuerzel, boerse, waehrung in angaben
    ]


GEMISCHT = _boersen(
    ("WXYZF", "AA", "EUR"), ("WXYZ", "BB", "EUR"), ("WXYZ", "CC", "USD"), ("QRS", "DD", "USD")
)
GEORDNET = [
    ("WXYZ.CC", True, True),
    ("WXYZ.BB", True, False),
    ("WXYZF.AA", False, False),
    ("QRS.DD", False, True),
]


def _suche(client: TestClient, **eingabe: Any) -> list[tuple[Any, ...]]:
    antwort = client.post(f"{K}/suche", json=eingabe)
    assert antwort.status_code == 200, antwort.text
    felder = ("kennung", "kuerzel_wie_im_auszug", "waehrung_wie_im_auszug")
    return [tuple(t[f] for f in felder) for t in antwort.json()]


def test_treffer_beim_einlesen_eines_auszugs(client: TestClient, server: Server) -> None:
    schalte_ein(client)
    depot = neues_depot(client)
    stand = {k["kuerzel"]: k for k in ansehen(client, depot, [KAUF_1, KAUF_2])["kuerzel"]}
    assert (stand["ABCD"]["waehrungen"], stand["WXYZ"]["waehrungen"]) == (["EUR"], ["USD"])
    server.antwortet(als_json(GEMISCHT), als_json(GEMISCHT))
    assert _suche(client, begriff="WXYZ", auszug_waehrungen=["USD"]) == GEORDNET
    # Ohne Auszug bleibt es bei Euro zuerst, und verglichen wird nichts.
    assert _suche(client, begriff="WXYZ") == [
        ("WXYZF.AA", None, None),
        ("WXYZ.BB", None, None),
        ("WXYZ.CC", None, None),
        ("QRS.DD", None, None),
    ]


def test_treffer_beim_zuordnen_nach_frueherem_auszug(client: TestClient, server: Server) -> None:
    """Kürzel und Währung kommen aus den übernommenen Zeilen, gleich wonach gesucht wird."""
    depot, papier = neues_depot(client), neues_papier(client)
    schalte_ein(client)
    ordne_kuerzel_zu(client, "WXYZ", papier)
    server.antwortet(*[als_json(GEMISCHT)] * 3)
    vorher = _suche(client, begriff=WELT, wertpapier_id=papier)
    assert {t[1:] for t in vorher} == {(None, None)}
    wahl = neue(ansehen(client, depot, [KAUF_2]))
    assert uebernimm(client, depot, [KAUF_2], wahl).status_code == 201
    assert _suche(client, begriff=WELT, wertpapier_id=papier) == GEORDNET
    anderes = neues_papier(client, AKTIE, "Test AG", "aktie")
    assert {t[1:] for t in _suche(client, begriff=WELT, wertpapier_id=anderes)} == {(None, None)}


def test_suche_nach_dem_namen_steht_in_keinem_protokoll(
    client: TestClient, server: Server, caplog: pytest.LogCaptureFixture
) -> None:
    schalte_ein(client)
    server.antwortet(als_json(GEMISCHT), als_json({}, 500))
    with caplog.at_level(logging.DEBUG):
        assert _suche(client, begriff="  Müster & Söhne  AG ")
        fehler = client.post(f"{K}/suche", json={"begriff": "Müster & Söhne AG"})
    assert fehler.status_code == 502
    assert pfad(server)[0] == "/api/search/M%C3%BCster%20%26%20S%C3%B6hne%20AG"
    for teil in ("ster", "hne", "M%C3"):
        assert teil not in caplog.text
        assert teil not in fehler.text
    leer = client.post(f"{K}/suche", json={"begriff": "   "})
    assert (leer.status_code, "Kürzel" in leer.json()["detail"]) == (422, True)
    assert len(server.anfragen) == 2


# --- Wertpapier ändern --------------------------------------------------------------------------


def _aendere(client: TestClient, papier: str, isin: str = AKTIE, **angaben: Any) -> Any:
    eingabe = {"isin": isin, "name": "Muster AG", "art": "aktie", **angaben}
    return client.put(f"{P}/wertpapiere/{papier}", json=eingabe)


def _mit_kursen(client: TestClient, server: Server) -> str:
    """Zwei abgerufene Kurse, einer davon neben einem von Hand, und einer nur von Hand."""
    papier = eingerichtet(client)
    server.antwortet(zeilen(("2025-06-09", 11), ("2025-06-10", 12)))
    assert rufe_ab(client)["neue_kurse"] == 2
    setze_kurs(client, papier, "2025-06-09", "10.50")
    setze_kurs(client, papier, "2025-06-05", "10")
    return papier


def test_andere_isin_fragt_vor_dem_speichern(client: TestClient, server: Server) -> None:
    papier = _mit_kursen(client, server)
    depot = client.get(f"{P}/depots").json()[0]["id"]
    vorher = kurse(client, papier)
    antwort = _aendere(client, papier)
    assert antwort.json() == {"gespeichert": False, "kennungen": 1, "kurse": 2}
    assert client.get(f"{P}/wertpapiere").json()[0]["isin"] == WELT
    assert kurse(client, papier) == vorher

    vorgaenge = lies(client, depot)["vorgaenge"]
    antwort = _aendere(client, papier, abgerufenes_entfernen=True)
    assert antwort.json() == {"gespeichert": True, "kennungen": 0, "kurse": 0}
    assert client.get(f"{P}/wertpapiere").json()[0]["isin"] == AKTIE
    assert kurse(client, papier) == [
        ("2025-06-09", "10.5", "hand", None, False),
        ("2025-06-05", "10", "hand", None, False),
    ]
    assert client.get(K).json()["papiere"][0]["kennung"] is None
    geblieben = lies(client, depot)["vorgaenge"]
    assert [(v["id"], v["stueck"], v["betrag"]) for v in geblieben] == [
        (v["id"], v["stueck"], v["betrag"]) for v in vorgaenge
    ]


def test_andere_isin_und_abgerufenes_behalten(client: TestClient, server: Server) -> None:
    papier = _mit_kursen(client, server)
    vorher = kurse(client, papier)
    assert _aendere(client, papier, abgerufenes_entfernen=False).json()["gespeichert"] is True
    assert kurse(client, papier) == vorher
    assert client.get(K).json()["papiere"][0]["kennung"] == KENNUNG


def test_ohne_neue_isin_oder_ohne_abgerufenes_keine_frage(
    client: TestClient, server: Server
) -> None:
    papier = _mit_kursen(client, server)
    # Auch wer hier Entfernen angibt, verliert ohne neue ISIN nichts.
    antwort = _aendere(client, papier, WELT, abgerufenes_entfernen=True)
    assert antwort.json()["gespeichert"] is True
    assert client.get(K).json()["papiere"][0]["kennung"] == KENNUNG
    assert len(kurse(client, papier)) == 3
    leeres = neues_papier(client, AKTIE)
    assert client.delete(f"{K}").status_code == 204
    assert _aendere(client, leeres, "ZZ00TESTANL9").json()["gespeichert"] is True


def test_isin_gehoert_schon_zu_einem_anderen(client: TestClient, server: Server) -> None:
    papier = _mit_kursen(client, server)
    neues_papier(client, AKTIE, "Test AG", "aktie")
    vorher = kurse(client, papier)
    antwort = _aendere(client, papier, abgerufenes_entfernen=True)
    assert antwort.status_code == 409
    assert "schon zu „Test AG“" in antwort.json()["detail"]
    assert "stornierst" in antwort.json()["detail"]
    assert kurse(client, papier) == vorher
    neu = client.post(f"{P}/wertpapiere", json={"isin": AKTIE, "name": "Noch eine", "art": "aktie"})
    assert neu.status_code == 409
    assert "schon zu „Test AG“" in neu.json()["detail"]


# --- Währung ohne Referenzkurs der EZB ----------------------------------------------------------


def test_eigener_kurs_statt_referenzkurs(client: TestClient, server: Server, ezb: Server) -> None:
    """Er gilt gleich wie alt; ein späterer vom selben Abruf an, gespeicherte rechnen neu."""
    papier = mit_dollar(client, "TWD")
    ezb.antwortet(ezb_antwort(KURSTAFEL))
    eigener_kurs(client, "2025-01-15", "35")
    taiwan = als_json([TREFFER | {"Currency": "TWD"}])
    server.antwortet(taiwan, zeilen(("2025-06-06", 350)))
    probe = probiere(client, papier)
    assert (probe["kurs"], probe["ohne_wechselkurs"]) == ("10", None)
    assert probe["umrechnung"] == {
        "kurs": "350",
        "waehrung": "TWD",
        "referenzkurs": "35",
        "tag": "2025-01-15",
        "vorlaeufig": False,
        "eigener": True,
    }
    server.antwortet(zeilen(("2025-06-05", 350), ("2025-06-06", 350)))
    assert rufe_ab(client)["neue_kurse"] == 2
    alt = ("350", "TWD", "35", "2025-01-15", False, True)
    assert umgerechnet(client, papier) == [
        ("2025-06-06", "10", *alt),
        ("2025-06-05", "10", *alt),
    ]
    # Ein genauerer eigener Kurs vom 6. Juni gilt ab diesem Tag.
    eigene = eigener_kurs(client, "2025-06-06", "40")
    server.antwortet(zeilen())
    [ergebnis] = rufe_ab(client)["papiere"]
    assert ergebnis["meldung"] is None
    neu = ("350", "TWD", "40", "2025-06-06", False, True)
    assert umgerechnet(client, papier) == [
        ("2025-06-06", "8.75", *neu),
        ("2025-06-05", "10", *alt),
    ]
    # Sind alle eigenen Kurse gelöscht, bleiben die umgerechneten ohne Fehler stehen.
    for eintrag in eigene:
        client.delete(f"/api/wechselkurse/eigene/{eintrag['id']}")
    server.antwortet(zeilen())
    [ergebnis] = rufe_ab(client)["papiere"]
    assert ergebnis["stand"] != "ohne_wechselkurs"
    assert len(umgerechnet(client, papier)) == 2


def test_ohne_jeden_wechselkurs_zuerst_das_papier_pruefen(
    client: TestClient, server: Server, ezb: Server
) -> None:
    """Ein eigener Kurs, der erst später beginnt, hilft nicht. Andere Papiere laufen weiter."""
    papier = mit_dollar(client, "TWD")
    zweites = mit_bestand(client, AKTIE, "Test AG", art="aktie")
    assert ordne_zu(client, zweites, "ANDERS.XX").status_code == 204
    eigener_kurs(client, "2025-06-07", "40")
    ezb.antwortet(ezb_antwort(KURSTAFEL))
    server.antwortet(als_json([TREFFER | {"Currency": "TWD"}]), zeilen(("2025-06-06", 850)))
    probe = probiere(client, papier)
    assert (probe["tag"], probe["kurs"], probe["zustimmung_noetig"]) == (None, None, False)
    assert (probe["waehrung"], probe["auffaellig"]) == ("TWD", None)
    meldung = probe["ohne_wechselkurs"]
    assert "Neuer Taiwan-Dollar (TWD)" in meldung
    pruefen = "Prüfe zuerst, ob es das richtige Wertpapier ist: Vergleiche ISIN und Währung mit"
    assert meldung.index(pruefen) < meldung.index("Wechselkurse ansehen und eintragen")
    assert "vom 06.06.2025 oder früher" in meldung
    # Abgerufen wird nach dem Namen: zuerst Test AG, dann der Welt-Fonds.
    server.antwortet(zeilen(("2025-06-10", 11)), zeilen(("2025-06-05", 850), ("2025-06-06", 850)))
    ergebnisse = {e["wertpapier_id"]: e for e in rufe_ab(client)["papiere"]}
    assert ergebnisse[papier]["stand"] == "ohne_wechselkurs"
    assert "vom 05.06.2025 oder früher" in ergebnisse[papier]["meldung"]
    assert kurse(client, papier) == []
    assert len(kurse(client, zweites)) == 1


# --- Zwei Personen ------------------------------------------------------------------------------


def test_zweite_person_sieht_und_nutzt_nichts(
    umgebung: Umgebung, server: Server, ezb: Server
) -> None:
    client = umgebung.client
    zu_dritt(umgebung)
    als(client, "jonas")
    fremdes = mit_bestand(client)
    eigener_kurs(client, "2025-01-15", "35")
    als(client, ANMELDENAME)
    schalte_ein(client)
    # Dieselbe ISIN bei Jonas stört Erika nicht, und keine Meldung nennt sein Wertpapier.
    papier = neues_papier(client, AKTIE, "Test AG", "aktie")
    assert _aendere(client, papier, WELT).json()["gespeichert"] is True
    assert _aendere(client, fremdes).status_code == 404
    suche = client.post(f"{K}/suche", json={"begriff": "WXYZ", "wertpapier_id": fremdes})
    assert suche.status_code == 404
    assert server.anfragen == []
    # Weder sein Kauf noch sein eigener Kurs zählt für sie.
    server.antwortet(als_json([EURO_TREFFER]), zeilen(("2025-06-06", 5_000)))
    assert probiere(client, papier)["auffaellig"] is None
    assert client.put("/api/wechselkurse/zustimmung").status_code == 200
    ezb.antwortet(ezb_antwort(KURSTAFEL))
    server.antwortet(als_json([TREFFER | {"Currency": "TWD"}]), zeilen(("2025-06-06", 850)))
    _suche(client, begriff=WELT)
    assert probiere(client, papier)["ohne_wechselkurs"] is not None
