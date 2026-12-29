# SPDX-License-Identifier: AGPL-3.0-or-later
"""Kursabruf im Depot über die Schnittstelle (Fachkonzept Kap. 5.7, 11.1; E-73).

Der Anbieter ist ein nachgestellter Server auf diesem Rechner; kein Test ruft einen echten auf.
Alle Namen, Wertpapiere, Kennungen, Schlüssel und Kurse sind erfunden.
"""

import json
import logging
import uuid
from collections.abc import Iterator, Sequence
from datetime import date
from importlib import import_module
from ipaddress import ip_network
from pathlib import Path
from typing import Any, cast
from urllib.parse import parse_qs, urlsplit

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import Engine, select, text

from app.kern.audit import handle_als
from app.kern.sicherheit.schluesselbund import schluesselbund_des_benutzers
from app.kern.sprachmodell import Ausgang, Grenzen, Netzregel
from app.kern.web.abhaengigkeiten import CSRF_HEADER
from app.module.depot.db import KursquelleZeile
from app.module.depot.fehler import NichtMoeglichError
from app.module.depot.kursabruf import eodhd, lauf
from app.module.depot.kursabruf.einrichtung import zugang_der_person
from tests.anmeldung import ANMELDENAME, PASSWORT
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
from tests.api.test_konten_api import offene_umgebung
from tests.api.test_schluesselwechsel_api import (
    PASSWOERTER,
    Umgebung,
    als,
    benutzer_id,
    dek_des_clients,
    entferne,
    zu_dritt,
)
from tests.api.test_zugang_api import richte_ein, vergessen
from tests.kern.sprachmodell.anbieter import (
    Antwort,
    Server,
    als_json,
    ausgang,
    nachgestellter_anbieter,
)

K = f"{P}/kursabruf"
SCHLUESSEL = "erfundener-schluessel-9Z"
ANLEIHE = "ZZ00TESTANL9"
KENNUNG = "TESTW.XX"
HEUTE = date(2025, 6, 11)  # ein Mittwoch
FUNDSTELLEN = {"tag": "kurse.*.tag", "kurs": "kurse.*.schluss", "waehrung": "waehrung"}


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
def client(umgebung: Umgebung) -> TestClient:
    richte_ein(umgebung.client)
    return umgebung.client


def stelle_tag(monkeypatch: pytest.MonkeyPatch, tag: date) -> None:
    for ort in ("app.module.depot.kursabruf.lauf", "app.module.depot.api.kursabruf"):
        monkeypatch.setattr(import_module(ort), "heute", lambda: tag)


def schalte_ein(client: TestClient, **angaben: Any) -> Any:
    eingabe = {"passwort": PASSWORT, "quelle": "eodhd", "schluessel": SCHLUESSEL, **angaben}
    return client.put(K, json=eingabe)


def mit_eigener(client: TestClient, server: Server, pfad: str = "/{isin}", **angaben: Any) -> Any:
    antwort = schalte_ein(
        client,
        quelle="eigene",
        adresse=f"http://kurse.test:{server.port}{pfad}",
        fundstellen=FUNDSTELLEN,
        **angaben,
    )
    assert antwort.status_code == 200, antwort.text
    return antwort


def ordne_zu(client: TestClient, papier: str, kennung: str | None = KENNUNG, **angaben: Any) -> Any:
    eingabe = {"kennung": kennung, "waehrung": "EUR", "name": "Welt", "boersenplatz": "XX"}
    return client.put(f"{K}/kennungen/{papier}", json={**eingabe, **angaben})


def mit_bestand(
    client: TestClient, isin: str = WELT, name: str = "Welt-Fonds", **werte: str
) -> str:
    """Depot mit einem Kauf vom 3. Februar 2025; gibt das Wertpapier zurück."""
    depot, papier = neues_depot(client), neues_papier(client, isin, name, **werte)
    angelegt(sende(client, depot, "kauf", papier, stueck="2", betrag="20.00"))
    return papier


def eingerichtet(client: TestClient) -> str:
    papier = mit_bestand(client)
    assert schalte_ein(client).status_code == 200
    assert ordne_zu(client, papier).status_code == 200
    return papier


def rufe_ab(client: TestClient, anlass: str = "knopf") -> Any:
    antwort = client.post(K, json={"anlass": anlass})
    assert antwort.status_code == 200, antwort.text
    return antwort.json()


def zeilen(*kurse: tuple[str, object]) -> Antwort:
    """Antwort im Format von EODHD; der bereinigte Kurs weicht immer ab."""
    return als_json([{"date": t, "close": k, "adjusted_close": 0.01} for t, k in kurse])


def kurse(client: TestClient, papier: str) -> list[tuple[str, str, str | None, str | None, bool]]:
    antwort = client.get(f"{P}/wertpapiere/{papier}/kurse")
    assert antwort.status_code == 200, antwort.text
    return [
        (k["tag"], k["kurs"], k["herkunft"], k["abweichend"], k["sprung"]) for k in antwort.json()
    ]


def pfad(server: Server, nummer: int = -1) -> tuple[str, dict[str, list[str]]]:
    teile = urlsplit(server.anfragen[nummer].pfad)
    return teile.path, parse_qs(teile.query)


# --- Einschalten --------------------------------------------------------------------------------


def test_standardmaessig_aus_ohne_vorauswahl(client: TestClient, server: Server) -> None:
    stand = client.get(K).json()
    assert (stand["eingeschaltet"], stand["quelle"], stand["faellig"]) == (False, None, False)
    assert [a["quelle"] for a in stand["feste_adressen"]] == ["eodhd"]
    for versuch in (
        client.post(K, json={"anlass": "oeffnen"}),
        client.post(f"{K}/suche", json={"begriff": WELT}),
        client.post(f"{K}/test", json={"wertpapier_id": str(uuid.uuid4())}),
        ordne_zu(client, str(uuid.uuid4())),
    ):
        assert versuch.status_code == 409
    assert server.anfragen == []


def test_feste_adresse_ist_https() -> None:
    assert eodhd.ADRESSE == "https://eodhd.com/api"


def test_einschalten_und_entfernen(client: TestClient) -> None:
    papier = mit_bestand(client)
    antwort = schalte_ein(client)
    assert antwort.status_code == 200, antwort.text
    stand = client.get(K).json()
    assert stand == antwort.json()
    assert (stand["quelle"], stand["schluessel_gespeichert"]) == ("eodhd", True)
    assert (stand["faellig"], stand["kann_suchen"]) == (True, True)
    assert [(p["wertpapier_id"], p["kennung"]) for p in stand["papiere"]] == [(papier, None)]
    assert ordne_zu(client, papier).status_code == 200
    assert client.delete(K).status_code == 204
    assert client.get(K).json()["eingeschaltet"] is False
    # Die Zuordnung bleibt für das nächste Einschalten.
    [eintrag] = schalte_ein(client).json()["papiere"]
    assert (eintrag["kennung"], eintrag["boersenplatz"]) == (KENNUNG, "XX")
    assert client.delete(f"{K}/kennungen/{papier}").status_code == 204
    assert client.delete(f"{K}/kennungen/{papier}").status_code == 404


def test_nur_mit_passwort_sitzung_und_csrf(client: TestClient) -> None:
    assert schalte_ein(client, passwort="falsch-falsch").status_code == 403
    csrf = client.headers.pop(CSRF_HEADER)
    assert schalte_ein(client).status_code == 403
    client.headers[CSRF_HEADER] = csrf
    assert client.get(K).json()["eingeschaltet"] is False
    client.cookies.clear()
    assert client.get(K).status_code == 401


@pytest.mark.parametrize(
    "angaben",
    [
        {"quelle": "sonstwer"},
        {"schluessel": None},
        {"schluessel": "mit leerzeichen"},
        {"adresse": "https://kurse.example/{isin}"},  # nur bei „Eigene Adresse“
        {"fundstellen": FUNDSTELLEN},
        {"quelle": "eigene"},
        {"quelle": "eigene", "adresse": "https://kurse.example/{isin}"},
        {"quelle": "eigene", "adresse": "https://kurse.example/x", "fundstellen": FUNDSTELLEN},
        {
            "quelle": "eigene",
            "schluessel": None,
            "adresse": "https://kurse.example/{isin}?k={schluessel}",
            "fundstellen": FUNDSTELLEN,
        },
        {
            "quelle": "eigene",
            "adresse": "https://kurse.example/{isin}",
            "fundstellen": FUNDSTELLEN | {"kurs": "kurs"},  # Tag mit *, Kurs ohne
        },
    ],
)
def test_ungueltige_angaben(client: TestClient, angaben: dict[str, Any]) -> None:
    antwort = schalte_ein(client, **angaben)
    assert antwort.status_code == 422, antwort.text
    assert "leerzeichen" not in antwort.text
    assert client.get(K).json()["eingeschaltet"] is False


def test_fundstellen_ohne_passwort_aendern(client: TestClient, server: Server) -> None:
    neu = {"tag": "tag", "kurs": "schluss", "waehrung": "waehrung"}
    schalte_ein(client)
    assert client.put(f"{K}/fundstellen", json=neu).status_code == 409
    mit_eigener(client, server)
    assert client.put(f"{K}/fundstellen", json=neu).json()["fundstellen"] == neu
    assert client.put(f"{K}/fundstellen", json=neu | {"tag": "a..b"}).status_code == 422


# --- Zuordnung ----------------------------------------------------------------------------------


def test_suche_zeigt_alle_treffer(client: TestClient, server: Server) -> None:
    """Gesucht wird nach ISIN oder Börsenkürzel; Euro steht oben, ausgewählt wird nichts."""
    schalte_ein(client)
    treffer = {"Code": "TESTW", "Exchange": "XX", "Name": "Welt", "Type": "ETF", "Currency": "EUR"}
    server.antwortet(
        als_json(
            [
                treffer | {"Exchange": "YY", "Currency": "USD"},
                treffer | {"ISIN": WELT},
                treffer | {"Exchange": "ZZ", "Currency": "ZAC"},
                treffer | {"Exchange": "WW"},
            ]
        ),
        als_json([]),
    )
    antwort = client.post(f"{K}/suche", json={"begriff": WELT})
    assert antwort.status_code == 200, antwort.text
    assert [(t["kennung"], t["waehrung"], t["isin"]) for t in antwort.json()] == [
        ("TESTW.XX", "EUR", WELT),
        ("TESTW.WW", "EUR", None),
        ("TESTW.YY", "USD", None),
        ("TESTW.ZZ", "ZAC", None),
    ]
    ort, parameter = pfad(server)
    assert ort == f"/api/search/{WELT}"
    assert (parameter["api_token"], parameter["fmt"]) == ([SCHLUESSEL], ["json"])
    assert client.post(f"{K}/suche", json={"begriff": "AB/../C?x"}).json() == []
    assert pfad(server)[0] == "/api/search/AB%2F..%2FC%3Fx"


def test_kurs_testen_speichert_nichts(client: TestClient, server: Server) -> None:
    papier = mit_bestand(client)
    schalte_ein(client)
    treffer = {"Code": "TESTW", "Exchange": "XX", "Name": "Welt", "Currency": "EUR", "ISIN": AKTIE}
    server.antwortet(
        als_json([treffer | {"Exchange": "YY", "Currency": "USD"}, treffer]),
        zeilen(("2025-06-09", 10.5), ("2025-06-10", 11.25)),
    )
    antwort = client.post(f"{K}/test", json={"wertpapier_id": papier, "kennung": KENNUNG})
    assert antwort.status_code == 200, antwort.text
    assert antwort.json() == {
        "name": "Welt",
        "boersenplatz": "XX",
        "waehrung": "EUR",
        "tag": "2025-06-10",
        "kurs": "11.25",
        "vorlaeufig": False,
        "umrechnung": None,
        "andere_isin": True,
        "zustimmung_noetig": False,
        "ohne_wechselkurs": None,
        "auffaellig": None,
    }
    assert pfad(server)[0] == "/api/eod/TESTW.XX"
    assert kurse(client, papier) == []
    assert client.get(K).json()["papiere"][0]["kennung"] is None


def test_kurs_testen_nach_der_suche_mit_einer_abfrage(client: TestClient, server: Server) -> None:
    """Währung und ISIN kommen aus dem gemerkten Treffer, nicht vom Browser."""
    papier = mit_bestand(client)
    schalte_ein(client)
    treffer = {"Code": "TESTW", "Exchange": "XX", "Name": "Welt", "Currency": "EUR", "ISIN": WELT}
    fremd = treffer | {"Exchange": "YY", "Currency": "USD"}
    server.antwortet(als_json([treffer, fremd]), zeilen(("2025-06-10", 11.25)))
    client.post(f"{K}/suche", json={"begriff": WELT})
    probe = {"wertpapier_id": papier, "kennung": KENNUNG}
    antwort = client.post(f"{K}/test", json=probe)
    assert antwort.status_code == 200, antwort.text
    assert (antwort.json()["name"], antwort.json()["andere_isin"]) == ("Welt", False)
    assert [urlsplit(a.pfad).path for a in server.anfragen] == [
        f"/api/search/{WELT}",
        f"/api/eod/{KENNUNG}",
    ]
    # Eine fremde Währung ist ohne jede Abfrage bekannt, auch wenn der Browser anderes behauptet.
    antwort = client.post(f"{K}/test", json=probe | {"kennung": "TESTW.YY"})
    assert (antwort.status_code, len(server.anfragen)) == (200, 2)
    assert (antwort.json()["waehrung"], antwort.json()["zustimmung_noetig"]) == ("USD", True)
    antwort = ordne_zu(client, papier, "TESTW.YY")
    assert antwort.status_code == 422
    assert "andere Währung" in antwort.json()["detail"]
    behauptet = probe | {"kennung": "TESTW.YY", "waehrung": "EUR"}
    assert client.post(f"{K}/test", json=behauptet).status_code == 422
    # Nach einer neuen Einrichtung fragt der Test wieder beides.
    schalte_ein(client)
    server.antwortet(als_json([treffer]), zeilen(("2025-06-10", 11.25)))
    assert client.post(f"{K}/test", json=probe).status_code == 200
    assert len(server.anfragen) == 4


def test_kurs_testen_mit_unbekannter_waehrung_und_unbekannter_kennung(
    client: TestClient, server: Server
) -> None:
    papier = mit_bestand(client)
    schalte_ein(client)
    treffer = {"Code": "TESTW", "Exchange": "XX", "Name": "Welt", "Currency": "ILA"}
    server.antwortet(als_json([treffer]), als_json([treffer | {"Code": "TESTWX"}]))
    probe = {"wertpapier_id": papier, "kennung": KENNUNG}
    antwort = client.post(f"{K}/test", json=probe)
    assert antwort.status_code == 502
    assert "Kurse in „ILA“. Diese Währung kennt das Programm nicht" in antwort.json()["detail"]
    antwort = client.post(f"{K}/test", json=probe | {"kennung": "ANDERS.XX"})
    assert "kennt diese Kennung nicht" in antwort.json()["detail"]
    assert len(server.anfragen) == 2
    assert client.post(f"{K}/test", json={"wertpapier_id": papier}).status_code == 422
    assert ordne_zu(client, papier, "ANDERS.XX", waehrung="ILA").status_code == 422
    assert ordne_zu(client, papier, None).status_code == 422


# --- Abruf --------------------------------------------------------------------------------------


def test_erfolg_mit_nicht_bereinigtem_schlusskurs(client: TestClient, server: Server) -> None:
    papier = eingerichtet(client)
    server.antwortet(zeilen(("2025-06-06", 10.1), ("2025-06-10", 10.123456789)))
    ergebnis = rufe_ab(client, "oeffnen")
    assert (ergebnis["neue_kurse"], ergebnis["meldung"]) == (2, None)
    assert ergebnis["papiere"] == [
        {"wertpapier_id": papier, "name": "Welt-Fonds", "stand": "neu", "meldung": None}
    ]
    ort, parameter = pfad(server)
    assert ort == f"/api/eod/{KENNUNG}"
    assert (parameter["from"], parameter["to"]) == (["2025-05-28"], ["2025-06-11"])
    assert (parameter["period"], parameter["order"]) == (["d"], ["a"])
    assert kurse(client, papier) == [
        ("2025-06-10", "10.12345679", "quelle", None, False),
        ("2025-06-06", "10.1", "quelle", None, False),
    ]
    stand = client.get(K).json()
    assert (stand["faellig"], stand["letzter"]["offen"]) == (False, 0)
    assert stand["letzter"]["meldung"] is None


def test_beim_oeffnen_nur_einmal_am_tag(
    client: TestClient, server: Server, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Auch ein gescheiterter Abruf wiederholt sich nicht von selbst."""
    eingerichtet(client)
    server.antwortet(als_json({}, 500))
    assert "gestört" in rufe_ab(client, "oeffnen")["meldung"]
    assert rufe_ab(client, "oeffnen") == {
        "papiere": [],
        "neue_kurse": 0,
        "verworfen": 0,
        "unlesbar": 0,
        "meldung": None,
        "ezb_meldung": None,
    }
    assert len(server.anfragen) == 1
    stelle_tag(monkeypatch, date(2025, 6, 12))
    assert client.get(K).json()["faellig"] is True
    server.antwortet(zeilen(("2025-06-11", 10)))
    assert rufe_ab(client, "oeffnen")["neue_kurse"] == 1


def test_vorhandene_tage_nicht_noch_einmal(
    client: TestClient, server: Server, monkeypatch: pytest.MonkeyPatch
) -> None:
    eingerichtet(client)
    server.antwortet(zeilen(("2025-06-09", 10)), zeilen(("2025-06-10", 11)))
    rufe_ab(client)
    rufe_ab(client)
    assert pfad(server)[1]["from"] == ["2025-06-10"]
    stelle_tag(monkeypatch, date(2025, 6, 10))
    assert rufe_ab(client)["papiere"][0]["stand"] == "aktuell"
    stelle_tag(monkeypatch, HEUTE)
    assert rufe_ab(client, "oeffnen")["papiere"][0]["stand"] == "aktuell"
    assert len(server.anfragen) == 2


def vorlaeufige(client: TestClient, papier: str) -> list[tuple[str, str]]:
    antwort = client.get(f"{P}/wertpapiere/{papier}/kurse").json()
    return [(k["tag"], k["kurs"]) for k in antwort if k["vorlaeufig"]]


def test_kurs_vom_freitagmittag_wird_am_montag_ersetzt(
    client: TestClient, server: Server, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Der Kurs vom Tag des Abrufs ist vorläufig, der vom Donnerstag nicht."""
    papier = eingerichtet(client)
    stelle_tag(monkeypatch, date(2025, 6, 13))
    server.antwortet(
        zeilen(("2025-06-12", 10), ("2025-06-13", 10.5)),
        zeilen(("2025-06-13", 10.5)),
        zeilen(("2025-06-12", 99), ("2025-06-13", 11), ("2025-06-16", 11.2)),
    )
    assert rufe_ab(client)["neue_kurse"] == 2
    assert vorlaeufige(client, papier) == [("2025-06-13", "10.5")]
    # Noch einmal am selben Tag: gefragt wird, aber derselbe Kurs ist kein neuer.
    ergebnis = rufe_ab(client)
    assert (ergebnis["neue_kurse"], ergebnis["papiere"][0]["stand"]) == (0, "aktuell")
    stelle_tag(monkeypatch, date(2025, 6, 16))
    assert rufe_ab(client, "oeffnen")["neue_kurse"] == 2
    assert pfad(server)[1]["from"] == ["2025-06-13"]
    assert [k[:3] for k in kurse(client, papier)] == [
        ("2025-06-16", "11.2", "quelle"),
        ("2025-06-13", "11", "quelle"),
        ("2025-06-12", "10", "quelle"),
    ]
    assert vorlaeufige(client, papier) == [("2025-06-16", "11.2")]


def test_vorlaeufiger_kurs_auch_wenn_sonst_nichts_fehlt(
    client: TestClient, server: Server, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Am Samstag fehlt nur der Schlusskurs vom Freitag; danach bleibt es still."""
    papier = eingerichtet(client)
    stelle_tag(monkeypatch, date(2025, 6, 13))
    server.antwortet(zeilen(("2025-06-13", 10.5)), zeilen(("2025-06-13", 11)))
    rufe_ab(client)
    stelle_tag(monkeypatch, date(2025, 6, 14))
    assert rufe_ab(client, "oeffnen")["neue_kurse"] == 1
    assert kurse(client, papier)[0][:2] == ("2025-06-13", "11")
    stelle_tag(monkeypatch, date(2025, 6, 15))
    assert rufe_ab(client, "oeffnen")["papiere"][0]["stand"] == "aktuell"
    assert len(server.anfragen) == 2


def test_vorlaeufiger_kurs_neben_einem_von_hand(
    client: TestClient, server: Server, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Ersetzt wird nur der Kurs der Quelle, der daneben steht; der von Hand bleibt."""
    papier = eingerichtet(client)
    server.antwortet(zeilen(("2025-06-11", 10.5)), zeilen(("2025-06-11", 11)))
    rufe_ab(client)
    setze_kurs(client, papier, "2025-06-11", "10.8")
    assert vorlaeufige(client, papier) == []
    stelle_tag(monkeypatch, date(2025, 6, 12))
    assert rufe_ab(client, "oeffnen")["neue_kurse"] == 0
    assert kurse(client, papier) == [("2025-06-11", "10.8", "hand", "11", False)]
    kurs_id = client.get(f"{P}/wertpapiere/{papier}/kurse").json()[0]["id"]
    assert client.delete(f"{P}/kurse/{kurs_id}").status_code == 204
    assert kurse(client, papier) == [("2025-06-11", "11", "quelle", None, False)]
    assert vorlaeufige(client, papier) == []


def test_vorlaeufiger_kurs_ohne_nachfolger(
    client: TestClient, server: Server, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Nennt die Quelle den Tag nicht mehr, fragt das Programm nach 14 Tagen nicht weiter."""
    papier = eingerichtet(client)
    server.antwortet(zeilen(("2025-06-11", 10.5)), zeilen(("2025-06-12", 11)), als_json([]))
    rufe_ab(client)
    stelle_tag(monkeypatch, date(2025, 6, 25))
    rufe_ab(client)
    assert pfad(server)[1]["from"] == ["2025-06-11"]
    stelle_tag(monkeypatch, date(2025, 6, 26))
    rufe_ab(client)
    assert pfad(server)[1]["from"] == ["2025-06-13"]
    assert vorlaeufige(client, papier) == [("2025-06-11", "10.5")]


def test_einzelner_eintrag_ohne_kurs_verwirft_die_anderen_nicht(
    client: TestClient, server: Server
) -> None:
    papier = eingerichtet(client)
    gut = {"date": "2025-06-10", "close": 10}
    server.antwortet(als_json([{"hinweis": "erfunden"}, gut]), als_json([{"hinweis": "erfunden"}]))
    ergebnis = rufe_ab(client)
    assert (ergebnis["neue_kurse"], ergebnis["unlesbar"], ergebnis["verworfen"]) == (1, 1, 0)
    assert "nicht lesbar" in rufe_ab(client)["papiere"][0]["meldung"]
    assert [k[0] for k in kurse(client, papier)] == ["2025-06-10"]


def test_nur_wertpapiere_mit_bestand_und_kennung(client: TestClient, server: Server) -> None:
    """Verkauftes, Anleihen und nicht Zugeordnetes kosten keine Abfrage."""
    anleihe = mit_bestand(client, ANLEIHE, "Musteranleihe", art="anleihe")
    depot, weg = neues_depot(client), neues_papier(client, "ZZ00TESTNEU2", "Verkauft")
    angelegt(sende(client, depot, "kauf", weg, stueck="1", betrag="5.00"))
    angelegt(sende(client, depot, "verkauf", weg, stueck="1", betrag="5.00"))
    offen = neues_papier(client, AKTIE, "Zett-Aktie", "aktie")
    angelegt(sende(client, depot, "kauf", offen, stueck="1", betrag="5.00"))
    schalte_ein(client)
    assert ordne_zu(client, weg).status_code == 200
    antwort = ordne_zu(client, anleihe)
    assert antwort.status_code == 409
    assert "Anleihen" in antwort.json()["detail"]
    assert client.post(f"{K}/test", json={"wertpapier_id": anleihe, "kennung": "X.Y"}).status_code
    assert [(p["name"], p["stand"]) for p in rufe_ab(client)["papiere"]] == [
        ("Musteranleihe", "anleihe"),
        ("Zett-Aktie", "ohne_kennung"),
    ]
    assert server.anfragen == []


def zwei_papiere(client: TestClient) -> tuple[str, str]:
    erstes = eingerichtet(client)
    zweites = mit_bestand(client, AKTIE, "Zett-Aktie", art="aktie")
    assert ordne_zu(client, zweites, "ZETT.XX").status_code == 200
    return erstes, zweites


@pytest.mark.parametrize(
    ("status", "text_der_meldung"),
    [
        (401, "nimmt den API-Schlüssel nicht an"),
        (402, "Grenze deines Tarifs"),
        (429, "Grenze deines Tarifs"),
        (503, "gestört"),
        (302, "leitet auf eine andere Adresse"),
    ],
)
def test_anhalten_und_sagen_was_fehlt(
    client: TestClient, server: Server, status: int, text_der_meldung: str
) -> None:
    """Der letzte Kurs bleibt mit seinem Datum stehen, das zweite Papier wird nicht gefragt."""
    erstes, _ = zwei_papiere(client)
    setze_kurs(client, erstes, "2025-05-02", "9.00")
    server.antwortet(als_json({"message": f"token {SCHLUESSEL}"}, status))
    antwort = client.post(K, json={"anlass": "knopf"})
    assert SCHLUESSEL not in antwort.text
    ergebnis = antwort.json()
    assert text_der_meldung in ergebnis["meldung"]
    assert [p["stand"] for p in ergebnis["papiere"]] == ["offen", "offen"]
    assert len(server.anfragen) == 1
    assert [k[:3] for k in kurse(client, erstes)] == [("2025-05-02", "9", "hand")]
    letzter = client.get(K).json()["letzter"]
    assert letzter["offen"] == 2
    assert text_der_meldung in letzter["meldung"]


@pytest.mark.parametrize(
    ("antwort", "text_der_meldung"),
    [
        (als_json("Ticker Not Found.", 404), "kennt diese Kennung nicht"),
        (als_json({}, 403), "Tarif beim Anbieter enthält"),
        (als_json({"error": "x"}), "nicht lesbar"),
        (Antwort(["<html>"]), "nicht lesbar"),
        (Antwort(["[" * 100_000]), "nicht lesbar"),
        (Antwort(['[{"date": "2025-06-10", "close": NaN}]']), "nicht lesbar"),
        (zeilen(("2025-06-10", None)), "nicht lesbar"),
        (als_json([{"date": "2025-06-10", "adjusted_close": 5}]), "nicht lesbar"),
    ],
)
def test_fehler_eines_papiers_haelt_die_anderen_nicht_auf(
    client: TestClient, server: Server, antwort: Antwort, text_der_meldung: str
) -> None:
    zwei_papiere(client)
    server.antwortet(antwort, zeilen(("2025-06-10", 5)))
    ergebnis = rufe_ab(client)
    erstes, zweites = ergebnis["papiere"]
    assert (erstes["stand"], zweites["stand"]) == ("fehler", "neu")
    assert text_der_meldung in erstes["meldung"]
    assert ergebnis["meldung"] is None
    letzter = client.get(K).json()["letzter"]
    assert (letzter["offen"], letzter["meldung"]) == (
        1,
        "Nicht alle Kurse ließen sich abrufen.",
    )


def test_zeitueberschreitung_und_zu_grosse_antwort(
    client: TestClient, server: Server, monkeypatch: pytest.MonkeyPatch
) -> None:
    eingerichtet(client)
    monkeypatch.setattr(lauf, "GRENZEN", Grenzen(ohne_daten=1, bytes_hoechstens=1000))
    server.antwortet(Antwort(["["], schweigt=True), Antwort([" " * 5000]))
    assert "zu lange nicht geantwortet" in rufe_ab(client)["meldung"]
    assert "zu groß" in rufe_ab(client)["papiere"][0]["meldung"]


def test_kein_aktueller_kurs(client: TestClient, server: Server) -> None:
    """Ein leeres Ergebnis ist kein Fehler, aber es steht da."""
    eingerichtet(client)
    server.antwortet(als_json([]))
    assert rufe_ab(client)["papiere"][0]["stand"] == "kein_kurs"


def test_zukunft_null_und_negativ_werden_verworfen(client: TestClient, server: Server) -> None:
    papier = eingerichtet(client)
    server.antwortet(
        zeilen(("2025-06-06", 0), ("2025-06-09", -3), ("2025-06-10", 7), ("2025-06-12", 8))
    )
    ergebnis = rufe_ab(client)
    assert (ergebnis["neue_kurse"], ergebnis["verworfen"]) == (1, 3)
    assert [k[0] for k in kurse(client, papier)] == ["2025-06-10"]


def test_kurs_von_hand_hat_vorrang(client: TestClient, server: Server) -> None:
    """Weicht die Quelle ab, steht ihr Kurs daneben; nach dem Löschen gilt er."""
    papier = eingerichtet(client)
    setze_kurs(client, papier, "2025-06-09", "10")
    setze_kurs(client, papier, "2025-06-10", "10")
    server.antwortet(zeilen(("2025-06-09", 10), ("2025-06-10", 10.4)))
    assert rufe_ab(client)["neue_kurse"] == 0
    assert kurse(client, papier) == [
        ("2025-06-10", "10", "hand", "10.4", False),
        ("2025-06-09", "10", "hand", None, False),
    ]
    neuester = client.get(f"{P}/wertpapiere/{papier}/kurse").json()[0]["id"]
    assert client.delete(f"{P}/kurse/{neuester}").status_code == 204
    assert kurse(client, papier)[0] == ("2025-06-10", "10.4", "quelle", None, False)
    # Umgekehrt: Ein Kurs von Hand ersetzt den abgerufenen, der daneben stehen bleibt.
    setze_kurs(client, papier, "2025-06-10", "10.2")
    assert kurse(client, papier)[0] == ("2025-06-10", "10.2", "hand", "10.4", False)


def test_sprung_wird_markiert_nicht_verworfen(client: TestClient, server: Server) -> None:
    papier = eingerichtet(client)
    server.antwortet(zeilen(("2025-06-06", 100), ("2025-06-09", 130), ("2025-06-10", 131)))
    rufe_ab(client)
    assert [(k[1], k[4]) for k in kurse(client, papier)] == [
        ("131", False),
        ("130", True),
        ("100", False),
    ]


def test_teilung_zwischen_zwei_kursen(client: TestClient, server: Server) -> None:
    """Der Kurs halbiert sich durch die Teilung; das ist kein Sprung, und nichts wird bereinigt."""
    papier = eingerichtet(client)
    server.antwortet(zeilen(("2025-06-06", 100), ("2025-06-10", 50)))
    rufe_ab(client)
    assert [(k[1], k[4]) for k in kurse(client, papier)] == [("50", True), ("100", False)]
    [depot] = client.get(f"{P}/depots").json()
    teilung = sende(client, depot["id"], "teilung", papier, tag="2025-06-09", neu="2", alt="1")
    angelegt(teilung)
    assert [(k[1], k[4]) for k in kurse(client, papier)] == [("50", False), ("100", False)]
    [position] = lies(client, depot["id"])["positionen"]
    assert (position["stueck"], position["kurswert"]) == ("4", "200.00")
    [eintrag] = client.get(f"{P}/wertpapiere").json()
    assert (eintrag["kurs"]["herkunft"], eintrag["kurs"]["sprung"]) == ("quelle", False)


def test_aeltere_kurse_nachladen(client: TestClient, server: Server) -> None:
    """Vom ersten Vorgang bis vor den ältesten Kurs der Quelle, ohne vorhandene Tage."""
    papier = eingerichtet(client)
    server.antwortet(
        zeilen(("2025-06-10", 10)), zeilen(("2025-02-03", 9), ("2025-02-04", 9.1)), als_json([])
    )
    rufe_ab(client)
    assert rufe_ab(client, "nachladen")["neue_kurse"] == 2
    parameter = pfad(server)[1]
    assert (parameter["from"], parameter["to"]) == (["2025-02-03"], ["2025-06-09"])
    assert rufe_ab(client, "nachladen")["papiere"][0]["stand"] == "aktuell"
    assert len(server.anfragen) == 2
    assert len(kurse(client, papier)) == 3


def test_nur_ein_abruf_zugleich(client: TestClient, server: Server, umgebung: Umgebung) -> None:
    eingerichtet(client)
    erika = uuid.UUID(benutzer_id(client, ANMELDENAME))
    lauf._LAUFENDE.add(erika)  # pyright: ignore[reportPrivateUsage]
    try:
        assert client.post(K, json={"anlass": "knopf"}).status_code == 409
    finally:
        lauf._LAUFENDE.discard(erika)  # pyright: ignore[reportPrivateUsage]
    server.antwortet(zeilen(("2025-06-10", 10)))
    assert rufe_ab(client)["neue_kurse"] == 1


# --- Eigene Adresse -----------------------------------------------------------------------------


def test_eigene_adresse_nur_mit_isin(client: TestClient, server: Server) -> None:
    """Ohne {kennung} braucht es keine Zuordnung; der Schlüssel steht im Kopf der Anfrage."""
    papier = mit_bestand(client)
    mit_eigener(client, server)
    stand = client.get(K).json()
    assert (stand["braucht_kennung"], stand["kann_suchen"]) == (False, False)
    server.antwortet(
        als_json({"waehrung": "EUR", "kurse": [{"tag": "2025-06-10", "schluss": "12.30"}]})
    )
    assert rufe_ab(client)["neue_kurse"] == 1
    assert server.anfragen[0].pfad == f"/{WELT}"
    assert server.anfragen[0].kopf["authorization"] == f"Bearer {SCHLUESSEL}"
    assert kurse(client, papier) == [("2025-06-10", "12.3", "quelle", None, False)]
    assert client.post(f"{K}/suche", json={"begriff": WELT}).status_code == 409


def test_eigene_adresse_mit_zeitraum_und_unix_zeit(client: TestClient, server: Server) -> None:
    """Verbreitete Form: Zeitpunkte und Kurse in zwei Listen, ``null`` an Tagen ohne Handel."""
    papier = mit_bestand(client)
    mit_eigener(client, server, "/{isin}?a={von}&b={bis}&p1={von_unix}&p2={bis_unix}")
    stellen = {"tag": "zeit.*", "kurs": "schluss.*", "waehrung": "waehrung"}
    assert client.put(f"{K}/fundstellen", json=stellen).status_code == 200
    server.antwortet(
        als_json(
            {
                "waehrung": "EUR",
                "zeit": [1749420000, 1749506400, 1749592800],
                "schluss": [10.5, None, 11],
            }
        )
    )
    assert rufe_ab(client)["neue_kurse"] == 2
    assert pfad(server)[1] == {
        "a": ["2025-05-28"],
        "b": ["2025-06-11"],
        "p1": ["1748383200"],
        "p2": ["1749679199"],
    }
    assert [k[:2] for k in kurse(client, papier)] == [("2025-06-11", "11"), ("2025-06-09", "10.5")]


def test_eigene_adresse_mit_schluessel_in_der_url(client: TestClient, server: Server) -> None:
    papier = mit_bestand(client)
    mit_eigener(client, server, "/k?p={kennung}&key={schluessel}", schluessel="a&b=c")
    assert ordne_zu(client, papier, "x&y/z").status_code == 200
    server.antwortet(als_json({"waehrung": "USD", "kurse": [{"tag": "2025-06-10", "schluss": 1}]}))
    ergebnis = rufe_ab(client)
    assert pfad(server) == ("/k", {"p": ["x&y/z"], "key": ["a&b=c"]})
    assert "authorization" not in server.anfragen[0].kopf
    assert "Kurse in US-Dollar (USD)" in ergebnis["papiere"][0]["meldung"]
    assert kurse(client, papier) == []


def test_adresse_auf_einen_dienst_der_installation(client: TestClient, server: Server) -> None:
    """Für private Adressen gelten dieselben Regeln wie beim Chat."""

    async def loese_auf(_name: str, _port: int) -> Sequence[str]:
        return ["172.18.0.2"]

    netze = frozenset({ip_network("172.18.0.0/16")})
    papier = mit_bestand(client)
    cast("FastAPI", client.app).state.ausgang = Ausgang(
        regel=Netzregel(loese_auf=loese_auf, netze=lambda: netze)
    )
    mit_eigener(client, server)
    antwort = client.post(f"{K}/test", json={"wertpapier_id": papier})
    assert antwort.status_code == 422
    assert "gesperrt" in antwort.json()["detail"]
    assert "gesperrt" in rufe_ab(client)["meldung"]
    assert server.anfragen == []


# --- Nur für sich selbst ------------------------------------------------------------------------


def test_jede_person_nur_fuer_sich(umgebung: Umgebung, server: Server) -> None:
    """Auch die Verwalterin sieht und nutzt weder Zugang noch Zuordnungen noch Kurse anderer."""
    client = umgebung.client
    zu_dritt(umgebung)
    als(client, "jonas")
    papier = mit_bestand(client)
    schalte_ein(client, passwort=PASSWOERTER["jonas"], schluessel="schluessel-jonas")
    assert ordne_zu(client, papier).status_code == 200
    als(client, ANMELDENAME)
    assert client.get(K).json()["eingeschaltet"] is False
    assert client.post(K, json={"anlass": "knopf"}).status_code == 409
    eigenes = mit_bestand(client)
    stand = schalte_ein(client).json()
    assert [(p["wertpapier_id"], p["kennung"]) for p in stand["papiere"]] == [(eigenes, None)]
    assert ordne_zu(client, papier).status_code == 404
    assert client.delete(f"{K}/kennungen/{papier}").status_code == 404
    probe = {"wertpapier_id": papier, "kennung": KENNUNG}
    assert client.post(f"{K}/test", json=probe).status_code == 404
    assert client.get(f"{P}/wertpapiere/{papier}/kurse").status_code == 404
    assert rufe_ab(client)["papiere"][0]["stand"] == "ohne_kennung"
    assert server.anfragen == []
    # Erikas Entfernen und Abrufen lässt Jonas unberührt, und er nutzt nur seinen Schlüssel.
    assert client.delete(K).status_code == 204
    als(client, "jonas")
    assert client.get(K).json()["faellig"] is True
    server.antwortet(zeilen(("2025-06-10", 5)))
    assert rufe_ab(client)["neue_kurse"] == 1
    assert pfad(server)[1]["api_token"] == ["schluessel-jonas"]
    als(client, ANMELDENAME)
    assert kurse(client, eigenes) == []


def test_treffer_einer_anderen_person_nuetzen_nichts(umgebung: Umgebung, server: Server) -> None:
    """Nur wer selbst gesucht hat, testet mit einer Abfrage."""
    client = umgebung.client
    zu_dritt(umgebung)
    treffer = {"Code": "TESTW", "Exchange": "XX", "Name": "Welt", "Currency": "EUR"}
    als(client, "jonas")
    schalte_ein(client, passwort=PASSWOERTER["jonas"])
    server.antwortet(als_json([treffer]))
    assert len(client.post(f"{K}/suche", json={"begriff": WELT}).json()) == 1
    als(client, ANMELDENAME)
    papier = mit_bestand(client)
    schalte_ein(client)
    server.antwortet(als_json([]))
    antwort = client.post(f"{K}/test", json={"wertpapier_id": papier, "kennung": KENNUNG})
    assert "kennt diese Kennung nicht" in antwort.json()["detail"]
    assert pfad(server)[0] == "/api/search/TESTW"


# --- Der Schlüssel bleibt geheim und verschwindet -------------------------------------------------


def test_url_schluessel_und_kennung_in_keinem_protokoll(
    client: TestClient, server: Server, umgebung: Umgebung, caplog: pytest.LogCaptureFixture
) -> None:
    """Der Anbieter verlangt den Schlüssel in der URL; sie steht in keinem Protokoll und keiner
    Fehlermeldung, auch nicht auf der Stufe DEBUG."""
    papier = eingerichtet(client)
    treffer = {"Code": "TESTW", "Exchange": "XX", "Name": "Welt", "Currency": "EUR"}
    server.antwortet(
        als_json([treffer]),
        zeilen(("2025-06-10", 77.31)),
        als_json([treffer]),
        als_json({"message": f"api_token={SCHLUESSEL}"}, 401),
        zeilen(("2025-06-10", 77.31)),
        Antwort([], 302, {"Location": f"http://kurse.test/?api_token={SCHLUESSEL}"}),
    )
    probe = {"wertpapier_id": papier, "kennung": KENNUNG}
    with caplog.at_level(logging.DEBUG):
        antworten = [
            client.post(f"{K}/test", json=probe),
            client.post(f"{K}/suche", json={"begriff": WELT}),
            client.post(f"{K}/test", json=probe),
            client.post(K, json={"anlass": "knopf"}),
            client.post(K, json={"anlass": "knopf"}),
            client.get(K),
        ]
        server.losgelassen.set()
        cast("FastAPI", client.app).state.ausgang = Ausgang(regel=Netzregel(loopback=True))
        antworten.append(client.post(K, json={"anlass": "knopf"}))  # Name ohne Adresse
    assert [a.status_code for a in antworten] == [200, 200, 502, 200, 200, 200, 200]
    for teil in (SCHLUESSEL, SCHLUESSEL[:8], SCHLUESSEL[-6:]):
        assert all(teil not in a.text for a in antworten)
        assert teil not in caplog.text
    for geheim in ("api_token", "/api/eod", "TESTW", WELT, "77.31", "Welt-Fonds", "kurse.test"):
        assert geheim not in caplog.text, geheim
    meldungen = [r.getMessage() for r in caplog.records if r.name.startswith("app.module.depot")]
    assert [m.split(":")[0] for m in meldungen] == [
        "Kurstest",
        "Kurssuche",
        "Kurstest",
        *["Kursabruf"] * 3,
    ]
    assert [m.rsplit(" ", 1)[-1] for m in meldungen] == [
        "ok",
        "ok",
        "schluessel",
        "ok",
        "weiterleitung",
        "nicht_erreichbar",
    ]
    with umgebung.fabrik() as session:
        for tabelle in ("kursquelle", "kurs_kennung"):
            befehl = f"SELECT CAST(t AS text) FROM {tabelle} t"  # noqa: S608 - feste Namen
            zeile = session.execute(text(befehl)).scalar_one()
            for klartext in (SCHLUESSEL, KENNUNG):
                assert klartext not in zeile
                assert klartext.encode().hex() not in zeile


def test_schluessel_oeffnet_sich_nur_unter_seiner_person(umgebung: Umgebung) -> None:
    client = umgebung.client
    zu_dritt(umgebung)
    schalte_ein(client)
    als(client, "jonas")
    schalte_ein(client, passwort=PASSWOERTER["jonas"])
    als(client, ANMELDENAME)
    erika, jonas = (uuid.UUID(benutzer_id(client, name)) for name in (ANMELDENAME, "jonas"))
    with umgebung.fabrik() as session:
        handle_als(session, erika)
        bund = schluesselbund_des_benutzers(session, erika, dek_des_clients(umgebung))
        zugang = zugang_der_person(session, erika, bund)
        assert zugang.schluessel == SCHLUESSEL
        assert SCHLUESSEL not in repr(zugang)
        session.get_one(KursquelleZeile, jonas).schluessel = session.get_one(
            KursquelleZeile, erika
        ).schluessel
        session.flush()
        with pytest.raises(NichtMoeglichError):
            zugang_der_person(session, jonas, bund)


def test_audit_log_nennt_felder_nie_werte(
    client: TestClient, server: Server, umgebung: Umgebung
) -> None:
    """Ein Abruf ist kein eigener Eintrag bei der Einrichtung."""
    eingerichtet(client)
    server.antwortet(zeilen(("2025-06-10", 5)))
    rufe_ab(client)
    schalte_ein(client, schluessel="neuer-schluessel")
    client.delete(K)
    with umgebung.fabrik() as session:
        session.execute(text("SET CONSTRAINTS ALL IMMEDIATE"))
        eintraege = session.execute(
            text(
                "SELECT entitaet_typ, aktion, felder FROM audit_log"
                " WHERE entitaet_typ IN ('kursquelle', 'kurs_kennung', 'kurs') ORDER BY id"
            )
        ).all()
    assert [tuple(e) for e in eintraege] == [
        ("kursquelle", "anlegen", None),
        ("kurs_kennung", "anlegen", None),
        ("kurs", "anlegen", None),
        ("kursquelle", "aendern", ["schluessel"]),
        ("kursquelle", "loeschen", None),
    ]


def test_passwort_vergessen_loescht_den_zugang(umgebung: Umgebung) -> None:
    client = umgebung.client
    schluessel = richte_ein(client)["wiederherstellungsschluessel"]
    papier = eingerichtet(client)
    antwort = vergessen(client, schluessel)
    assert antwort.status_code == 200, antwort.text
    client.headers[CSRF_HEADER] = antwort.json()["csrf_token"]
    assert client.get(K).json()["eingeschaltet"] is False
    assert client.get(f"{P}/wertpapiere/{papier}/kurse").status_code == 200


def test_entfernen_einer_person_und_schluesselwechsel(umgebung: Umgebung) -> None:
    """Jonas’ Zugang verschwindet; Erikas kommt mit dem neuen DEK und bleibt lesbar."""
    client = umgebung.client
    zu_dritt(umgebung)
    als(client, "jonas")
    schalte_ein(client, passwort=PASSWOERTER["jonas"])
    als(client, ANMELDENAME)
    eingerichtet(client)
    vorher = dek_des_clients(umgebung)
    assert entferne(client, "jonas").status_code == 200
    assert client.post("/api/schluesselwechsel/abschnitt").json()["laeuft"] is False
    dek = dek_des_clients(umgebung)
    assert dek != vorher
    [papier] = client.get(K).json()["papiere"]
    assert papier["kennung"] == KENNUNG
    with umgebung.fabrik() as session:
        zeile = session.scalars(select(KursquelleZeile)).one()
        assert zeile.schluesselversion == 2
        bund = schluesselbund_des_benutzers(session, zeile.benutzer_id, dek)
        assert zugang_der_person(session, zeile.benutzer_id, bund).schluessel == SCHLUESSEL


def test_wertpapier_loeschen_nimmt_kennung_mit(client: TestClient, umgebung: Umgebung) -> None:
    papier = neues_papier(client)
    schalte_ein(client)
    assert ordne_zu(client, papier).status_code == 200
    assert client.delete(f"{P}/wertpapiere/{papier}").status_code == 204
    with umgebung.fabrik() as session:
        assert session.scalar(text("SELECT count(*) FROM kurs_kennung")) == 0


def test_schnittstelle_bietet_keinen_schluessel_an() -> None:
    wurzel = Path(__file__).resolve().parents[3]
    schemas = json.loads((wurzel / "frontend" / "openapi.json").read_text(encoding="utf-8"))[
        "components"
    ]["schemas"]
    assert "schluessel" in schemas["KursabrufEingabe"]["properties"]
    assert "schluessel" not in schemas["KursabrufAusgabe"]["properties"]
