# SPDX-License-Identifier: AGPL-3.0-or-later
"""Depots über die Schnittstelle (Fachkonzept Kap. 4.2, 4.3, 4.5, 5.7, 8, 11.1; E-71, E-72).

Alle Namen, Wertpapiere und Beträge sind erfunden; das Länderkürzel ZZ ist nicht vergeben.
"""

import base64
import contextlib
import logging
import time
from collections.abc import Iterator, Mapping
from datetime import timedelta
from decimal import Decimal
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import Engine, func, select, text

from app.kern.audit import AuditEintrag
from app.kern.ledger import Buchung
from app.kern.zeit import heute, monate_spaeter
from app.module.depot.angaben import EingabeUngueltigError, gepruefte_isin
from app.module.depot.db import DepotVorgang, DepotZeile, WertpapierZeile
from tests.anmeldung import ANMELDENAME, richte_ein
from tests.api.test_konten_api import (
    K,
    haushaltssalden,
    konto,
    neuer_umsatz,
    neues_konto,
    offene_umgebung,
    umsaetze,
)
from tests.api.test_rechte_api import GAST, als, zu_zweit
from tests.api.test_schluesselwechsel_api import Umgebung, entferne, zu_dritt
from tests.exceldatei import Roh, Zelle, tabelle

P = "/api/depot"
WELT = "ZZ00TESTWLT0"
AKTIE = "ZZ00TESTAKT8"


@pytest.fixture
def umgebung(app_engine: Engine, tmp_path: Path) -> Iterator[Umgebung]:
    with offene_umgebung(app_engine, tmp_path) as offen:
        yield offen


@pytest.fixture
def client(umgebung: Umgebung) -> TestClient:
    richte_ein(umgebung.client)
    return umgebung.client


def angelegt(antwort: Any) -> str:
    assert antwort.status_code == 201, antwort.text
    return antwort.json()["id"]


def neues_depot(client: TestClient, name: str = "Altersvorsorge") -> str:
    return angelegt(client.post(f"{P}/depots", json={"name": name, "bank": "Musterbank"}))


def neues_papier(client: TestClient, isin: str = WELT, name: str = "Welt-Fonds", art: str = "etf"):
    return angelegt(client.post(f"{P}/wertpapiere", json={"isin": isin, "name": name, "art": art}))


def sende(client: TestClient, depot_id: str, art: str, papier: str | None, **werte: str) -> Any:
    return client.post(
        f"{P}/depots/{depot_id}/vorgaenge",
        json={"art": art, "tag": "2025-02-03", "wertpapier_id": papier, **werte},
    )


def lies(client: TestClient, depot_id: str, **parameter: str) -> Any:
    antwort = client.get(f"{P}/depots/{depot_id}", params=parameter)
    assert antwort.status_code == 200, antwort.text
    assert antwort.headers["cache-control"] == "no-store"
    return antwort.json()


def setze_kurs(client: TestClient, papier: str, tag: str, kurs: str) -> None:
    antwort = client.post(f"{P}/wertpapiere/{papier}/kurse", json={"tag": tag, "kurs": kurs})
    assert antwort.status_code == 204, antwort.text


# --- Vorgänge, Buchungen, Rechnung ------------------------------------------------------------


def test_kauf_verkauf_und_buchungen(umgebung: Umgebung, client: TestClient) -> None:
    """Kauf 10 zu 100 mit Gebühr 1,50; Verkauf 4 zu 60 mit Gebühr 1 und Steuer 2 (Kap. 4.3)."""
    depot, papier = neues_depot(client), neues_papier(client)
    angelegt(sende(client, depot, "kauf", papier, stueck="10", betrag="100.00", gebuehr="1.50"))
    angelegt(
        sende(
            client,
            depot,
            "verkauf",
            papier,
            tag="2025-03-03",
            stueck="4",
            betrag="60.00",
            gebuehr="1.00",
            steuer="2.00",
        )
    )
    daten = lies(client, depot)
    [position] = daten["positionen"]
    assert (position["stueck"], position["einstand"]) == ("6", "60.90")
    assert (position["kurswert"], position["gewinn"]) == (None, None)
    [abgang] = daten["abgaenge"]
    assert (abgang["erloes"], abgang["einstand"], abgang["gewinn"]) == ("59.00", "40.60", "18.40")
    assert [v["geldfluss"] for v in daten["vorgaenge"]] == ["57.00", "-101.50"]
    assert haushaltssalden(umgebung) == {
        "depot.wertpapiere": Decimal(40),
        "depot.gebuehren": Decimal("2.50"),
        "depot.steuern": Decimal(2),
        "kern.externe_mittel": Decimal("-44.50"),
    }
    assert lies(client, depot, stichtag="2025-02-28")["positionen"][0]["stueck"] == "10"


def test_uebrige_vorgaenge(umgebung: Umgebung, client: TestClient) -> None:
    """Ausbuchung, Teilung und Einbuchung ohne Einstand haben keine Buchung (Kap. 4.3)."""
    depot, papier = neues_depot(client), neues_papier(client)
    angelegt(sende(client, depot, "einbuchung", papier, stueck="2", einstand="50.00"))
    angelegt(sende(client, depot, "einbuchung", papier, stueck="1.5"))
    angelegt(sende(client, depot, "teilung", papier, neu="2", alt="1"))
    angelegt(sende(client, depot, "ausbuchung", papier, stueck="1"))
    angelegt(sende(client, depot, "gebuehr", None, gebuehr="3.00"))
    angelegt(sende(client, depot, "steuer", papier, steuer="-1.25"))
    angelegt(
        sende(client, depot, "ausschuettung", papier, betrag="8.00", steuer="2.00", gebuehr="0.50")
    )
    daten = lies(client, depot)
    [position] = daten["positionen"]
    assert (position["stueck"], position["stueck_ohne_einstand"]) == ("6", "3")
    assert position["einstand"] == "37.50"
    assert daten["ausschuettungen"] == [
        {
            "beginn": "2025-02-01",
            "betrag": "8.00",
            "gebuehr": "0.50",
            "steuer": "2.00",
            "netto": "5.50",
        }
    ]
    [jahr] = daten["ausschuettungen_je_jahr"]
    assert (jahr["beginn"], jahr["netto"]) == ("2025-01-01", "5.50")
    assert haushaltssalden(umgebung) == {
        "depot.wertpapiere": Decimal(50),
        "depot.eroeffnung": Decimal(-50),
        "depot.ausschuettungen": Decimal(-8),
        "depot.gebuehren": Decimal("3.50"),
        "depot.steuern": Decimal("0.75"),
        "kern.externe_mittel": Decimal("3.75"),
    }
    with umgebung.fabrik() as session:
        arten = session.scalars(select(Buchung.art).order_by(Buchung.art)).all()
    assert arten == ["depot.ausschuettung", "depot.einbuchung", "depot.kosten", "depot.kosten"]


def test_nie_mehr_hinaus_als_da_ist(client: TestClient) -> None:
    """Auch ein Storno oder ein nachträglicher Vorgang darf nicht dazu führen (Kap. 5.7 Nr. 6)."""
    depot, papier = neues_depot(client), neues_papier(client)
    kauf = angelegt(sende(client, depot, "kauf", papier, stueck="2", betrag="20.00"))
    verkauf = {"stueck": "2", "betrag": "30.00"}
    zu_frueh = sende(client, depot, "verkauf", papier, tag="2025-02-02", **verkauf)
    assert zu_frueh.status_code == 409
    assert "02.02.2025" in zu_frueh.json()["detail"]
    spaet = angelegt(sende(client, depot, "verkauf", papier, tag="2025-05-01", **verkauf))
    zwischen = sende(client, depot, "ausbuchung", papier, tag="2025-04-01", stueck="1")
    assert zwischen.status_code == 409
    assert client.post(f"{P}/vorgaenge/{kauf}/storno").status_code == 409
    assert client.post(f"{P}/vorgaenge/{spaet}/storno").status_code == 204
    assert client.post(f"{P}/vorgaenge/{kauf}/storno").status_code == 204
    assert client.post(f"{P}/vorgaenge/{kauf}/storno").status_code == 409
    daten = lies(client, depot)
    assert daten["positionen"] == []
    assert [v["storniert"] for v in daten["vorgaenge"]] == [True, True]


def test_korrektur_ist_storno_und_neuer_vorgang(umgebung: Umgebung, client: TestClient) -> None:
    """Bleibt das Geld gleich, bleibt auch die Buchung; sonst wird storniert und neu gebucht."""
    depot, papier = neues_depot(client), neues_papier(client)
    kauf = angelegt(sende(client, depot, "kauf", papier, stueck="2", betrag="20.00"))
    # Der Verkauf am selben Tag bleibt auch nach der Korrektur hinter dem Kauf.
    angelegt(sende(client, depot, "verkauf", papier, stueck="1", betrag="15.00"))

    def korrigiere(vorgang_id: str, **werte: str) -> str:
        antwort = client.put(
            f"{P}/vorgaenge/{vorgang_id}",
            json={"art": "kauf", "tag": "2025-02-03", "wertpapier_id": papier, **werte},
        )
        assert antwort.status_code == 200, antwort.text
        return antwort.json()["id"]

    def buchungen() -> int | None:
        with umgebung.fabrik() as session:
            return session.scalar(select(func.count()).select_from(Buchung))

    assert buchungen() == 2
    zwei = korrigiere(kauf, stueck="4", betrag="20.00", notiz="Stückzahl berichtigt")
    assert buchungen() == 2
    assert lies(client, depot)["positionen"][0]["einstand"] == "15.00"
    drei = korrigiere(zwei, stueck="4", betrag="40.00")
    assert buchungen() == 4
    assert drei not in {kauf, zwei}
    assert haushaltssalden(umgebung)["depot.wertpapiere"] == Decimal(25)
    antwort = client.put(
        f"{P}/vorgaenge/{kauf}", json={"art": "gebuehr", "tag": "2025-02-03", "gebuehr": "1.00"}
    )
    assert antwort.status_code == 409


def test_ungueltige_angaben(client: TestClient) -> None:
    depot, papier = neues_depot(client), neues_papier(client)
    assert sende(client, depot, "kauf", papier, stueck="1").status_code == 422
    assert sende(client, depot, "kauf", depot, stueck="1", betrag="1.00").status_code == 422
    falsch = {"isin": "ZZ00TESTWLT1", "name": "x", "art": "etf"}
    assert client.post(f"{P}/wertpapiere", json=falsch).status_code == 422
    doppelt = {"isin": WELT, "name": "x", "art": "etf"}
    assert client.post(f"{P}/wertpapiere", json=doppelt).status_code == 409


# --- Kurse, Wertpapiere, Depot ----------------------------------------------------------------


def test_kurswert_nennt_den_letzten_kurs(client: TestClient) -> None:
    depot, papier = neues_depot(client), neues_papier(client)
    angelegt(sende(client, depot, "kauf", papier, stueck="10", betrag="100.00"))
    assert client.get(f"{P}/depots").json()[0]["ohne_kurs"] == 1
    setze_kurs(client, papier, "2025-03-01", "11.5")
    setze_kurs(client, papier, "2025-04-01", "12")
    setze_kurs(client, papier, "2025-04-01", "12.345")
    [position] = lies(client, depot)["positionen"]
    assert (position["kurswert"], position["gewinn"]) == ("123.45", "23.45")
    [maerz] = lies(client, depot, stichtag="2025-03-31")["positionen"]
    assert maerz["kurswert"] == "115.00"
    [wertpapier] = client.get(f"{P}/wertpapiere").json()
    assert (wertpapier["kurs"]["tag"], wertpapier["kurs"]["kurs"]) == ("2025-04-01", "12.345")
    kurse = client.get(f"{P}/wertpapiere/{papier}/kurse").json()
    assert [k["tag"] for k in kurse] == ["2025-04-01", "2025-03-01"]
    assert client.delete(f"{P}/kurse/{kurse[0]['id']}").status_code == 204
    [kurz] = client.get(f"{P}/depots").json()
    assert (kurz["kurswert"], kurz["wertpapiere"], kurz["ohne_kurs"]) == ("115.00", 1, 0)


def test_teilung_in_nur_einem_von_zwei_depots(client: TestClient) -> None:
    """Dasselbe Wertpapier, die Teilung nur in einem Depot: Nur dort zählt der alte Kurs nicht."""
    papier = neues_papier(client, AKTIE, "Muster AG", "aktie")
    geteilt, ungeteilt = neues_depot(client, "Geteilt"), neues_depot(client, "Ungeteilt")
    for depot in (geteilt, ungeteilt):
        angelegt(sende(client, depot, "kauf", papier, stueck="7", betrag="900.00"))
    setze_kurs(client, papier, "2025-05-30", "130")
    angelegt(sende(client, geteilt, "teilung", papier, tag="2025-06-02", neu="3", alt="1"))
    [position] = lies(client, geteilt)["positionen"]
    assert (position["stueck"], position["kurswert"], position["gewinn"]) == ("21", None, None)
    assert position["kurs_vor_teilung"] == "2025-06-02"
    [andere] = lies(client, ungeteilt)["positionen"]
    assert (andere["kurswert"], andere["kurs_vor_teilung"]) == ("910.00", None)
    assert {d["name"]: d["ohne_kurs"] for d in client.get(f"{P}/depots").json()} == {
        "Geteilt": 1,
        "Ungeteilt": 0,
    }
    [zeile] = [z for z in client.get("/api/vermoegen").json()["zeilen"] if z["name"] == "Depot"]
    assert (zeile["betrag"], zeile["hinweis"]) == ("910.00", "1 Wertpapier ohne Kurs")
    setze_kurs(client, papier, "2025-06-02", "43.40")
    assert lies(client, geteilt)["positionen"][0]["kurswert"] == "911.40"


def test_wertpapier_aendern_und_loeschen(client: TestClient) -> None:
    depot, papier = neues_depot(client), neues_papier(client)
    neu = {"isin": AKTIE, "name": "Muster AG", "art": "aktie"}
    assert client.put(f"{P}/wertpapiere/{papier}", json=neu).json()["gespeichert"] is True
    assert client.get(f"{P}/wertpapiere").json()[0]["name"] == "Muster AG"
    vorgang = angelegt(sende(client, depot, "kauf", papier, stueck="1", betrag="1.00"))
    assert client.post(f"{P}/vorgaenge/{vorgang}/storno").status_code == 204
    # Ein stornierter Vorgang nennt das Wertpapier weiter.
    assert client.delete(f"{P}/wertpapiere/{papier}").status_code == 409
    frei = neues_papier(client)
    setze_kurs(client, frei, "2025-03-01", "1")
    assert client.delete(f"{P}/wertpapiere/{frei}").status_code == 204


def test_schliessen_erst_ohne_bestand(client: TestClient) -> None:
    depot, papier = neues_depot(client), neues_papier(client)
    angelegt(sende(client, depot, "kauf", papier, stueck="1", betrag="1.00"))
    zu = {"name": "Alt", "geschlossen_am": "2025-06-01"}
    assert client.put(f"{P}/depots/{depot}", json=zu).status_code == 409
    angelegt(sende(client, depot, "ausbuchung", papier, tag="2025-06-02", stueck="1"))
    assert client.put(f"{P}/depots/{depot}", json=zu).status_code == 409
    zu["geschlossen_am"] = "2025-06-02"
    assert client.put(f"{P}/depots/{depot}", json=zu).status_code == 204
    assert sende(client, depot, "gebuehr", None, gebuehr="1.00").status_code == 409
    assert client.put(f"{P}/depots/{depot}", json={"name": "Alt"}).status_code == 204
    assert sende(client, depot, "gebuehr", None, gebuehr="1.00").status_code == 201


# --- CSV --------------------------------------------------------------------------------------

DATEI = f"""Umsätze Depot
Datum;Vorgang;ISIN;Bezeichnung;Anzahl;Kurswert;Entgelt;Steuern
03.03.2025;Verkauf;{WELT};Welt-Fonds;-2,5;300,00;-1,00;-4,00
03.02.2025;Wertpapierkauf;{WELT};Welt-Fonds;10;-1.000,00;-1,50;
02.02.2025;Zinsen;;;;1,00;;
01.02.2025;Wertpapierkauf;{AKTIE};Muster AG;zehn;10,00;;
"""
SPALTEN = {
    "tag": "Datum",
    "isin": "ISIN",
    "art": "Vorgang",
    "arten": {"Wertpapierkauf": "kauf", "Verkauf": "verkauf"},
    "name": "Bezeichnung",
    "stueck": "Anzahl",
    "betrag": "Kurswert",
    "gebuehr": "Entgelt",
    "steuer": "Steuern",
    "art_neuer_wertpapiere": "fonds",
}


def datei(inhalt: str, **format_: object) -> dict[str, object]:
    return {
        "datei": base64.b64encode(inhalt.encode()).decode(),
        "dateiformat": {"kopfzeilen_ueberspringen": 1, **format_},
    }


def test_csv_mit_vorgaengen(client: TestClient) -> None:
    depot = neues_depot(client)
    spalten = client.post(f"{P}/csv/spalten", json=datei(DATEI)).json()
    assert spalten["zeilen"] == 4
    assert [s["name"] for s in spalten["spalten"]][:3] == ["Datum", "Vorgang", "ISIN"]
    assert spalten["spalten"][1]["werte"] == ["Verkauf", "Wertpapierkauf", "Zinsen"]
    eingabe = datei(DATEI) | {"spalten": SPALTEN}
    vorschau = client.post(f"{P}/depots/{depot}/csv/vorschau", json=eingabe).json()
    assert vorschau["uebergangen"] == 1
    assert [(z["nummer"], z["stand"]) for z in vorschau["zeilen"]] == [
        (3, "neu"),
        (4, "neu"),
        (6, "fehler"),
    ]
    assert vorschau["zeilen"][0] | {"fehler": None} == {
        "nummer": 3,
        "stand": "neu",
        "fehler": None,
        "isin": WELT,
        "name": "Welt-Fonds",
        "neues_wertpapier": True,
        "art": "verkauf",
        "tag": "2025-03-03",
        "stueck": "2.5",
        "betrag": "300.00",
        "gebuehr": "1.00",
        "steuer": "4.00",
    }
    assert "zehn" not in vorschau["zeilen"][2]["fehler"]
    assert client.get(f"{P}/wertpapiere").json() == []  # die Vorschau speichert nichts

    def uebernimm(*zeilen: int) -> Any:
        return client.post(f"{P}/depots/{depot}/csv", json=eingabe | {"zeilen": list(zeilen)})

    assert uebernimm(3, 4, 6).status_code == 422
    assert uebernimm(3).status_code == 409  # der Verkauf allein ginge über den Bestand
    antwort = uebernimm(3, 4)
    assert (antwort.status_code, antwort.json()) == (201, {"anzahl": 2})
    daten = lies(client, depot)
    assert daten["positionen"][0]["stueck"] == "7.5"
    assert client.get(f"{P}/wertpapiere").json()[0]["art"] == "fonds"
    nochmal = client.post(f"{P}/depots/{depot}/csv/vorschau", json=eingabe).json()
    assert [z["stand"] for z in nochmal["zeilen"]] == [
        "moegliche_dublette",
        "moegliche_dublette",
        "fehler",
    ]


def test_csv_mit_kursen(client: TestClient) -> None:
    papier = neues_papier(client)
    inhalt = f"x\nISIN;Kurs\n{WELT};12,5\n{AKTIE};3,00\n{WELT};\n"
    eingabe = datei(inhalt) | {
        "spalten": {"isin": "ISIN", "kurs": "Kurs", "tag_fest": "2025-03-01"}
    }
    vorschau = client.post(f"{P}/kurse/csv/vorschau", json=eingabe).json()
    assert vorschau["uebergangen"] == 1
    assert [z["stand"] for z in vorschau["zeilen"]] == ["neu", "fehler"]
    antwort = client.post(f"{P}/kurse/csv", json=eingabe)
    assert (antwort.status_code, antwort.json()) == (201, {"anzahl": 1})
    [kurs] = client.get(f"{P}/wertpapiere/{papier}/kurse").json()
    assert (kurs["tag"], kurs["kurs"]) == ("2025-03-01", "12.5")


@pytest.mark.parametrize(
    ("aenderung", "status"),
    [
        ({"dateiformat": {"dezimaltrennzeichen": "."}}, 422),
        ({"dateiformat": {"kodierung": "ascii"}}, 422),
        ({"spalten": {"isin": "ISIN", "kurs": "Preis", "tag_fest": "2025-03-01"}}, 422),
        ({"spalten": {"isin": "ISIN", "kurs": "Kurs"}}, 422),
        ({"datei": "kein base64!"}, 422),
        ({"datei": ""}, 422),
    ],
)
def test_csv_passt_nicht(client: TestClient, aenderung: dict[str, object], status: int) -> None:
    eingabe = datei("ISIN;Kurs;Größe\nx;1;1\n", kopfzeilen_ueberspringen=0) | {
        "spalten": {"isin": "ISIN", "kurs": "Kurs", "tag_fest": "2025-03-01"}
    }
    assert client.post(f"{P}/kurse/csv/vorschau", json=eingabe).status_code == 200
    antwort = client.post(f"{P}/kurse/csv/vorschau", json=eingabe | aenderung)
    assert antwort.status_code == status


def test_vorgaenge_aus_excel(client: TestClient) -> None:
    """Deutsches Excel hat Tage, Zahlen und eine Art umgewandelt."""
    depot = neues_depot(client)
    kopf = DATEI.splitlines()[1].split(";")
    tag = Roh("45719", "dd/mm/yyyy")
    zeilen: list[list[Zelle]] = [
        ["Umsätze Depot"],
        [*kopf],
        [tag, "Verkauf", WELT, "Fonds", Roh("-2.5"), Roh("300", "#,##0.00"), Roh("-1"), Roh("-4")],
        [
            Roh("45691", "dd/mm/yyyy"),
            "Wertpapierkauf",
            WELT,
            "Welt-Fonds",
            Roh("10"),
            Roh("-1000"),
            Roh("-1.5"),
        ],
        [tag, "Wertpapierkauf", WELT, "Welt-Fonds", Roh("1234", "#,##0"), Roh("10")],
        [tag, Roh("5"), WELT, "Welt-Fonds", Roh("1"), Roh("10")],
        [tag, "Zinsen", None, None, None, Roh("1", formel="A1")],
    ]
    eingabe: dict[str, Any] = {
        "datei": base64.b64encode(tabelle(*zeilen)).decode(),
        "dateiformat": {"kopfzeilen_ueberspringen": 1},
    }
    spalten = client.post(f"{P}/csv/spalten", json=eingabe).json()
    assert ([s["name"] for s in spalten["spalten"]], spalten["zeilen"]) == (kopf, 5)
    assert spalten["spalten"][1]["werte"] == ["Verkauf", "Wertpapierkauf", "Zinsen"]
    eingabe |= {"spalten": SPALTEN}
    vorschau = client.post(f"{P}/depots/{depot}/csv/vorschau", json=eingabe).json()
    assert (vorschau["uebergangen"], [(z["nummer"], z["stand"]) for z in vorschau["zeilen"]]) == (
        1,
        [(3, "neu"), (4, "neu"), (5, "fehler"), (6, "fehler")],
    )
    assert [z["fehler"].split(":")[0] for z in vorschau["zeilen"][2:]] == [
        "Spalte „Anzahl“",
        "Spalte „Vorgang“",
    ]
    antwort = client.post(f"{P}/depots/{depot}/csv", json=eingabe | {"zeilen": [3, 4]})
    assert (antwort.status_code, antwort.json()) == (201, {"anzahl": 2})
    assert lies(client, depot)["positionen"][0]["stueck"] == "7.5"
    # Dieselben Vorgänge als CSV sind mögliche Dubletten.
    nochmal = client.post(
        f"{P}/depots/{depot}/csv/vorschau", json=datei(DATEI) | {"spalten": SPALTEN}
    ).json()
    assert [z["stand"] for z in nochmal["zeilen"]] == [
        "moegliche_dublette",
        "moegliche_dublette",
        "fehler",
    ]


def test_englisches_excel_macht_aus_tausend_kein_eins(client: TestClient) -> None:
    """Aus „1.500“ Stück wird 1,5; „15.000,00“ bleibt Text und verrät es."""
    depot = neues_depot(client)
    zeilen: list[list[Zelle]] = [
        ["Umsätze Depot"],
        [*DATEI.splitlines()[1].split(";")],
        ["03.03.2025", "Wertpapierkauf", WELT, "Fonds", Roh("1.5"), "15.000,00"],
        ["04.03.2025", "Wertpapierkauf", WELT, "Fonds", Roh("2"), "20.000,00"],
        ["05.03.2025", "Wertpapierkauf", WELT, "Fonds", Roh("1500"), "15.000,00"],
        ["06.03.2025", "Wertpapierkauf", WELT, "Fonds", "1,5", "15,00"],
    ]
    eingabe = {
        "datei": base64.b64encode(tabelle(*zeilen)).decode(),
        "dateiformat": {"kopfzeilen_ueberspringen": 1},
        "spalten": SPALTEN,
    }
    vorschau = client.post(f"{P}/depots/{depot}/csv/vorschau", json=eingabe).json()
    assert [z["stand"] for z in vorschau["zeilen"]] == ["fehler", "fehler", "neu", "neu"]
    assert vorschau["zeilen"][0]["fehler"].startswith("Spalte „Anzahl“: ")


def test_kurse_aus_excel(client: TestClient) -> None:
    papier = neues_papier(client)
    zeilen: list[list[Zelle]] = [
        ["ISIN", "Kurs", "Tag"],
        [WELT, Roh("12.123456780000001"), Roh("45717", "yyyy-mm-dd")],
        [WELT, Roh("12.123456789"), Roh("45718", "yyyy-mm-dd")],
        [Roh("7"), Roh("1"), Roh("45718", "yyyy-mm-dd")],
    ]
    eingabe = {
        "datei": base64.b64encode(tabelle(*zeilen)).decode(),
        "spalten": {"isin": "ISIN", "kurs": "Kurs", "tag": "Tag"},
    }
    vorschau = client.post(f"{P}/kurse/csv/vorschau", json=eingabe).json()
    assert [(z["nummer"], z["stand"]) for z in vorschau["zeilen"]] == [
        (2, "neu"),
        (3, "fehler"),
        (4, "fehler"),
    ]
    assert client.post(f"{P}/kurse/csv", json=eingabe).json() == {"anzahl": 1}
    [kurs] = client.get(f"{P}/wertpapiere/{papier}/kurse").json()
    assert (kurs["tag"], kurs["kurs"]) == ("2025-03-01", "12.12345678")


# --- Austausch (E-72) -------------------------------------------------------------------------

QUELLE = "depot.vorgang"


def verknuepfe(client: TestClient, umsatz_id: str, teil: Mapping[str, object]) -> Any:
    return client.post(
        f"{K}/umsaetze/{umsatz_id}/verknuepfung", json={"quelle": QUELLE, "teile": [teil]}
    )


def vorschlaege(client: TestClient, umsatz_id: str) -> Any:
    antwort = client.get(f"{K}/umsaetze/{umsatz_id}/vorschlaege")
    assert antwort.status_code == 200, antwort.text
    return antwort.json()


def test_kauf_wird_mit_umsatz_verknuepft(umgebung: Umgebung, client: TestClient) -> None:
    """Der Kauf steht schon im Depot; der Umsatz ist keine Ausgabe, und nichts zählt doppelt."""
    depot, papier = neues_depot(client), neues_papier(client)
    vorgang = angelegt(
        sende(client, depot, "kauf", papier, stueck="1", betrag="98.50", gebuehr="1.50")
    )
    konto_id = neues_konto(client)
    umsatz = neuer_umsatz(client, konto_id, "-100.00", buchungstag="2025-02-05")
    [eintrag] = [v for v in vorschlaege(client, umsatz)["zahlungen"] if v["quelle"] == QUELLE]
    assert eintrag["empfohlen"] is True
    assert eintrag["bezeichnung"] == "Kauf Welt-Fonds (Altersvorsorge)"
    teil = {"ziel": eintrag["ziel"], "betrag": "100.00", "buchung_id": eintrag["buchung_id"]}
    assert verknuepfe(client, umsatz, teil | {"betrag": "99.00"}).status_code == 422
    assert verknuepfe(client, umsatz, teil | {"buchung_id": None}).status_code == 404
    antwort = verknuepfe(client, umsatz, teil)
    assert antwort.status_code == 204, antwort.text
    salden = haushaltssalden(umgebung)
    assert konto(client, konto_id)["stand"] == "900.00"
    assert salden.get("konten.ausgaben", Decimal(0)) == 0
    assert salden["kern.externe_mittel"] == 0
    # Eine Korrektur ohne anderen Betrag lässt die Verknüpfung stehen.
    antwort = client.put(
        f"{P}/vorgaenge/{vorgang}",
        json={
            "art": "kauf",
            "tag": "2025-02-03",
            "wertpapier_id": papier,
            "stueck": "2",
            "betrag": "98.50",
            "gebuehr": "1.50",
        },
    )
    assert antwort.status_code == 200, antwort.text
    [zeile] = umsaetze(client)["umsaetze"]
    [verknuepft] = zeile["zuordnung"]["verknuepft"]
    assert verknuepft["ziel"] == "Kauf Welt-Fonds (Altersvorsorge)"
    assert verknuepft["storniert"] is False


def test_ausschuettung_und_gebuehr_aus_einem_umsatz(client: TestClient) -> None:
    depot, papier = neues_depot(client), neues_papier(client)
    angelegt(sende(client, depot, "kauf", papier, stueck="1", betrag="90.00"))
    konto_id = neues_konto(client)
    gutschrift = neuer_umsatz(client, konto_id, "7.50", verwendungszweck=f"Ertrag {WELT}")
    [eintrag] = [v for v in vorschlaege(client, gutschrift)["zahlungen"] if v["quelle"] == QUELLE]
    assert (eintrag["empfohlen"], eintrag["buchung_id"]) == (False, None)
    teil: dict[str, object] = {"ziel": eintrag["ziel"], "betrag": "7.50"}
    assert verknuepfe(client, gutschrift, teil).status_code == 204
    belastung = neuer_umsatz(client, konto_id, "-3.00")
    ziele = next(z for z in vorschlaege(client, belastung)["ziele"] if z["quelle"] == QUELLE)
    assert [z["bezeichnung"] for z in ziele["ziele"]] == [
        "Gebühr (Altersvorsorge)",
        "Steuer (Altersvorsorge)",
    ]
    teil = {"ziel": ziele["ziele"][0]["kennung"], "betrag": "3.00"}
    assert verknuepfe(client, belastung, teil).status_code == 204
    daten = lies(client, depot)
    assert daten["ausschuettungen"][0]["netto"] == "7.50"
    assert [(v["art"], v["geldfluss"]) for v in daten["vorgaenge"]] == [
        ("gebuehr", "-3.00"),
        ("ausschuettung", "7.50"),
        ("kauf", "-90.00"),
    ]


def test_vermoegenslage_und_sparplan(client: TestClient) -> None:
    depot, papier = neues_depot(client), neues_papier(client)
    aktie = neues_papier(client, AKTIE, "Muster AG", "aktie")
    for w in (papier, aktie):
        angelegt(sende(client, depot, "kauf", w, stueck="2", betrag="10.00"))
    setze_kurs(client, papier, "2025-03-01", "6")
    [zeile] = [z for z in client.get("/api/vermoegen").json()["zeilen"] if z["name"] == "Depot"]
    assert (zeile["betrag"], zeile["hinweis"]) == ("12.00", "1 Wertpapier ohne Kurs")

    beginn = (heute() + timedelta(days=1)).isoformat()
    plan = {
        "wertpapier_id": papier,
        "betrag": "25.00",
        "rhythmus": "monatlich",
        "beginn": beginn,
    }
    sparplan = angelegt(client.post(f"{P}/depots/{depot}/sparplaene", json=plan))
    vorschau = client.get("/api/liquiditaet/vorschau")
    assert vorschau.status_code == 200, vorschau.text
    assert "Sparplan Welt-Fonds" in vorschau.text
    plan["betrag"] = "30.00"
    assert client.put(f"{P}/sparplaene/{sparplan}", json=plan).status_code == 204
    assert lies(client, depot)["sparplaene"][0]["betrag"] == "30.00"
    assert client.delete(f"{P}/sparplaene/{sparplan}").status_code == 204
    assert lies(client, depot)["sparplaene"] == []


def test_sparplan_taeglich_und_woechentlich(client: TestClient) -> None:
    """E-71, Kap. 5.6 Nr. 3 und 9: anlegen, ändern, in der Vorschau wiederfinden."""
    depot, papier = neues_depot(client), neues_papier(client)
    beginn = monate_spaeter(heute().replace(day=1), 1)
    ende = beginn + timedelta(days=27)
    plan = {
        "wertpapier_id": papier,
        "betrag": "3.50",
        "rhythmus": "taeglich",
        "beginn": beginn.isoformat(),
        "ende": ende.isoformat(),
    }
    sparplan = angelegt(client.post(f"{P}/depots/{depot}/sparplaene", json=plan))
    posten = {
        "bezeichnung": "Sparen",
        "richtung": "ausgabe",
        "betrag": "3.50",
        "rhythmus": "monatlich",
        "beginn": beginn.isoformat(),
    }
    angelegt(client.post("/api/liquiditaet/posten", json=posten))

    def vorschau() -> Any:
        antwort = client.get("/api/liquiditaet/vorschau")
        assert antwort.status_code == 200, antwort.text
        return antwort.json()

    def raten() -> list[tuple[int, str]]:
        schritte = [s for s in vorschau()["schritte"] if s["quelle"] is not None]
        assert {s["herkunft"] for s in schritte} <= {"Sparplan Welt-Fonds"}
        return [(s["anzahl"], s["betrag"]) for s in schritte]

    # Vier ganze Wochen in einem Monat: zwanzig Raten, aber eine Zeile und ein Hinweis.
    assert raten() == [(20, "70.00")]
    assert len(vorschau()["doppelungen"]) == 1

    plan["rhythmus"] = "woechentlich"
    assert client.put(f"{P}/sparplaene/{sparplan}", json=plan).status_code == 204
    assert lies(client, depot)["sparplaene"][0]["rhythmus"] == "woechentlich"
    assert raten() == [(4, "14.00")]


def erfundene_isin(nummer: int) -> str:
    """Eine erfundene ISIN mit passender Prüfziffer."""
    for ziffer in range(10):
        with contextlib.suppress(EingabeUngueltigError):
            return gepruefte_isin(f"ZZ00MUSTR{nummer:02d}{ziffer}")
    raise AssertionError


def test_vorschau_mit_dreissig_taeglichen_sparplaenen(client: TestClient) -> None:
    """Rund 8.000 Raten; die Antwort nennt je Monat und Sparplan eine Zeile."""
    depot = neues_depot(client)
    for nummer in range(30):
        plan = {
            "wertpapier_id": neues_papier(client, erfundene_isin(nummer), f"Muster-Fonds {nummer}"),
            "betrag": "1.00",
            "rhythmus": "taeglich",
            "beginn": "2001-01-01",
        }
        angelegt(client.post(f"{P}/depots/{depot}/sparplaene", json=plan))
    beginn = time.perf_counter()
    antwort = client.get("/api/liquiditaet/vorschau")
    dauer = time.perf_counter() - beginn
    logging.getLogger(__name__).info("Vorschau mit 30 täglichen Sparplänen: %.2f s", dauer)
    assert antwort.status_code == 200, antwort.text
    schritte = antwort.json()["schritte"]
    assert sum(s["anzahl"] for s in schritte) > 7500
    assert len(schritte) <= 13 * 30
    assert dauer < 5


# --- Rechte, Verschlüsselung, Audit-Log -------------------------------------------------------


@pytest.mark.parametrize("betriebsart", ["haushalt_gemeinsam", "haushalt_getrennt"])
def test_nur_der_eigentuemer_sieht_etwas(umgebung: Umgebung, betriebsart: str) -> None:
    client = umgebung.client
    zu_zweit(client, betriebsart)
    als(client, ANMELDENAME)
    depot, papier = neues_depot(client), neues_papier(client)
    vorgang = angelegt(sende(client, depot, "kauf", papier, stueck="1", betrag="5.00"))
    setze_kurs(client, papier, "2025-03-01", "6")
    [kurs] = client.get(f"{P}/wertpapiere/{papier}/kurse").json()
    plan = {
        "wertpapier_id": papier,
        "betrag": "25.00",
        "rhythmus": "monatlich",
        "beginn": "2025-01-01",
    }
    sparplan = angelegt(client.post(f"{P}/depots/{depot}/sparplaene", json=plan))
    als(client, GAST)
    assert client.get(f"{P}/depots").json() == []
    assert client.get(f"{P}/wertpapiere").json() == []
    angaben = {"isin": WELT, "name": "x", "art": "etf"}
    gebuehr = {"art": "gebuehr", "tag": "2025-02-03", "gebuehr": "1.00"}
    antworten = [
        client.get(f"{P}/depots/{depot}"),
        client.put(f"{P}/depots/{depot}", json={"name": "x"}),
        client.get(f"{P}/wertpapiere/{papier}/kurse"),
        client.put(f"{P}/wertpapiere/{papier}", json=angaben),
        client.delete(f"{P}/wertpapiere/{papier}"),
        client.post(f"{P}/wertpapiere/{papier}/kurse", json={"tag": "2025-03-01", "kurs": "1"}),
        client.delete(f"{P}/kurse/{kurs['id']}"),
        client.post(f"{P}/depots/{depot}/vorgaenge", json=gebuehr),
        client.put(f"{P}/vorgaenge/{vorgang}", json=gebuehr),
        client.post(f"{P}/vorgaenge/{vorgang}/storno"),
        client.post(f"{P}/depots/{depot}/sparplaene", json=plan),
        client.put(f"{P}/sparplaene/{sparplan}", json=plan),
        client.delete(f"{P}/sparplaene/{sparplan}"),
        client.post(f"{P}/depots/{depot}/csv/vorschau", json=datei(DATEI) | {"spalten": SPALTEN}),
    ]
    assert [a.status_code for a in antworten] == [404] * len(antworten)
    # Dieselbe ISIN darf die andere Person selbst führen, aber kein fremdes Wertpapier nutzen.
    neues_papier(client)
    eigenes = neues_depot(client)
    assert sende(client, eigenes, "kauf", papier, stueck="1", betrag="1.00").status_code == 422
    zeilen = client.get("/api/vermoegen").json()["zeilen"]
    assert [z["betrag"] for z in zeilen if z["name"] == "Depot"] == ["0.00"]


def test_schluesselwechsel_beim_entfernen_einer_person(umgebung: Umgebung) -> None:
    """Der neue DEK öffnet alle Texte; Depots der entfernten Person sieht niemand (E-54)."""
    zu_dritt(umgebung)
    client = umgebung.client
    depot, papier = neues_depot(client), neues_papier(client)
    angelegt(sende(client, depot, "kauf", papier, stueck="1", betrag="5.00", notiz="geheim"))
    als(client, "jonas")
    fremd = neues_depot(client)
    als(client, ANMELDENAME)
    vorher = lies(client, depot)
    assert entferne(client, "jonas").status_code in {200, 204}
    als(client, ANMELDENAME)
    assert lies(client, depot) == vorher
    assert vorher["vorgaenge"][0]["notiz"] == "geheim"
    assert client.get(f"{P}/wertpapiere").json()[0]["name"] == "Welt-Fonds"
    assert client.get(f"{P}/depots/{fremd}").status_code == 404


def test_texte_verschluesselt_und_nicht_im_protokoll(
    umgebung: Umgebung, client: TestClient, caplog: pytest.LogCaptureFixture
) -> None:
    caplog.set_level(logging.DEBUG)
    geheim = ["Altersvorsorge", "Musterbank", "Welt-Fonds", "nur gespart"]
    depot, papier = neues_depot(client), neues_papier(client)
    angelegt(sende(client, depot, "kauf", papier, stueck="1", betrag="5.00", notiz=geheim[-1]))
    with umgebung.fabrik() as session:
        roh = b"".join(
            wert
            for modell in (DepotZeile, WertpapierZeile, DepotVorgang)
            for zeile in session.scalars(select(modell))
            for wert in vars(zeile).values()
            if isinstance(wert, bytes)
        )
        # Das Audit-Log schreibt am Ende der Transaktion; in dieser hier vorgezogen.
        session.execute(text("SET CONSTRAINTS ALL IMMEDIATE"))
        eintraege = session.scalars(
            select(AuditEintrag).where(
                AuditEintrag.entitaet_typ.in_(["depot", "wertpapier", "depot_vorgang"])
            )
        ).all()
    assert roh
    protokoll = caplog.text + " ".join(str(e.felder) for e in eintraege)
    for wort in geheim:
        assert wort.encode() not in roh
        assert wort not in protokoll
    assert {e.entitaet_typ for e in eintraege} == {"depot", "wertpapier", "depot_vorgang"}
