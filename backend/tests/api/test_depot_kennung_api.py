# SPDX-License-Identifier: AGPL-3.0-or-later
"""Kurse beim Ändern der Kennung entfernen, über die Schnittstelle (Fachkonzept Kap. 5.7; E-81).

Anbieter und EZB sind nachgestellte Server auf diesem Rechner; kein Test ruft echte auf. Alle
Wertpapiere, Kennungen, Kurse und Wechselkurse sind erfunden.
"""

import uuid
from collections.abc import Iterator
from datetime import date, timedelta
from decimal import Decimal
from pathlib import Path
from typing import Any, cast

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from hypothesis import HealthCheck, given, settings
from hypothesis import strategies as st
from sqlalchemy import Engine, text

from app.kern.sicherheit import person
from app.kern.wechselkurse import ezb as kern_ezb
from app.module.depot.bestand import AbgerufenerKurs
from app.module.depot.depots import speichere_abgerufene
from app.module.depot.kursabruf import eodhd, lauf
from tests.anmeldung import ANMELDENAME, richte_ein
from tests.api.test_depot_api import P, lies, setze_kurs
from tests.api.test_depot_kursabruf_api import (
    HEUTE,
    KENNUNG,
    K,
    eingerichtet,
    kurse,
    mit_bestand,
    mit_eigener,
    ordne_zu,
    pfad,
    rufe_ab,
    schalte_ein,
    stelle_tag,
    zeilen,
)
from tests.api.test_depot_waehrung_api import KURSTAFEL, mit_dollar, stimme_zu
from tests.api.test_konten_api import offene_umgebung
from tests.api.test_schluesselwechsel_api import PASSWOERTER, Umgebung, als, benutzer_id, zu_dritt
from tests.kern.sprachmodell.anbieter import Server, als_json, ausgang, nachgestellter_anbieter
from tests.kern.wechselkurse.ezb import antwort as ezb_antwort

ANDERE = "ANDERS.YY"
NICHTS = {"kurse": 0, "von": None, "bis": None}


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


def _ordne(client: TestClient, papier: str, kennung: str | None = ANDERE, **angaben: Any) -> Any:
    antwort = ordne_zu(client, papier, kennung, **angaben)
    assert antwort.status_code == 200, antwort.text
    return antwort.json()


def _antwort(entfernen: bool, kurse: int) -> dict[str, Any]:
    return {"abgerufene": {"entfernen": entfernen, "kurse": kurse}}


def _gefragt(kurse: int, von: str, bis: str) -> dict[str, Any]:
    return {"gespeichert": False, "abgerufen": {"kurse": kurse, "von": von, "bis": bis}}


GESPEICHERT = {"gespeichert": True, "abgerufen": None}


def _abgerufene(client: TestClient, papier: str) -> Any:
    antwort = client.get(f"{P}/wertpapiere/{papier}/abgerufene-kurse")
    assert antwort.status_code == 200, antwort.text
    return antwort.json()


def _entferne(client: TestClient, papier: str, kurse: int) -> Any:
    adresse = f"{P}/wertpapiere/{papier}/abgerufene-kurse/entfernen"
    antwort = client.post(adresse, json={"kurse": kurse})
    assert antwort.status_code == 200, antwort.text
    return antwort.json()


def _kennung(client: TestClient) -> tuple[str | None, str | None]:
    [papier] = client.get(K).json()["papiere"]
    return papier["kennung"], papier["waehrung"]


def _mit_kursen(client: TestClient, server: Server) -> str:
    """Drei abgerufene Kurse, einer davon neben einem von Hand, und einer nur von Hand."""
    papier = eingerichtet(client)
    server.antwortet(zeilen(("2025-06-06", 10), ("2025-06-09", 11), ("2025-06-10", 12)))
    assert rufe_ab(client)["neue_kurse"] == 3
    setze_kurs(client, papier, "2025-06-09", "10.50")
    setze_kurs(client, papier, "2025-06-05", "10")
    return papier


VON_HAND = [
    ("2025-06-09", "10.5", "hand", None, False),
    ("2025-06-05", "10", "hand", None, False),
]


# --- Zuordnung ändern ---------------------------------------------------------------------------


def test_andere_kennung_fragt_und_entfernt(client: TestClient, server: Server) -> None:
    papier = _mit_kursen(client, server)
    depot = client.get(f"{P}/depots").json()[0]["id"]
    vorher, vorgaenge = kurse(client, papier), lies(client, depot)["vorgaenge"]

    # Ohne Antwort ist nichts gespeichert; wer abbricht, schickt keine.
    assert _ordne(client, papier) == _gefragt(3, "2025-06-06", "2025-06-10")
    assert _kennung(client) == (KENNUNG, "EUR")
    assert kurse(client, papier) == vorher

    assert _ordne(client, papier, **_antwort(True, 3)) == GESPEICHERT
    assert _kennung(client) == (ANDERE, "EUR")
    assert kurse(client, papier) == VON_HAND
    assert _abgerufene(client, papier) == NICHTS
    assert lies(client, depot)["vorgaenge"] == vorgaenge


def test_andere_kennung_und_kurse_behalten(client: TestClient, server: Server) -> None:
    papier = _mit_kursen(client, server)
    vorher = kurse(client, papier)
    assert _ordne(client, papier, **_antwort(False, 3)) == GESPEICHERT
    assert _kennung(client) == (ANDERE, "EUR")
    assert kurse(client, papier) == vorher


def test_dieselbe_kennung_fragt_nicht(client: TestClient, server: Server) -> None:
    papier = _mit_kursen(client, server)
    vorher = kurse(client, papier)
    assert _ordne(client, papier, KENNUNG, name="Anderer Name") == GESPEICHERT
    assert kurse(client, papier) == vorher


def test_ohne_abgerufene_kurse_keine_frage(client: TestClient, server: Server) -> None:
    papier = eingerichtet(client)
    setze_kurs(client, papier, "2025-06-05", "10")
    assert _ordne(client, papier) == GESPEICHERT
    assert server.anfragen == []


def test_nur_andere_waehrung_fragt_auch(client: TestClient, server: Server) -> None:
    papier = _mit_kursen(client, server)
    stimme_zu(client)
    assert _ordne(client, papier, KENNUNG, waehrung="USD")["gespeichert"] is False
    assert _kennung(client) == (KENNUNG, "EUR")
    assert _ordne(client, papier, KENNUNG, waehrung="USD", **_antwort(True, 3)) == GESPEICHERT
    assert _kennung(client) == (KENNUNG, "USD")
    assert kurse(client, papier) == VON_HAND


def test_wechsel_der_quelle_fragt_auch(client: TestClient, server: Server) -> None:
    """Auch bei gleicher Kennung: Bei der neuen Quelle kann sie etwas anderes heißen."""
    papier = _mit_kursen(client, server)
    mit_eigener(client, server, "/{kennung}")
    assert _kennung(client) == (None, None)
    assert _ordne(client, papier, KENNUNG) == _gefragt(3, "2025-06-06", "2025-06-10")
    assert _kennung(client) == (None, None)
    assert _ordne(client, papier, KENNUNG, **_antwort(True, 3)) == GESPEICHERT
    assert _kennung(client) == (KENNUNG, "EUR")
    assert kurse(client, papier) == VON_HAND


def test_nach_geloeschter_zuordnung_fragt_das_programm(client: TestClient, server: Server) -> None:
    papier = _mit_kursen(client, server)
    assert client.delete(f"{K}/kennungen/{papier}").status_code == 204
    assert _ordne(client, papier)["gespeichert"] is False
    assert _kennung(client) == (None, None)


@pytest.mark.parametrize("entfernen", [True, False])
def test_andere_zahl_als_in_der_frage(client: TestClient, server: Server, entfernen: bool) -> None:
    """Zwischen Frage und Antwort kam ein Kurs dazu: Das Programm fragt neu."""
    papier = _mit_kursen(client, server)
    vorher = kurse(client, papier)
    antwort = _ordne(client, papier, **_antwort(entfernen, 2))
    assert antwort == _gefragt(3, "2025-06-06", "2025-06-10")
    assert (_kennung(client), kurse(client, papier)) == ((KENNUNG, "EUR"), vorher)
    # Eine Antwort ohne Zahl gibt es nicht.
    ohne = ordne_zu(client, papier, ANDERE, abgerufene={"entfernen": entfernen})
    assert ohne.status_code == 422


def test_nach_dem_entfernen_wie_beim_ersten_mal(client: TestClient, server: Server) -> None:
    """Abruf und Nachladen holen auch die Tage, an denen vorher falsche Kurse standen."""
    papier = eingerichtet(client)
    server.antwortet(zeilen(("2025-06-10", 900)), zeilen(("2025-02-03", 910), ("2025-06-09", 920)))
    rufe_ab(client)
    rufe_ab(client, "nachladen")
    erste = pfad(server, 0)[1]
    assert _ordne(client, papier, **_antwort(True, 3)) == GESPEICHERT

    server.antwortet(zeilen(("2025-06-10", 10)), zeilen(("2025-02-03", 9), ("2025-06-09", 9.5)))
    assert rufe_ab(client)["neue_kurse"] == 1
    adresse, parameter = pfad(server)
    assert adresse.endswith(ANDERE)
    assert (parameter["from"], parameter["to"]) == (erste["from"], erste["to"])
    assert rufe_ab(client, "nachladen")["neue_kurse"] == 2
    assert [k[:2] for k in kurse(client, papier)] == [
        ("2025-06-10", "10"),
        ("2025-06-09", "9.5"),
        ("2025-02-03", "9"),
    ]


# --- Fremde Währung -----------------------------------------------------------------------------


def _offene(umgebung: Umgebung) -> object:
    with umgebung.fabrik() as session:
        return session.scalar(text("SELECT count(*) FROM kurs_offen"))


def test_noch_nicht_umgerechnete_zaehlen_mit(
    client: TestClient, server: Server, ezb: Server, umgebung: Umgebung
) -> None:
    papier = mit_dollar(client)
    server.antwortet(zeilen(("2025-06-06", 100), ("2025-06-10", 105)))
    ezb.antwortet(als_json({}, 503))
    rufe_ab(client)
    assert (kurse(client, papier), _offene(umgebung)) == ([], 2)
    assert _abgerufene(client, papier) == {"kurse": 2, "von": "2025-06-06", "bis": "2025-06-10"}
    assert _ordne(client, papier) == _gefragt(2, "2025-06-06", "2025-06-10")
    assert _offene(umgebung) == 2
    assert _ordne(client, papier, **_antwort(True, 2)) == GESPEICHERT
    assert _offene(umgebung) == 0


def test_behaltene_rechnet_der_naechste_abruf_um(
    client: TestClient, server: Server, ezb: Server, umgebung: Umgebung
) -> None:
    """Auch wenn die neue Kennung Kurse in Euro liefert."""
    papier = mit_dollar(client)
    server.antwortet(zeilen(("2025-06-10", 105)))
    ezb.antwortet(als_json({}, 503))
    rufe_ab(client)
    assert _ordne(client, papier, **_antwort(False, 1)) == GESPEICHERT
    assert (_kennung(client), _offene(umgebung)) == ((ANDERE, "EUR"), 1)
    ezb.antwortet(ezb_antwort(KURSTAFEL))
    server.antwortet(zeilen(("2025-06-11", 71)))
    rufe_ab(client)
    assert _offene(umgebung) == 0
    assert [k[:2] for k in kurse(client, papier)] == [("2025-06-11", "71"), ("2025-06-10", "70")]


# --- Während eines Abrufs -----------------------------------------------------------------------


def _im_anderen_fenster(umgebung: Umgebung, befehl: str, **werte: object) -> None:
    """Was ein zweites Fenster speichert, während der Abruf auf eine Antwort wartet."""
    with umgebung.fabrik() as session:
        session.execute(text(befehl), werte)
        session.commit()


def test_antwort_zur_alten_zuordnung_wird_verworfen(
    client: TestClient, server: Server, umgebung: Umgebung, monkeypatch: pytest.MonkeyPatch
) -> None:
    papier = eingerichtet(client)
    pruefe = lauf.pruefe_kurse

    def dazwischen(*args: Any, **angaben: Any) -> lauf.Geprueft:
        _im_anderen_fenster(umgebung, "UPDATE kurs_kennung SET waehrung = 'GBP'")
        return pruefe(*args, **angaben)

    monkeypatch.setattr(lauf, "pruefe_kurse", dazwischen)
    server.antwortet(zeilen(("2025-06-10", 900)))
    assert rufe_ab(client)["neue_kurse"] == 0
    assert kurse(client, papier) == []


def test_umrechnung_bringt_entfernte_kurse_nicht_zurueck(
    client: TestClient,
    server: Server,
    ezb: Server,
    umgebung: Umgebung,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    papier = mit_dollar(client)
    rechne = lauf.rechne_um

    def dazwischen(*args: Any) -> Any:
        _im_anderen_fenster(umgebung, "DELETE FROM kurs_offen WHERE tag = '2025-06-10'")
        return rechne(*args)

    monkeypatch.setattr(lauf, "rechne_um", dazwischen)
    server.antwortet(zeilen(("2025-06-06", 100), ("2025-06-10", 105)))
    ezb.antwortet(ezb_antwort(KURSTAFEL))
    assert rufe_ab(client)["neue_kurse"] == 1
    assert [k[:2] for k in kurse(client, papier)] == [("2025-06-06", "80")]


# --- Unter „Alle Kurse“ -------------------------------------------------------------------------


def test_abgerufene_kurse_entfernen(client: TestClient, server: Server) -> None:
    """Auch für Kurse, die nach einer früheren Änderung stehen geblieben sind."""
    papier = _mit_kursen(client, server)
    stand = {"kurse": 3, "von": "2025-06-06", "bis": "2025-06-10"}
    assert _abgerufene(client, papier) == stand
    vorher = kurse(client, papier)
    assert _entferne(client, papier, 2) == {"entfernt": False, "abgerufen": stand}
    assert kurse(client, papier) == vorher
    assert _entferne(client, papier, 3) == {"entfernt": True, "abgerufen": NICHTS}
    assert kurse(client, papier) == VON_HAND
    assert _abgerufene(client, papier) == NICHTS
    # Die Kennung bleibt; der Abruf beginnt wie beim ersten Mal.
    assert _kennung(client) == (KENNUNG, "EUR")
    server.antwortet(zeilen(("2025-06-06", 10), ("2025-06-10", 12)))
    assert rufe_ab(client)["neue_kurse"] == 2


def test_ohne_abgerufene_kurse_nichts_zu_entfernen(client: TestClient, server: Server) -> None:
    papier = eingerichtet(client)
    setze_kurs(client, papier, "2025-06-05", "10")
    assert _abgerufene(client, papier) == NICHTS
    assert _entferne(client, papier, 0) == {"entfernt": True, "abgerufen": NICHTS}
    assert len(kurse(client, papier)) == 1


# --- Property-Test ------------------------------------------------------------------------------

TAGE = st.integers(0, 40).map(lambda n: date(2025, 4, 1) + timedelta(days=n))
KURSE = st.dictionaries(TAGE, st.decimals("0.01", "999", places=2), max_size=8)


@pytest.fixture
def mit_kauf(client: TestClient, server: Server) -> TestClient:
    eingerichtet(client)
    return client


@settings(
    max_examples=15, deadline=None, suppress_health_check=[HealthCheck.function_scoped_fixture]
)
@given(von_hand=KURSE, alte=KURSE, abgerufene=KURSE, beim_zuordnen=st.booleans())
def test_entfernen_aendert_nur_abgerufenes(
    mit_kauf: TestClient,
    umgebung: Umgebung,
    von_hand: dict[date, Decimal],
    alte: dict[date, Decimal],
    abgerufene: dict[date, Decimal],
    beim_zuordnen: bool,
) -> None:
    """Weder Vorgang, Bestand und Einstand noch ein Kurs, der nicht abgerufen wurde."""
    client = mit_kauf
    [papier] = [p["id"] for p in client.get(f"{P}/wertpapiere").json()]
    [depot] = [d["id"] for d in client.get(f"{P}/depots").json()]
    _im_anderen_fenster(umgebung, "DELETE FROM kurs")
    assert _ordne(client, papier, KENNUNG) == GESPEICHERT
    for tag, kurs in {**alte, **von_hand}.items():
        setze_kurs(client, papier, tag.isoformat(), str(kurs))
    # Ohne Herkunft: aus der Zeit vor dem Kursabruf.
    ohne = [tag for tag in alte if tag not in von_hand]
    _im_anderen_fenster(
        umgebung, "UPDATE kurs SET herkunft = NULL WHERE tag = ANY(:ohne)", ohne=ohne
    )
    geblieben = kurse(client, papier)
    with umgebung.fabrik() as session:
        speichere_abgerufene(
            session,
            person=person(session, uuid.UUID(benutzer_id(client, ANMELDENAME))),
            wertpapier_id=uuid.UUID(papier),
            kurse={tag: AbgerufenerKurs(kurs) for tag, kurs in abgerufene.items()},
        )
        session.commit()

    def bestand() -> tuple[Any, ...]:
        gelesen = lies(client, depot)
        [position] = gelesen["positionen"]
        felder = ("stueck", "stueck_ohne_einstand", "einstand", "posten")
        return gelesen["vorgaenge"], [position[f] for f in felder]

    vorher = bestand()
    anzahl = len(abgerufene)
    if beim_zuordnen:
        assert _ordne(client, papier, **_antwort(True, anzahl)) == GESPEICHERT
    else:
        assert _entferne(client, papier, anzahl)["entfernt"] is True
    assert bestand() == vorher
    assert kurse(client, papier) == geblieben


# --- Zwei Personen ------------------------------------------------------------------------------


def test_zweite_person_sieht_und_aendert_nichts(umgebung: Umgebung, server: Server) -> None:
    client = umgebung.client
    zu_dritt(umgebung)
    als(client, "jonas")
    fremdes = mit_bestand(client)
    assert schalte_ein(client, passwort=PASSWOERTER["jonas"]).status_code == 200
    assert _ordne(client, fremdes, KENNUNG) == GESPEICHERT
    server.antwortet(zeilen(("2025-06-10", 12)))
    rufe_ab(client)

    als(client, ANMELDENAME)
    assert schalte_ein(client).status_code == 200
    adresse = f"{P}/wertpapiere/{fremdes}/abgerufene-kurse"
    assert client.get(adresse).status_code == 404
    assert client.post(f"{adresse}/entfernen", json={"kurse": 1}).status_code == 404
    antwort = ordne_zu(client, fremdes, ANDERE, **_antwort(True, 1))
    assert (antwort.status_code, "2025" in antwort.text) == (404, False)

    als(client, "jonas")
    assert _abgerufene(client, fremdes)["kurse"] == 1
    assert _kennung(client) == (KENNUNG, "EUR")
