# SPDX-License-Identifier: AGPL-3.0-or-later
"""Kurse in fremder Währung über die Schnittstelle (Fachkonzept Kap. 5.7, 11.1; E-75).

Anbieter und EZB sind nachgestellte Server auf diesem Rechner; kein Test ruft echte auf. Alle
Wertpapiere, Kennungen, Kurse und Wechselkurse sind erfunden.
"""

import logging
from collections.abc import Iterator
from datetime import date
from pathlib import Path
from typing import Any, cast

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import Engine, text

from app.kern.wechselkurse import ezb as kern_ezb
from app.module.depot.kursabruf import eodhd
from tests.anmeldung import ANMELDENAME, PASSWORT
from tests.api.test_depot_api import AKTIE, WELT, P, angelegt, sende, setze_kurs
from tests.api.test_depot_kursabruf_api import (
    HEUTE,
    KENNUNG,
    SCHLUESSEL,
    K,
    eingerichtet,
    kurse,
    mit_bestand,
    mit_eigener,
    ordne_zu,
    rufe_ab,
    schalte_ein,
    stelle_tag,
    zeilen,
)
from tests.api.test_konten_api import offene_umgebung
from tests.api.test_schluesselwechsel_api import PASSWOERTER, Umgebung, als, zu_dritt
from tests.api.test_zugang_api import richte_ein
from tests.kern.sprachmodell.anbieter import (
    Antwort,
    Server,
    als_json,
    ausgang,
    nachgestellter_anbieter,
)
from tests.kern.wechselkurse.ezb import antwort as ezb_antwort

Tage = dict[str, dict[str, str]]

# Der 9. Juni ist hier ein erfundener Feiertag der EZB, der 11. ist heute und noch nicht erschienen.
KURSTAFEL: Tage = {
    "2025-03-20": {"USD": "1.60", "GBP": "0.80"},
    "2025-06-05": {"USD": "1.20", "GBP": "0.80"},
    "2025-06-06": {"USD": "1.25", "GBP": "0.85"},
    "2025-06-10": {"USD": "1.50", "GBP": "0.90"},
}
SAMSTAG = date(2025, 6, 14)
BIS_FREITAG: Tage = {"2025-06-12": {"USD": "1.25"}, "2025-06-13": {"USD": "1.50"}}
TREFFER = {"Code": "TESTW", "Exchange": "XX", "Name": "Welt", "Currency": "USD", "ISIN": WELT}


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


def stimme_zu(client: TestClient) -> Any:
    antwort = client.put("/api/wechselkurse/zustimmung")
    assert antwort.status_code == 200, antwort.text
    return antwort.json()


def mit_dollar(client: TestClient, waehrung: str = "USD") -> str:
    papier = mit_bestand(client)
    assert schalte_ein(client).status_code == 200
    stimme_zu(client)
    assert ordne_zu(client, papier, waehrung=waehrung).status_code == 200
    return papier


def umgerechnet(client: TestClient, papier: str) -> list[tuple[Any, ...]]:
    """Tag und Kurs in Euro, dann Kurs und Währung der Quelle, Referenzkurs, sein Tag, vorläufig;
    alle zum Kurs der EZB."""
    gelesen = client.get(f"{P}/wertpapiere/{papier}/kurse").json()
    assert not any(k["umrechnung"] and k["umrechnung"].pop("eigener") for k in gelesen)
    return [(k["tag"], k["kurs"], *(k["umrechnung"] or {}).values()) for k in gelesen]


def ezb_pfade(ezb: Server) -> list[str]:
    return [a.pfad for a in ezb.anfragen]


# --- Zustimmung, Test und Zuordnung -------------------------------------------------------------


def test_vor_der_zustimmung_geht_nichts_zur_ezb(
    client: TestClient, server: Server, ezb: Server
) -> None:
    """Der Test nennt die Währung; ohne Zustimmung kostet er keinen Kurs und speichert nichts."""
    papier = mit_bestand(client)
    schalte_ein(client)
    assert client.get(K).json()["ezb_zugestimmt"] is False
    server.antwortet(als_json([TREFFER]))
    probe = {"wertpapier_id": papier, "kennung": KENNUNG}
    erste = client.post(f"{K}/test", json=probe).json()
    assert (erste["waehrung"], erste["zustimmung_noetig"]) == ("USD", True)
    assert (erste["kurs"], erste["tag"]) == (None, None)
    assert ordne_zu(client, papier, waehrung="USD").status_code == 409
    assert (len(server.anfragen), ezb.anfragen) == (1, [])

    assert stimme_zu(client)["zugestimmt"] is True
    assert client.get(K).json()["ezb_zugestimmt"] is True
    server.antwortet(zeilen(("2025-06-10", 141)))
    ezb.antwortet(ezb_antwort(KURSTAFEL))
    zweite = client.post(f"{K}/test", json=probe).json()
    assert (zweite["tag"], zweite["kurs"], zweite["zustimmung_noetig"]) == (
        "2025-06-10",
        "94",
        False,
    )
    assert zweite["umrechnung"] == {
        "kurs": "141",
        "waehrung": "USD",
        "referenzkurs": "1.5",
        "tag": "2025-06-10",
        "vorlaeufig": False,
        "eigener": False,
    }
    assert ordne_zu(client, papier, waehrung="USD").status_code == 200
    assert client.get(K).json()["papiere"][0]["waehrung"] == "USD"
    # Die Wechselkurse sind nun da; der erste Abruf fragt nur den Anbieter.
    server.antwortet(zeilen(("2025-06-10", 141)))
    assert rufe_ab(client)["neue_kurse"] == 1
    assert ezb_pfade(ezb) == ["/eurofxref-hist-90d.xml"]
    # Eine neue Einrichtung fragt nicht noch einmal nach der Zustimmung.
    assert schalte_ein(client).json()["ezb_zugestimmt"] is True


def test_anfrage_an_die_ezb_verraet_nichts(
    client: TestClient, server: Server, ezb: Server, caplog: pytest.LogCaptureFixture
) -> None:
    mit_dollar(client)
    server.antwortet(zeilen(("2025-06-10", 77.31)))
    ezb.antwortet(ezb_antwort(KURSTAFEL))
    with caplog.at_level(logging.DEBUG):
        rufe_ab(client)
    [anfrage] = ezb.anfragen
    assert (anfrage.methode, anfrage.koerper) == ("GET", None)
    gesendet = f"{anfrage.pfad} {anfrage.kopf}"
    for geheim in (WELT, KENNUNG, "TESTW", "USD", SCHLUESSEL):
        assert geheim not in gesendet, geheim
    assert not {"cookie", "referer", "authorization"} & anfrage.kopf.keys()
    for geheim in (WELT, "TESTW", "USD", "77.31", "51.54", SCHLUESSEL):
        assert geheim not in caplog.text, geheim
    orte = ("app.module.depot", "app.kern.wechselkurse")
    meldungen = [r.getMessage() for r in caplog.records if r.name.startswith(orte)]
    assert [m.split(":")[0] for m in meldungen] == ["Wechselkurse", "Kursabruf"]


def test_depot_nur_in_euro_ruft_die_ezb_nie(
    client: TestClient, server: Server, ezb: Server
) -> None:
    """Auch nicht mit Zustimmung, beim Nachladen oder mit einem verkauften Dollar-Papier."""
    eingerichtet(client)
    stimme_zu(client)
    verkauft = mit_bestand(client, AKTIE, "Zett-Aktie", art="aktie")
    assert ordne_zu(client, verkauft, "ZETT.XX", waehrung="USD").status_code == 200
    # Beide Depots können denselben Zeitstempel haben; die Reihenfolge der Liste sagt nichts.
    alle = [client.get(f"{P}/depots/{d['id']}").json() for d in client.get(f"{P}/depots").json()]
    [depot] = [d["id"] for d in alle if d["vorgaenge"][0]["wertpapier_id"] == verkauft]
    angelegt(sende(client, depot, "verkauf", verkauft, stueck="2", betrag="5.00"))
    server.antwortet(zeilen(("2025-06-10", 10)), zeilen(("2025-02-04", 9)))
    assert rufe_ab(client, "oeffnen")["neue_kurse"] == 1
    assert rufe_ab(client, "nachladen")["neue_kurse"] == 1
    assert ezb.anfragen == []


def test_alte_zuordnung_ohne_zustimmung_fragt_auch_den_anbieter_nicht(
    client: TestClient, server: Server, ezb: Server
) -> None:
    mit_dollar(client)
    assert client.delete("/api/wechselkurse/zustimmung").json()["zugestimmt"] is False
    ergebnis = rufe_ab(client)
    assert [p["stand"] for p in ergebnis["papiere"]] == ["ohne_zustimmung"]
    assert (server.anfragen, ezb.anfragen) == ([], [])


# --- Umrechnung ---------------------------------------------------------------------------------


def test_werktag_wochenende_und_feiertag(client: TestClient, server: Server, ezb: Server) -> None:
    papier = mit_dollar(client)
    server.antwortet(
        zeilen(("2025-06-06", 100), ("2025-06-07", 101), ("2025-06-09", 102), ("2025-06-10", 100))
    )
    ezb.antwortet(ezb_antwort(KURSTAFEL))
    ergebnis = rufe_ab(client)
    assert (ergebnis["neue_kurse"], ergebnis["papiere"][0]["stand"]) == (4, "neu")
    assert umgerechnet(client, papier) == [
        ("2025-06-10", "66.66666667", "100", "USD", "1.5", "2025-06-10", False),
        ("2025-06-09", "81.6", "102", "USD", "1.25", "2025-06-06", False),
        ("2025-06-07", "80.8", "101", "USD", "1.25", "2025-06-06", False),
        ("2025-06-06", "80", "100", "USD", "1.25", "2025-06-06", False),
    ]


def test_vor_erscheinen_vorlaeufig_und_am_tag_danach_neu(
    client: TestClient, server: Server, ezb: Server, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Die Quelle nennt am 12. den Schlusskurs vom 11.; der 11. bekommt seinen Referenzkurs."""
    papier = mit_dollar(client)
    server.antwortet(zeilen(("2025-06-11", 150)), zeilen(("2025-06-11", 162.24)))
    ezb.antwortet(ezb_antwort(KURSTAFEL), ezb_antwort(KURSTAFEL | {"2025-06-11": {"USD": "1.56"}}))
    rufe_ab(client)
    assert umgerechnet(client, papier) == [
        ("2025-06-11", "100", "150", "USD", "1.5", "2025-06-10", True)
    ]
    stelle_tag(monkeypatch, date(2025, 6, 12))
    assert rufe_ab(client, "oeffnen")["papiere"][0]["stand"] == "neu"
    assert umgerechnet(client, papier) == [
        ("2025-06-11", "104", "162.24", "USD", "1.56", "2025-06-11", False)
    ]


def test_neue_umrechnung_am_selben_tag_ohne_neuen_kurs(
    client: TestClient, server: Server, ezb: Server
) -> None:
    """Der Referenzkurs erscheint am Nachmittag; der Kurs der Quelle bleibt vorläufig."""
    papier = mit_dollar(client)
    server.antwortet(zeilen(("2025-06-11", 150)), zeilen(("2025-06-11", 150)))
    ezb.antwortet(ezb_antwort(KURSTAFEL), ezb_antwort(KURSTAFEL | {"2025-06-11": {"USD": "1.60"}}))
    rufe_ab(client)
    assert rufe_ab(client)["neue_kurse"] == 1
    assert umgerechnet(client, papier) == [
        ("2025-06-11", "93.75", "150", "USD", "1.6", "2025-06-11", False)
    ]
    [kurs] = client.get(f"{P}/wertpapiere/{papier}/kurse").json()
    assert kurs["vorlaeufig"] is True


def test_pence_werden_durch_hundert_geteilt(
    client: TestClient, server: Server, ezb: Server
) -> None:
    papier = mit_dollar(client, "GBX")
    server.antwortet(zeilen(("2025-06-06", 850)))
    ezb.antwortet(ezb_antwort(KURSTAFEL))
    rufe_ab(client)
    assert umgerechnet(client, papier) == [
        ("2025-06-06", "10", "850", "GBX", "0.85", "2025-06-06", False)
    ]


def test_waehrung_ohne_referenzkurs(client: TestClient, server: Server, ezb: Server) -> None:
    """Der Test nennt die Währung beim Namen, der Abruf auch; geschätzt wird nichts."""
    papier = mit_dollar(client, "TWD")
    server.antwortet(als_json([TREFFER | {"Currency": "TWD"}]), zeilen(("2025-06-06", 850)))
    ezb.antwortet(ezb_antwort(KURSTAFEL))
    antwort = client.post(f"{K}/test", json={"wertpapier_id": papier, "kennung": KENNUNG})
    assert antwort.status_code == 200, antwort.text
    meldung = antwort.json()["ohne_wechselkurs"]
    assert "keinen Referenzkurs für Neuer Taiwan-Dollar (TWD)" in meldung
    server.antwortet(zeilen(("2025-06-06", 850)))
    [ergebnis] = rufe_ab(client)["papiere"]
    assert ergebnis["stand"] == "ohne_wechselkurs"
    assert "Neuer Taiwan-Dollar (TWD)" in ergebnis["meldung"]
    assert kurse(client, papier) == []
    assert len(ezb.anfragen) == 1


@pytest.mark.parametrize(
    "stoerung",
    [
        als_json({}, 503),
        Antwort([], 302, {"Location": "http://ezb.test/anders.xml"}),
        Antwort(["<html>Wartung</html>"], 200, {"Content-Type": "text/html"}),
        ezb_antwort({"2099-01-01": {"USD": "1.0"}}),
    ],
    ids=["gestoert", "weiterleitung", "kaputt", "zukunft"],
)
def test_ezb_nicht_erreichbar_und_spaeter_nachgeholt(
    client: TestClient,
    server: Server,
    ezb: Server,
    monkeypatch: pytest.MonkeyPatch,
    stoerung: Antwort,
) -> None:
    """Der letzte Euro-Kurs bleibt; für das Nachholen wird die Quelle nicht noch einmal gefragt."""
    stelle_tag(monkeypatch, SAMSTAG)  # da gibt es keinen neuen Kurs zu fragen
    papier = mit_dollar(client)
    setze_kurs(client, papier, "2025-06-02", "90")
    server.antwortet(zeilen(("2025-06-12", 100), ("2025-06-13", 105)))
    ezb.antwortet(stoerung)
    ergebnis = rufe_ab(client)
    assert (ergebnis["neue_kurse"], ergebnis["meldung"]) == (0, None)
    assert "nicht abrufbar" in ergebnis["ezb_meldung"]
    assert ergebnis["papiere"][0]["stand"] == "nicht_umgerechnet"
    assert [k[:2] for k in kurse(client, papier)] == [("2025-06-02", "90")]
    letzter = client.get(K).json()["letzter"]
    assert (letzter["offen"], "rechnet der nächste Abruf um" in letzter["meldung"]) == (1, True)

    ezb.antwortet(ezb_antwort(KURSTAFEL | BIS_FREITAG))
    ergebnis = rufe_ab(client)
    assert (ergebnis["neue_kurse"], ergebnis["ezb_meldung"]) == (2, None)
    assert [k[:2] for k in kurse(client, papier)] == [
        ("2025-06-13", "70"),
        ("2025-06-12", "80"),
        ("2025-06-02", "90"),
    ]
    assert (len(server.anfragen), len(ezb.anfragen)) == (1, 2)
    assert client.get(K).json()["letzter"]["meldung"] is None


def test_quelle_gestoert_haelt_das_umrechnen_nicht_auf(
    client: TestClient, server: Server, ezb: Server, monkeypatch: pytest.MonkeyPatch
) -> None:
    papier = mit_dollar(client)
    server.antwortet(zeilen(("2025-06-10", 105)), als_json({}, 500))
    ezb.antwortet(als_json({}, 503), ezb_antwort(KURSTAFEL))
    rufe_ab(client)
    stelle_tag(monkeypatch, date(2025, 6, 13))
    ergebnis = rufe_ab(client)
    assert (ergebnis["neue_kurse"], ergebnis["papiere"][0]["stand"]) == (1, "offen")
    assert kurse(client, papier)[0][:2] == ("2025-06-10", "70")


def test_von_selbst_hoechstens_einmal_am_tag_fuer_alle(
    umgebung: Umgebung, server: Server, ezb: Server, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Zwei Personen öffnen das Depot am selben Tag; die EZB sieht eine Anfrage."""
    stelle_tag(monkeypatch, SAMSTAG)
    client = umgebung.client
    zu_dritt(umgebung)
    ezb.antwortet(als_json({}, 503))
    for name, passwort in ((ANMELDENAME, PASSWORT), ("jonas", PASSWOERTER["jonas"])):
        als(client, name)
        papier = mit_bestand(client)
        schalte_ein(client, passwort=passwort)
        stimme_zu(client)
        assert ordne_zu(client, papier, waehrung="USD").status_code == 200
        server.antwortet(zeilen(("2025-06-13", 105)))
        assert rufe_ab(client, "oeffnen")["papiere"][0]["stand"] == "nicht_umgerechnet"
    assert len(ezb.anfragen) == 1
    # Der Knopf darf noch einmal; danach haben beide die Wechselkurse.
    ezb.antwortet(ezb_antwort(KURSTAFEL | BIS_FREITAG))
    assert rufe_ab(client)["neue_kurse"] == 1
    als(client, ANMELDENAME)
    assert rufe_ab(client)["neue_kurse"] == 1
    assert (len(server.anfragen), len(ezb.anfragen)) == (2, 2)


def test_zustimmung_und_offene_kurse_je_person(
    umgebung: Umgebung, server: Server, ezb: Server
) -> None:
    """Jonas’ Zustimmung gilt nicht für Erika, und seine offenen Kurse rechnet nur er um."""
    client = umgebung.client
    zu_dritt(umgebung)
    als(client, "jonas")
    papier = mit_bestand(client)
    schalte_ein(client, passwort=PASSWOERTER["jonas"])
    stimme_zu(client)
    assert ordne_zu(client, papier, waehrung="USD").status_code == 200
    server.antwortet(zeilen(("2025-06-10", 105)))
    ezb.antwortet(als_json({}, 503))
    rufe_ab(client)
    als(client, ANMELDENAME)
    eigenes = mit_bestand(client)
    assert schalte_ein(client).json()["ezb_zugestimmt"] is False
    assert ordne_zu(client, eigenes, waehrung="USD").status_code == 409
    rufe_ab(client)
    assert len(ezb.anfragen) == 1
    als(client, "jonas")
    assert kurse(client, papier) == []


# --- Währung, Vorrang, Sprung, Teilung ----------------------------------------------------------


def test_quelle_nennt_ploetzlich_eine_andere_waehrung(
    client: TestClient, server: Server, ezb: Server
) -> None:
    """Nur dieses Papier hält an; nach neuem Test und neuer Zuordnung geht es weiter."""
    papier = mit_bestand(client)
    mit_eigener(client, server)
    stimme_zu(client)
    antwort = {"waehrung": "USD", "kurse": [{"tag": "2025-06-10", "schluss": "105"}]}
    server.antwortet(als_json(antwort))
    [ergebnis] = rufe_ab(client)["papiere"]
    assert ergebnis["stand"] == "fehler"
    assert "Kurse in US-Dollar (USD), erwartet ist Euro (EUR)" in ergebnis["meldung"]
    assert (kurse(client, papier), ezb.anfragen) == ([], [])

    server.antwortet(als_json(antwort), als_json(antwort))
    ezb.antwortet(ezb_antwort(KURSTAFEL))
    probe = client.post(f"{K}/test", json={"wertpapier_id": papier}).json()
    assert (probe["waehrung"], probe["kurs"]) == ("USD", "70")
    # Die Adresse kommt ohne Kennung aus; gespeichert wird dann nur die Währung.
    assert ordne_zu(client, papier, None, waehrung="USD").status_code == 200
    assert rufe_ab(client)["neue_kurse"] == 1
    assert kurse(client, papier)[0][:2] == ("2025-06-10", "70")


def test_nur_die_waehrung_als_erste_zuordnung(
    client: TestClient, server: Server, ezb: Server
) -> None:
    """Eine Adresse, die mit der ISIN auskommt und weder Name noch Börsenplatz nennt."""
    papier = mit_bestand(client)
    mit_eigener(client, server)
    stimme_zu(client)
    antwort = ordne_zu(client, papier, None, waehrung="USD", name=None, boersenplatz=None)
    assert antwort.status_code == 200, antwort.text
    kurs = {"waehrung": "USD", "kurse": [{"tag": "2025-06-10", "schluss": "105"}]}
    server.antwortet(als_json(kurs))
    ezb.antwortet(ezb_antwort(KURSTAFEL))
    assert rufe_ab(client)["neue_kurse"] == 1
    assert kurse(client, papier)[0][:2] == ("2025-06-10", "70")


def test_geloeschte_zuordnung_verwirft_offene_kurse(
    client: TestClient, server: Server, ezb: Server, umgebung: Umgebung
) -> None:
    papier = mit_dollar(client)
    server.antwortet(zeilen(("2025-06-10", 105)))
    ezb.antwortet(als_json({}, 503))
    rufe_ab(client)

    def offen() -> object:
        with umgebung.fabrik() as session:
            return session.scalar(text("SELECT count(*) FROM kurs_offen"))

    assert ordne_zu(client, papier, waehrung="USD").status_code == 200
    assert offen() == 1  # nichts geändert
    assert client.delete(f"{K}/kennungen/{papier}").status_code == 204
    assert offen() == 0


def test_kurs_von_hand_am_selben_tag(client: TestClient, server: Server, ezb: Server) -> None:
    """Der Kurs von Hand gilt; daneben steht der umgerechnete mit seiner Herkunft."""
    papier = mit_dollar(client)
    setze_kurs(client, papier, "2025-06-06", "81")
    setze_kurs(client, papier, "2025-06-10", "70")
    server.antwortet(zeilen(("2025-06-06", 100), ("2025-06-10", 105)))
    ezb.antwortet(ezb_antwort(KURSTAFEL))
    rufe_ab(client)
    assert [k[:4] for k in kurse(client, papier)] == [
        ("2025-06-10", "70", "hand", None),
        ("2025-06-06", "81", "hand", "80"),
    ]
    assert [len(k) for k in umgerechnet(client, papier)] == [2, 7]


def test_sprung_in_der_waehrung_der_quelle(client: TestClient, server: Server, ezb: Server) -> None:
    """Nur der Wechselkurs springt: kein Hinweis. Springt der Kurs der Quelle, gibt es einen, auch
    wenn der Wechselkurs das ausgleicht."""
    papier = mit_dollar(client)
    tafel: Tage = {
        "2025-06-05": {"USD": "1.00"},
        "2025-06-06": {"USD": "2.00"},
        "2025-06-10": {"USD": "4.00"},
    }
    server.antwortet(zeilen(("2025-06-05", 100), ("2025-06-06", 100), ("2025-06-10", 200)))
    ezb.antwortet(ezb_antwort(KURSTAFEL | tafel))
    rufe_ab(client)
    assert [(k[1], k[4]) for k in kurse(client, papier)] == [
        ("50", True),
        ("50", False),
        ("100", False),
    ]


def test_teilung_in_fremder_waehrung(client: TestClient, server: Server, ezb: Server) -> None:
    papier = mit_dollar(client)
    server.antwortet(zeilen(("2025-06-06", 100), ("2025-06-10", 50)))
    ezb.antwortet(ezb_antwort(KURSTAFEL))
    rufe_ab(client)
    assert [k[4] for k in kurse(client, papier)] == [True, False]
    [depot] = client.get(f"{P}/depots").json()
    angelegt(sende(client, depot["id"], "teilung", papier, tag="2025-06-09", neu="2", alt="1"))
    assert [k[4] for k in kurse(client, papier)] == [False, False]


# --- Ältere Kurse -------------------------------------------------------------------------------


def test_aeltere_kurse_nachladen_mit_der_ganzen_datei(
    client: TestClient, server: Server, ezb: Server, umgebung: Umgebung
) -> None:
    """Reichen 90 Tage nicht, kommt die ganze Datei; gespeichert werden nur die Jahre ab Bedarf."""
    papier = mit_dollar(client)
    server.antwortet(zeilen(("2025-06-10", 105)), zeilen(("2025-02-03", 60), ("2025-02-04", 120)))
    alt: Tage = {"2024-12-31": {"USD": "9"}, "2025-02-03": {"USD": "1.2"}}
    ezb.antwortet(ezb_antwort(KURSTAFEL), ezb_antwort(alt | KURSTAFEL))
    rufe_ab(client)
    assert rufe_ab(client, "nachladen")["neue_kurse"] == 2
    assert ezb_pfade(ezb) == ["/eurofxref-hist-90d.xml", "/eurofxref-hist.xml"]
    assert umgerechnet(client, papier)[1] == (
        "2025-02-04",
        "100",
        "120",
        "USD",
        "1.2",
        "2025-02-03",
        False,
    )
    with umgebung.fabrik() as session:
        assert session.scalar(text("SELECT min(tag)::text FROM wechselkurs")) == "2025-02-03"
        stand = session.execute(text("SELECT von::text, bis::text FROM wechselkurs_stand")).one()
    assert tuple(stand) == ("2025-01-01", "2025-06-10")
    # Alles ist da: Noch einmal nachladen fragt niemanden.
    rufe_ab(client, "nachladen")
    assert (len(server.anfragen), len(ezb.anfragen)) == (2, 2)
