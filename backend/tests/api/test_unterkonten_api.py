# SPDX-License-Identifier: AGPL-3.0-or-later
"""Unterkonten, Töpfe und Dateien mit mehreren Konten über die Schnittstelle (Fachkonzept Kap. 5.10,
8; E-78). Alle Namen und Beträge sind erfunden.
"""

import logging
import time
import uuid
from base64 import b64encode
from collections.abc import Iterator
from datetime import timedelta
from decimal import Decimal
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import Engine

from app.module.konten.auszug.datei import HOECHSTENS_ZEILEN
from tests.anmeldung import ANMELDENAME, richte_ein
from tests.api.test_kategorien_api import kategorien, monat
from tests.api.test_konten_api import (
    CSV_PROFIL,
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
from tests.api.test_schluesselwechsel_api import Umgebung
from tests.exceldatei import (
    Blatt,
    Roh,
    aufgeteilt,
    englisches_excel,
    mappe,
    nicht_aufgeteilt,
)
from tests.kern.import_.test_camt053 import eintrag
from tests.module.konten.revolutdatei import (
    AUS_TOPF,
    ERSPARTES,
    GIRO,
    Auszugsbau,
    als_datei,
    in_topf,
)

ZWEITE_IBAN = "DE89370400440532013000"
FREIES_PROFIL = {
    "name": "Früher von Hand zugeordnet",
    "spalte_buchungstag": "Tag",
    "spalte_betrag": "Betrag",
    "spalten_verwendungszweck": ["Art"],
    "spalte_gegen_name": "Beschreibung",
    "spalte_waehrung": "Währung",
    "trennzeichen": ",",
    "datumsformat": "%Y-%m-%d",
    "dezimaltrennzeichen": ".",
    "tausendertrennzeichen": None,
}


@pytest.fixture
def umgebung(app_engine: Engine, tmp_path: Path) -> Iterator[Umgebung]:
    with offene_umgebung(app_engine, tmp_path) as offen:
        yield offen


@pytest.fixture
def client(umgebung: Umgebung) -> TestClient:
    richte_ein(umgebung.client)
    return umgebung.client


def anfrage(daten: bytes, *entscheidungen: dict[str, Any], **angaben: Any) -> dict[str, Any]:
    return {
        "datei": b64encode(daten).decode(),
        "entscheidungen": list(entscheidungen),
        **angaben,
    }


def vorschau(
    client: TestClient, daten: bytes, *entscheidungen: dict[str, Any], **angaben: Any
) -> Any:
    antwort = client.post(f"{K}/auszuege/vorschau", json=anfrage(daten, *entscheidungen, **angaben))
    assert antwort.status_code == 200, antwort.text
    return antwort.json()


def lies_ein(
    client: TestClient, daten: bytes, *entscheidungen: dict[str, Any], **angaben: Any
) -> Any:
    """Einlesen und prüfen, dass die Vorschau genau das Ergebnis genannt hat."""
    plan = vorschau(client, daten, *entscheidungen, **angaben)
    antwort = client.post(f"{K}/auszuege", json=anfrage(daten, *entscheidungen, **angaben))
    assert antwort.status_code == 201, antwort.text
    eingelesen = antwort.json()
    je_nummer = {k["nummer"]: k["konto_id"] for k in eingelesen["konten"]}
    for k in plan["konten"]:
        if k["plan"] is None:
            continue
        k_plan, ist = k["plan"], konto(client, je_nummer[k["nummer"]])
        assert (ist["name"], ist["waehrung"], ist["anfang_am"]) == (
            k["name"],
            k["waehrung"],
            k_plan["nachher"]["anfang_am"],
        )
        assert bank(ist) == k_plan["nachher"]["stand_heute"]
        assert ist["stand"] == k_plan["nicht_zugeordnet"]
        erwartet = {t["name"]: t["stand"] for t in k_plan["toepfe"] if t["stand"] is not None}
        assert toepfe(client, ist["id"]) == erwartet
    return eingelesen


def bank(k: Any) -> str:
    """Kontostand, wie ihn die Bank nennt."""
    return k["stand"] if k["stand_mit_toepfen"] is None else k["stand_mit_toepfen"]


def namens(client: TestClient, name: str) -> Any:
    [gefunden] = [k for k in konten(client) if k["name"] == name]
    return gefunden


def toepfe(client: TestClient, konto_id: str) -> dict[str, str]:
    return {
        k["name"]: k["stand"]
        for k in konten(client)
        if k["topf"] and k["hauptkonto_id"] == konto_id
    }


def frei_eingelesen(client: TestClient, konto_id: str, bau: Auszugsbau, **profil: Any) -> None:
    """Dieselben Zeilen vorher über ein eigenes CSV-Profil, wie es vor der Vorlage nötig war:
    alles in ein Konto, Betrag ohne Gebühr."""
    antwort = client.post("/api/import/csv-profile", json=FREIES_PROFIL | profil)
    assert antwort.status_code == 201, antwort.text
    zeilen = ["Tag,Betrag,Art,Beschreibung,Währung"]
    zeilen += [f"{z[3][:10]},{z[5]},{z[0]},{z[4]},{z[7]}" for z in bau.zeilen]
    datei = anfrage("\n".join(zeilen).encode(), konto_id=konto_id, profil_id=antwort.json()["id"])
    eingelesen = client.post(f"{K}/auszuege", json=datei)
    assert eingelesen.status_code == 201, eingelesen.text


def topf_anlegen(client: TestClient, konto_id: str, name: str, **werte: object) -> str:
    return neues_konto(
        client,
        name=name,
        art=konto(client, konto_id)["art"],
        hauptkonto_id=konto_id,
        topf=True,
        iban=None,
        bank=None,
        bekannter_stand=None,
        bekannt_am=None,
        **werte,
    )


# --- Erster und weitere Auszüge -----------------------------------------------------------------


def test_erster_auszug_legt_alle_konten_an(umgebung: Umgebung, client: TestClient) -> None:
    bau = Auszugsbau(Giro="100.00").zeile("-12.50")
    bau.sparen("20.00", "Urlaub").sparen("5.00", "Käse von Anna")
    daten = bau.zeile("7.00", waehrung="USD").daten()
    plan = vorschau(client, daten)
    assert (plan["format"], plan["umbuchungen"], plan["umtausche"]) == ("revolut", 2, 0)
    giro, sparen, dollar = plan["konten"]
    assert [(k["name"], k["wahl"], k["weg"]) for k in plan["konten"]] == [
        ("Revolut Giro", "neu", "neu"),
        ("Revolut Erspartes", "neu", "neu"),
        ("Revolut Giro USD", "neu", "neu"),
    ]
    assert giro["unter_nummer"] is None
    assert (sparen["unter_nummer"], dollar["unter_nummer"]) == (giro["nummer"], giro["nummer"])
    assert (sparen["art"], sparen["plan"]["nicht_zugeordnet"]) == ("sparen", "0.00")
    assert [(t["name"], t["stand"], t["wahl"]) for t in sparen["plan"]["toepfe"]] == [
        ("Urlaub", "20.00", "neu"),
        ("Käse von Anna", "5.00", "neu"),
    ]
    assert konten(client) == []  # Die Vorschau speichert nichts.

    lies_ein(client, daten)
    haupt = namens(client, "Revolut Giro")
    assert (haupt["stand"], haupt["bekannt_am"], haupt["bank"]) == (
        "62.50",
        "2025-03-03",
        "Revolut",
    )
    assert haupt["summe"] == {
        "betrag": "87.50",
        "waehrung": "EUR",
        "umgerechnet": False,
        "unvollstaendig": True,  # Für den Dollar gibt es keinen Kurs.
        "ohne_stand": 0,
    }
    spar = namens(client, "Revolut Erspartes")
    assert (spar["hauptkonto_id"], spar["topf"], bank(spar)) == (haupt["id"], False, "25.00")
    # Umbuchungen sind keine Ausgaben.
    assert haushaltssalden(umgebung)["konten.ausgaben"] == Decimal("12.50")
    assert haushaltssalden(umgebung)["konten.umbuchung"] == 0


def test_naechster_auszug_ohne_nachfrage_nennt_den_neuen_topf(client: TestClient) -> None:
    lies_ein(client, Auszugsbau(Giro="100.00").sparen("20.00", "Urlaub").daten())
    haupt = namens(client, "Revolut Giro")
    # Ein eigener Name bleibt; wiedererkannt wird das Konto trotzdem.
    angaben = {k: haupt[k] for k in ("art", "bekannter_stand", "bekannt_am")} | {"name": "Alltag"}
    assert client.put(f"{K}/bankkonten/{haupt['id']}", json=angaben).status_code == 204
    bau = Auszugsbau("2025-04-01", Giro="80.00", Erspartes="20.00")
    daten = bau.sparen("3.00", "Fahrrad").sparen("4.00", "Urlaub").daten()
    plan = vorschau(client, daten)
    assert [(k["name"], k["weg"]) for k in plan["konten"]] == [
        ("Alltag", "bekannt"),
        ("Revolut Erspartes", "bekannt"),
    ]
    assert [(t["name"], t["weg"]) for t in plan["konten"][1]["plan"]["toepfe"]] == [
        ("Fahrrad", "neu"),
        ("Urlaub", "bekannt"),
    ]
    lies_ein(client, daten)
    sparen = namens(client, "Revolut Erspartes")
    assert toepfe(client, sparen["id"]) == {"Urlaub": "24.00", "Fahrrad": "3.00"}
    assert bank(namens(client, "Alltag")) == "73.00"


def test_umbenennen_zusammenlegen_und_auslassen(client: TestClient) -> None:
    bau = Auszugsbau(Giro="100.00").sparen("1.00", "Reise").sparen("2.00", "Reise alt")
    daten = bau.sparen("4.00", "Rest").zeile("9.00", waehrung="USD").daten()
    _, sparen, dollar = vorschau(client, daten)["konten"]
    reise, alt, rest = (t["nummer"] for t in sparen["plan"]["toepfe"])
    lies_ein(
        client,
        daten,
        {"nummer": sparen["nummer"], "wahl": "neu", "name": "Tagesgeld"},
        {"nummer": reise, "wahl": "neu", "name": "Große Reise"},
        {"nummer": alt, "wahl": "zusammen", "mit": reise},
        {"nummer": rest, "wahl": "auslassen"},
        {"nummer": dollar["nummer"], "wahl": "auslassen"},
    )
    assert {k["name"] for k in konten(client)} == {"Revolut Giro", "Tagesgeld", "Große Reise"}
    tagesgeld = namens(client, "Tagesgeld")
    # Ein ausgelassener Topf bleibt „noch nicht zugeordnet“, der Kontostand stimmt.
    assert (tagesgeld["stand"], bank(tagesgeld)) == ("4.00", "7.00")
    # Alles gilt beim nächsten Mal weiter.
    bau = Auszugsbau("2025-04-01", Giro="93.00", Erspartes="7.00").sparen("1.00", "Reise alt")
    plan = vorschau(client, bau.sparen("1.00", "Rest").zeile("1.00", waehrung="USD").daten())
    assert [k["wahl"] for k in plan["konten"]] == ["vorhanden", "vorhanden", "auslassen"]
    genannte = [t for t in plan["konten"][1]["plan"]["toepfe"] if t["nummer"]]
    assert [(t["wahl"], t["weg"]) for t in genannte] == [
        ("vorhanden", "bekannt"),
        ("auslassen", "bekannt"),
    ]


@pytest.mark.parametrize(
    "entscheidung",
    [
        {"nummer": 1, "wahl": "zusammen", "mit": 2},
        {"nummer": 1, "wahl": "vorhanden", "konto_id": None},
        {"nummer": 3, "wahl": "zusammen", "mit": 3},
        {"nummer": 3, "wahl": "zusammen", "mit": 1},
    ],
)
def test_unpassende_entscheidung(client: TestClient, entscheidung: dict[str, Any]) -> None:
    daten = Auszugsbau(Giro="9.00").sparen("1.00", "A").daten()
    for pfad in ("auszuege/vorschau", "auszuege"):
        antwort = client.post(f"{K}/{pfad}", json=anfrage(daten, entscheidung))
        assert antwort.status_code == 422, antwort.text
    assert konten(client) == []


# --- Auszahlungen ohne Namen --------------------------------------------------------------------


def test_auszahlung_mit_eindeutigem_und_mehrdeutigem_topf(client: TestClient) -> None:
    bau = Auszugsbau(Giro="500.00").sparen("100.00", "Groß").sparen("20.00", "Klein")
    daten = bau.entnehmen("60.00").entnehmen("15.00").daten()
    sparen = vorschau(client, daten)["konten"][1]["plan"]
    # 60 kann nur der große decken; danach hat er 40, und für 15 kommen beide infrage.
    [offen] = sparen["offene"]
    assert (offen["betrag"], offen["text"], offen["moeglich"]) == ("-15.00", AUS_TOPF, [0, 1])
    assert sparen["offene_gesamt"] == 1
    assert [t["stand"] for t in sparen["toepfe"]] == ["40.00", "20.00"]
    assert (sparen["nicht_zugeordnet"], sparen["nachher"]["stand_heute"]) == ("-15.00", "45.00")
    # Die Person wählt für diese Zeile; die Vorschläge zeigen auf die Liste der Töpfe.
    klein = sparen["toepfe"][offen["moeglich"][1]]["nummer"]
    lies_ein(client, daten, zeilen=[{"zeile": offen["zeile"], "topf_nummer": klein}])
    konto_id = namens(client, "Revolut Erspartes")["id"]
    assert toepfe(client, konto_id) == {"Groß": "40.00", "Klein": "5.00"}
    assert umsaetze(client, konto_id=konto_id)["anzahl"] == 0


def test_offene_auszahlung_spaeter_verschieben(umgebung: Umgebung, client: TestClient) -> None:
    bau = Auszugsbau(Giro="500.00").sparen("30.00", "Eins").sparen("30.00", "Zwei")
    lies_ein(client, bau.entnehmen("10.00").entnehmen("5.00").daten())
    sparen = namens(client, "Revolut Erspartes")
    assert (sparen["stand"], bank(sparen)) == ("-15.00", "45.00")
    offene = umsaetze(client, konto_id=sparen["id"])["umsaetze"]
    ziel = namens(client, "Zwei")["id"]
    vorher = haushaltssalden(umgebung)
    antwort = client.post(
        f"{K}/bankkonten/{ziel}/verschiebung", json={"umsatz_ids": [u["id"] for u in offene]}
    )
    assert (antwort.status_code, antwort.json()) == (200, {"verschoben": 2})
    assert toepfe(client, sparen["id"]) == {"Eins": "30.00", "Zwei": "15.00"}
    assert bank(konto(client, sparen["id"])) == "45.00"
    assert haushaltssalden(umgebung) == vorher  # Umbuchungen bleiben Umbuchungen.
    # Der nächste, überlappende Auszug erkennt sie auch im Topf wieder.
    plan = vorschau(client, bau.zeile("-1.00").daten())
    assert [(k["plan"]["neu"], k["plan"]["bekannt"]) for k in plan["konten"]] == [(1, 4), (0, 4)]
    assert plan["konten"][1]["plan"]["offene_gesamt"] == 0


def test_verschieben_nur_innerhalb_des_kontos(client: TestClient) -> None:
    lies_ein(client, Auszugsbau(Giro="500.00").zeile("-1.00").sparen("30.00", "Eins").daten())
    giro, eins = namens(client, "Revolut Giro"), namens(client, "Eins")
    ids = [u["id"] for u in umsaetze(client, konto_id=giro["id"])["umsaetze"]]
    pfad = f"{K}/bankkonten/{eins['id']}/verschiebung"
    assert client.post(pfad, json={"umsatz_ids": ids}).status_code == 409
    assert client.post(pfad, json={"umsatz_ids": [str(uuid.uuid4())]}).status_code == 404
    assert client.post(pfad, json={"umsatz_ids": []}).status_code == 422


# --- Unbekannter Anfangsstand -------------------------------------------------------------------


def test_unbekannter_anfangsstand_laesst_sich_verteilen(client: TestClient) -> None:
    """Vor dem Auszug lagen 100 in Töpfen, deren Stand die Datei nicht nennt."""
    bau = Auszugsbau(Giro="500.00", Erspartes="100.00")
    lies_ein(client, bau.sparen("10.00", "Eins").sparen("20.00", "Zwei").daten())
    sparen = namens(client, "Revolut Erspartes")
    assert (sparen["stand"], bank(sparen)) == ("100.00", "130.00")
    pfad = f"{K}/bankkonten/{sparen['id']}/verteilung"
    angaben = client.get(pfad).json()
    assert angaben["tag"] == "2025-03-03"
    assert [t["angegeben"] for t in angaben["toepfe"]] == [False, False]
    eins, zwei = namens(client, "Eins")["id"], namens(client, "Zwei")["id"]
    neu = {"toepfe": [{"topf_id": eins, "stand": "70.00"}, {"topf_id": zwei, "stand": "60.00"}]}
    assert client.put(pfad, json=neu).status_code == 204
    assert toepfe(client, sparen["id"]) == {"Eins": "70.00", "Zwei": "60.00"}
    ist = konto(client, sparen["id"])
    assert (ist["stand"], bank(ist)) == ("0.00", "130.00")
    # Der nächste Auszug rechnet mit den angegebenen Ständen weiter.
    bau = Auszugsbau("2025-04-01", Giro="470.00", Erspartes="130.00").entnehmen("65.00")
    lies_ein(client, bau.daten())
    assert toepfe(client, sparen["id"]) == {"Eins": "5.00", "Zwei": "60.00"}
    # Vergessen heißt: Es bleibt nur, was die Umsätze sagen.
    neu = {"toepfe": [{"topf_id": eins, "stand": None}]}
    assert client.put(pfad, json=neu).status_code == 204
    ist = konto(client, sparen["id"])
    assert (konto(client, eins)["stand"], bank(ist)) == ("-55.00", "65.00")
    assert ist["stand"] == "60.00"


def test_verteilen_braucht_den_kontostand(client: TestClient) -> None:
    konto_id = neues_konto(client, bekannter_stand=None, bekannt_am=None)
    topf = topf_anlegen(client, konto_id, "Topf")
    pfad = f"{K}/bankkonten/{konto_id}/verteilung"
    assert client.get(pfad).json()["tag"] is None
    angaben = {"toepfe": [{"topf_id": topf, "stand": "1.00"}]}
    assert client.put(pfad, json=angaben).status_code == 409
    fremd = {"toepfe": [{"topf_id": neues_konto(client), "stand": "1.00"}]}
    mit_stand = neues_konto(client)
    assert client.put(f"{K}/bankkonten/{mit_stand}/verteilung", json=fremd).status_code == 404


# --- Kontostand der Bank ------------------------------------------------------------------------


def test_aelterer_auszug_aendert_den_stand_nicht(client: TestClient) -> None:
    bau = Auszugsbau("2025-02-01", Giro="10.00").zeile("40.00").am("2025-03-01").zeile("-5.00")
    lies_ein(client, bau.daten(slice(1, 2)))
    lies_ein(client, bau.daten(slice(0, 1)))
    giro = namens(client, "Revolut Giro")
    assert (giro["stand"], giro["bekannt_am"], giro["anfangsbestand"]) == (
        "45.00",
        "2025-03-01",
        "10.00",
    )


@pytest.mark.parametrize(
    ("erster", "zweiter"),
    [
        pytest.param(slice(0, 1), slice(0, 3), id="zweimal am selben Tag geholt"),
        pytest.param(slice(0, 3), slice(0, 1), id="der weitere zuerst"),
        pytest.param(slice(0, 1), slice(1, 3), id="der zweite beginnt mitten am Tag"),
        pytest.param(slice(1, 3), slice(0, 1), id="der frühere Teil des Tags danach"),
        pytest.param(slice(0, 2), slice(1, 3), id="überlappend mitten am Tag"),
    ],
)
def test_zwei_auszuege_enden_am_selben_tag(
    client: TestClient, erster: slice, zweiter: slice
) -> None:
    bau = Auszugsbau(Giro="100.00").zeile("-5.00").zeile("-7.50").zeile("-2.00")
    lies_ein(client, bau.daten(erster))
    lies_ein(client, bau.daten(zweiter))
    giro = namens(client, "Revolut Giro")
    assert (giro["stand"], giro["anfangsbestand"]) == ("85.50", "100.00")


def test_gebuehr(client: TestClient) -> None:
    lies_ein(
        client,
        Auszugsbau(Giro="10.00").zeile("0.00", "Abo", art="Belastung", gebuehr="2.00").daten(),
    )
    [zeile] = umsaetze(client)["umsaetze"]
    assert (zeile["betrag"], zeile["gebuehr"], zeile["gegenueber"]) == ("-2.00", "2.00", "Abo")
    assert namens(client, "Revolut Giro")["stand"] == "8.00"


def test_gerissene_kette_fragt_nach(client: TestClient) -> None:
    bau = Auszugsbau(Giro="10.00").zeile("1.00").zeile("2.00").zeile("4.00")
    del bau.zeilen[1]
    assert vorschau(client, bau.daten())["luecken"] == [3]
    ohne = client.post(f"{K}/auszuege", json=anfrage(bau.daten()))
    assert (ohne.status_code, "fehlen Zeilen" in ohne.json()["detail"]) == (422, True)
    assert konten(client) == []
    lies_ein(client, bau.daten(), trotz_luecken=True)
    # Der letzte Kontostand der Datei gilt.
    assert namens(client, "Revolut Giro")["stand"] == "17.00"


def test_uebergangene_und_unlesbare_zeilen_stehen_in_der_vorschau(client: TestClient) -> None:
    bau = Auszugsbau().zeile("1.00").zeile("-3.00", status="AUSSTEHEND").zeile("2.00")
    bau.zeile("5.00", produkt="Gold")
    bau.zeilen[2][5] = "zwei"
    plan = vorschau(client, bau.daten())
    assert plan["uebergangen"] == [
        {"grund": "ausstehend", "name": None, "zeilen": 1},
        {"grund": "unbekanntes_produkt", "name": "Gold", "zeilen": 1},
    ]
    [fehler] = plan["fehler"]
    assert (fehler["nummer"], "zwei" in fehler["fehler"]) == (4, False)


# --- Wiedererkennen -----------------------------------------------------------------------------


def test_ueberlappende_auszuege(client: TestClient) -> None:
    bau = Auszugsbau(Giro="100.00")
    for _ in range(3):  # Gleiche Zeilen in derselben Sekunde sind verschiedene Umsätze.
        bau.am("2025-03-03 09:00:00").zeile("-5.00")
    for _ in range(2):
        bau.am("2025-03-04 09:00:00").zeile("-5.00")
    lies_ein(client, bau.daten(slice(0, 4)))
    giro = namens(client, "Revolut Giro")
    assert (umsaetze(client)["anzahl"], giro["moegliche_dubletten"]) == (4, 0)
    plan = vorschau(client, bau.daten(slice(1, 5)))["konten"][0]["plan"]
    assert (plan["neu"], plan["bekannt"]) == (1, 3)
    lies_ein(client, bau.daten(slice(1, 5)))
    assert (umsaetze(client)["anzahl"], konto(client, giro["id"])["stand"]) == (5, "75.00")


def test_dieselbe_datei_noch_einmal_aendert_nichts(client: TestClient) -> None:
    bau = Auszugsbau(Giro="100.00").sparen("5.00", "A").zeile("-1.00", waehrung="USD")
    lies_ein(client, bau.daten())
    vorher = konten(client), umsaetze(client)
    antwort = lies_ein(client, bau.daten())
    assert (antwort["neu"], {k["import_id"] for k in antwort["konten"]}) == (0, {None})
    assert (konten(client), umsaetze(client)) == vorher


def test_storniertes_kommt_nur_auf_wunsch_wieder(client: TestClient) -> None:
    daten = Auszugsbau(Giro="100.00").zeile("-5.00", "Weg").zeile("-6.00", "Bleibt").daten()
    lies_ein(client, daten)
    [weg] = umsaetze(client, suche="Weg")["umsaetze"]
    assert client.post(f"{K}/umsaetze/{weg['id']}/storno").status_code == 204
    plan = vorschau(client, daten)["konten"][0]["plan"]
    assert (plan["neu"], plan["bekannt"], plan["storniert"]) == (0, 1, 1)
    lies_ein(client, daten)
    assert umsaetze(client)["anzahl"] == 1
    lies_ein(client, daten, nochmal=True)
    assert umsaetze(client)["anzahl"] == 2


def test_korrigierter_umsatz_wird_erkannt(client: TestClient) -> None:
    daten = Auszugsbau(Giro="100.00").zeile("-5.00").daten()
    lies_ein(client, daten)
    [alt] = umsaetze(client)["umsaetze"]
    neu = {"buchungstag": "2025-03-05", "betrag": "-5.00", "gegenueber": "Anders"}
    antwort = client.post(f"{K}/umsaetze/{alt['id']}/korrektur", json=neu)
    assert antwort.status_code == 201
    lies_ein(client, daten)
    [zeile] = umsaetze(client)["umsaetze"]
    assert (zeile["gegenueber"], zeile["begonnen_am"]) == ("Anders", "2025-03-03")


def test_import_zuruecknehmen_gilt_fuer_die_ganze_datei(client: TestClient) -> None:
    lies_ein(client, Auszugsbau(Giro="100.00").sparen("5.00", "A").zeile("-1.00").daten())
    giro, sparen = namens(client, "Revolut Giro"), namens(client, "Revolut Erspartes")
    [lauf] = client.get(f"{K}/bankkonten/{giro['id']}/importe").json()
    assert (lauf["zeilen"], lauf["weitere_konten"], lauf["format"]) == (2, 1, "revolut")
    assert client.post(f"{K}/importe/{lauf['id']}/storno").status_code == 204
    assert umsaetze(client)["anzahl"] == 0
    [anderer] = client.get(f"{K}/bankkonten/{sparen['id']}/importe").json()
    assert anderer["storniert"] == 1


# --- Früher frei eingelesen ---------------------------------------------------------------------


def test_viele_gleiche_betraege_nach_freiem_import(client: TestClient) -> None:
    """Das ganze Produkt lag bisher in einem einzigen Konto. Danach steht jeder Umsatz genau
    einmal da, in seinem Topf, und keiner ist doppelt."""
    bau = Auszugsbau(Giro="1000.00")
    for i in range(30):
        bau.am("2025-03-03 09:00:00") if i % 2 else bau.am("2025-03-03 10:00:00")
        bau.zeile("-5.00", ("Bäcker", "Kiosk", "Markt")[i % 3])
    for i in range(12):
        bau.am("2025-03-04 09:00:00").sparen("5.00", ("Eins", "Zwei", "Drei")[i % 3])
    alt = neues_konto(client, bekannter_stand="790.00", bekannt_am="2025-03-04", iban=None)
    frei_eingelesen(client, alt, bau)
    # Gleiche Zeilen des freien Imports waren zum Teil nur mögliche Dubletten.
    assert konto(client, alt)["moegliche_dubletten"] > 0
    neu = bau.am("2025-03-05").zeile("-5.00", "Bäcker").daten()
    plan = vorschau(client, neu, konto_id=alt)
    giro, sparen = plan["konten"]
    assert (giro["konto_id"], giro["weg"], sparen["wahl"]) == (alt, "vorschlag", "neu")
    assert (giro["plan"]["neu"], giro["plan"]["nachgetragen"]) == (1, 42)
    assert (sparen["plan"]["neu"], sparen["plan"]["nachgetragen"]) == (0, 12)
    lies_ein(client, neu, konto_id=alt)
    assert umsaetze(client)["anzahl"] == 55
    assert umsaetze(client, staende=["moegliche_dublette", "dublette"])["anzahl"] == 0
    assert konto(client, alt)["stand"] == "785.00"
    assert toepfe(client, namens(client, "Revolut Erspartes")["id"]) == {
        "Eins": "20.00",
        "Zwei": "20.00",
        "Drei": "20.00",
    }
    # Und ein weiteres Mal ändert nichts mehr.
    assert lies_ein(client, neu)["neu"] == 0
    assert umsaetze(client)["anzahl"] == 55


def test_freier_import_mit_gebuehr_und_kategorie(client: TestClient) -> None:
    """Der freie Import kannte die Gebühr nicht. Notiz und Kategorie bleiben."""
    bau = Auszugsbau(Giro="100.00").zeile("-10.00", "Reisebüro", gebuehr="0.50")
    alt = neues_konto(client, bekannter_stand="90.00", bekannt_am="2025-03-03", iban=None)
    frei_eingelesen(client, alt, bau)
    [zeile] = umsaetze(client)["umsaetze"]
    kategorie = next(k["id"] for k in kategorien(client).values() if k["richtung"] == "ausgabe")
    teile = {"teile": [{"kategorie_id": kategorie, "betrag": "-10.00"}]}
    assert client.put(f"{K}/umsaetze/{zeile['id']}/kategorien", json=teile).status_code == 204
    notiz = {"notiz": "Mit Beleg"}
    assert client.put(f"{K}/umsaetze/{zeile['id']}/notiz", json=notiz).status_code == 204
    lies_ein(client, bau.daten(), konto_id=alt)
    [neu] = umsaetze(client)["umsaetze"]
    assert (neu["betrag"], neu["gebuehr"], neu["notiz"]) == ("-10.50", "0.50", "Mit Beleg")
    assert [(t["kategorie_id"], t["betrag"]) for t in neu["kategorien"]] == [(kategorie, "-10.50")]
    assert konto(client, alt)["stand"] == "89.50"


def test_von_hand_erfasstes_ist_hoechstens_moegliche_dublette(client: TestClient) -> None:
    alt = neues_konto(client, bekannter_stand="95.00", bekannt_am="2025-03-03", iban=None)
    neuer_umsatz(client, alt, "-5.00", buchungstag="2025-03-02", gegenueber="Musterladen")
    lies_ein(client, Auszugsbau(Giro="100.00").zeile("-5.00").daten(), konto_id=alt)
    assert umsaetze(client, staende=["gebucht"])["anzahl"] == 1
    assert konto(client, alt)["moegliche_dubletten"] == 1
    assert konto(client, alt)["stand"] == "95.00"


# --- Aufteilen ----------------------------------------------------------------------------------


def test_bestehendes_konto_aufteilen(umgebung: Umgebung, client: TestClient) -> None:
    """Ohne Umsätze neu einzulesen; die Summe bleibt gleich."""
    bau = Auszugsbau()
    bau.zeile("40.00", in_topf("Urlaub"), produkt=ERSPARTES)
    bau.am("2025-03-04").zeile("10.00", in_topf("Rad"), produkt=ERSPARTES)
    bau.am("2025-03-05").zeile("-30.00", AUS_TOPF, produkt=ERSPARTES)
    bau.am("2025-03-06").zeile("-5.00", AUS_TOPF, produkt=ERSPARTES)
    alt = neues_konto(
        client, art="sparen", bekannter_stand="15.00", bekannt_am="2025-03-06", iban=None
    )
    frei_eingelesen(client, alt, bau)
    salden = haushaltssalden(umgebung)
    pfad = f"{K}/bankkonten/{alt}/aufteilung"
    vorschlag = client.get(pfad).json()
    # 30 kann nur „Urlaub“ gewesen sein, 5 beide.
    assert vorschlag == {
        "toepfe": [
            {"name": "Urlaub", "topf_id": None, "umsaetze": 2, "betrag": "10.00"},
            {"name": "Rad", "topf_id": None, "umsaetze": 1, "betrag": "10.00"},
        ],
        "offen": 1,
        "betrag_offen": "-5.00",
    }
    angaben = {"toepfe": [{"vorschlag": "Urlaub", "name": "Ferien"}]}
    antwort = client.post(pfad, json=angaben)
    assert (antwort.status_code, antwort.json()) == (200, {"verschoben": 3})
    assert toepfe(client, alt) == {"Ferien": "10.00", "Rad": "10.00"}
    ist = konto(client, alt)
    assert (ist["stand"], bank(ist)) == ("-5.00", "15.00")
    assert haushaltssalden(umgebung) == salden
    # Noch einmal gibt es nichts zu tun.
    assert client.post(pfad, json={"toepfe": []}).status_code == 409


def test_aufteilen_zusammenlegen_und_auslassen(client: TestClient) -> None:
    bau = Auszugsbau()
    for name, betrag in (("A", "10.00"), ("B", "20.00"), ("C", "30.00")):
        bau.zeile(betrag, in_topf(name), produkt=ERSPARTES)
    alt = neues_konto(client, bekannter_stand="60.00", bekannt_am="2025-03-03", iban=None)
    frei_eingelesen(client, alt, bau)
    pfad = f"{K}/bankkonten/{alt}/aufteilung"
    leer = {"toepfe": [{"vorschlag": "A", "name": " "}]}
    assert client.post(pfad, json=leer).status_code == 422
    angaben = [("A", "Eins"), ("B", "Eins"), ("C", None)]
    antwort = client.post(pfad, json={"toepfe": [{"vorschlag": v, "name": n} for v, n in angaben]})
    assert antwort.json() == {"verschoben": 2}
    assert (toepfe(client, alt), konto(client, alt)["stand"]) == ({"Eins": "30.00"}, "30.00")


def test_kreditkarte_und_topf_lassen_sich_nicht_aufteilen(client: TestClient) -> None:
    karte = neues_konto(client, art="kreditkarte", iban=None)
    giro = neues_konto(client)
    topf = topf_anlegen(client, giro, "Topf")
    for konto_id in (karte, topf):
        assert client.get(f"{K}/bankkonten/{konto_id}/aufteilung").status_code == 409


# --- Mit IBAN -----------------------------------------------------------------------------------


def auszuege(*konten_: tuple[str, str, tuple[str, ...]]) -> bytes:
    """CAMT.053 mit mehreren Auszügen aus (IBAN, Währung, Einträge)."""
    teile = "".join(
        f"<Stmt><Acct><Id><IBAN>{iban}</IBAN></Id><Ccy>{waehrung}</Ccy></Acct>"
        + "".join(eintraege).replace('Ccy="EUR"', f'Ccy="{waehrung}"')
        + "</Stmt>"
        for iban, waehrung, eintraege in konten_
    )
    return (
        '<?xml version="1.0" encoding="UTF-8"?>'
        '<Document xmlns="urn:iso:std:iso:20022:tech:xsd:camt.053.001.02">'
        f"<BkToCstmrStmt>{teile}</BkToCstmrStmt></Document>"
    ).encode()


def zahlung(betrag: str, iban: str, *, ein: bool = False, tag: str = "2025-02-03") -> str:
    wer = "Dbtr" if ein else "Cdtr"
    return eintrag(
        betrag=betrag,
        ind="CRDT" if ein else "DBIT",
        buchung=tag,
        details=(
            f"<TxDtls><RltdPties><{wer}><Nm>Muster</Nm></{wer}><{wer}Acct><Id><IBAN>{iban}</IBAN>"
            f"</Id></{wer}Acct></RltdPties></TxDtls>"
        ),
    )


def test_unterkonto_mit_iban_aus_camt053(client: TestClient) -> None:
    giro = neues_konto(client)
    fremd = "DE75512108001245126199"
    daten = auszuege(
        (IBAN, "EUR", (zahlung("50.00", ZWEITE_IBAN), zahlung("7.00", fremd))),
        (ZWEITE_IBAN, "EUR", (zahlung("50.00", IBAN, ein=True),)),
    )
    plan = vorschau(client, daten)
    eigenes, neues = plan["konten"]
    assert (eigenes["konto_id"], eigenes["weg"]) == (giro, "bekannt")
    assert (neues["wahl"], neues["unter_id"], neues["name"]) == ("neu", giro, "Konto …3000")
    assert neues["in_datei"] == ZWEITE_IBAN
    # Die Gegen-IBAN gehört zu einem eigenen Konto: Das ist eine Umbuchung.
    assert plan["umbuchungen"] == 1
    lies_ein(client, daten)
    unter = namens(client, "Konto …3000")
    assert (unter["iban"], unter["hauptkonto_id"], unter["stand"]) == (ZWEITE_IBAN, giro, "50.00")
    uebersicht = monat(client, "2025-02-01")
    assert (uebersicht["einnahmen"], uebersicht["ausgaben"]) == ("0.00", "7.00")


def test_gegenseite_steht_schon_auf_dem_anderen_konto(client: TestClient) -> None:
    giro = neues_konto(client)
    sparen = neues_konto(client, name="Sparen", iban=ZWEITE_IBAN, art="sparen")
    lies_ein(client, auszuege((IBAN, "EUR", (zahlung("50.00", ZWEITE_IBAN),))))
    assert monat(client, "2025-02-01")["ausgaben"] == "50.00"
    danach = auszuege((ZWEITE_IBAN, "EUR", (zahlung("50.00", IBAN, ein=True, tag="2025-02-04"),)))
    assert vorschau(client, danach)["umbuchungen"] == 1
    lies_ein(client, danach)
    uebersicht = monat(client, "2025-02-01")
    assert (uebersicht["einnahmen"], uebersicht["ausgaben"]) == ("0.00", "0.00")
    assert (konto(client, giro)["stand"], konto(client, sparen)["stand"]) == ("950.00", "1050.00")


def test_gleiche_iban_mit_zwei_waehrungen(client: TestClient) -> None:
    daten = auszuege(
        (IBAN, "EUR", (zahlung("5.00", ZWEITE_IBAN),)),
        (IBAN, "USD", (zahlung("6.00", ZWEITE_IBAN),)),
    )
    lies_ein(client, daten)
    euro, dollar = namens(client, "Konto …2051"), namens(client, "Konto …2051 USD")
    assert (euro["iban"], dollar["iban"]) == (IBAN, IBAN)
    assert (dollar["hauptkonto_id"], dollar["waehrung"], dollar["stand"]) == (
        euro["id"],
        "USD",
        "-6.00",
    )
    plan = vorschau(client, daten)
    assert [(k["konto_id"], k["weg"]) for k in plan["konten"]] == [
        (euro["id"], "bekannt"),
        (dollar["id"], "bekannt"),
    ]


def test_csv_mit_spalte_fuer_das_konto(client: TestClient) -> None:
    profil = client.post(
        "/api/import/csv-profile", json=CSV_PROFIL | {"spalte_konto": "Eigenes Konto"}
    ).json()["id"]
    daten = (
        "Buchung;Betrag;Zweck;Name;IBAN;Eigenes Konto\n"
        f"03.02.2025;-1,00;a;b;;{IBAN}\n03.02.2025;-2,00;a;b;;4711\n"
    ).encode()
    giro = neues_konto(client)
    lies_ein(client, daten, profil_id=profil, konto_id=giro)
    assert konto(client, giro)["stand"] == "999.00"
    assert namens(client, "Konto …4711")["stand"] == "-2.00"


def test_datei_ohne_konto_und_ohne_wahl(client: TestClient) -> None:
    profil = client.post("/api/import/csv-profile", json=CSV_PROFIL).json()["id"]
    daten = b"Buchung;Betrag;Zweck;Name;IBAN\n03.02.2025;-1,00;a;b;\n"
    assert vorschau(client, daten, profil_id=profil)["konten"][0]["weg"] == "offen"
    ohne = client.post(f"{K}/auszuege", json=anfrage(daten, profil_id=profil))
    assert ohne.status_code == 422
    lies_ein(client, daten, {"nummer": 1, "wahl": "neu", "name": "Neu"}, profil_id=profil)
    assert namens(client, "Neu")["stand"] == "-1.00"
    assert client.post(f"{K}/auszuege", json=anfrage(daten)).status_code == 422  # ohne Profil


def test_erkennen(client: TestClient) -> None:
    for daten, format_ in (
        (Auszugsbau().zeile("1.00").daten(), "revolut"),
        (auszuege((IBAN, "EUR", (eintrag(),))), "camt053"),
        (b"a;b\n1;2\n", "csv"),
    ):
        antwort = client.post(f"{K}/auszuege/erkennen", json={"datei": b64encode(daten).decode()})
        assert (antwort.status_code, antwort.json()) == (200, {"format": format_})
        assert antwort.headers["cache-control"] == "no-store"


# --- Aus Excel (E-79) ---------------------------------------------------------------------------


IN_EXCEL = englisches_excel(
    {"Betrag", "Gebühr", "Kontostand"},
    {
        "Datum des Beginns": "%Y-%m-%d %H:%M:%S",
        "Datum des Abschlusses": "%Y-%m-%d %H:%M:%S",
    },
)


@pytest.mark.parametrize("nur_text", [True, False])
@pytest.mark.parametrize("excel_zuerst", [False, True])
def test_derselbe_auszug_als_csv_und_aus_excel(
    client: TestClient, *, nur_text: bool, excel_zuerst: bool
) -> None:
    bau = Auszugsbau(Giro="1000.00").sparen("5.00", "Müll & Töpfe").zeile("-1234.56")
    bau.zeile("0.00", "Gebühr", gebuehr="2.00").zeile("-1.00", waehrung="USD")
    csv = bau.daten()
    dateien = [csv, nicht_aufgeteilt(csv) if nur_text else aufgeteilt(csv, wandle=IN_EXCEL)]
    if excel_zuerst:
        dateien.reverse()
    assert vorschau(client, dateien[0]) == vorschau(client, dateien[1])
    lies_ein(client, dateien[0])
    vorher = konten(client), umsaetze(client)
    antwort = lies_ein(client, dateien[1])
    assert (antwort["neu"], {k["import_id"] for k in antwort["konten"]}) == (0, {None})
    assert (konten(client), umsaetze(client)) == vorher


def test_excel_mit_profil_und_mehreren_blaettern(client: TestClient) -> None:
    profil = client.post("/api/import/csv-profile", json=CSV_PROFIL).json()["id"]
    kopf = ["Buchung", "Betrag", "Name", "IBAN", "Zweck"]
    gut = [kopf, [Roh("45719", "dd/mm/yyyy"), Roh("-5.5"), "Muster", IBAN, "Miete"]]
    schlecht = [kopf, ["03.03.2025", "-5,50", "Muster", IBAN, Roh("4711")]]
    daten = mappe(Blatt([["Notiz"]], "Notiz"), Blatt(gut, "Umsätze"))
    erkannt = client.post(f"{K}/auszuege/erkennen", json={"datei": b64encode(daten).decode()})
    assert erkannt.json() == {"format": "csv"}
    lies_ein(client, daten, konto_id=(ziel := neues_konto(client)), profil_id=profil)
    [umsatz] = umsaetze(client)["umsaetze"]
    assert (umsatz["buchungstag"], umsatz["betrag"]) == ("2025-03-03", "-5.50")
    beide = mappe(Blatt(gut, "A"), Blatt(schlecht, "B"))
    grund = {"konto_id": ziel, "profil_id": profil}
    antwort = client.post(f"{K}/auszuege/vorschau", json=anfrage(beide, **grund))
    assert (antwort.status_code, "Wähle das Blatt" in antwort.json()["detail"]) == (422, True)
    antwort = client.post(f"{K}/auszuege/vorschau", json=anfrage(beide, **grund, blatt=2))
    assert antwort.json()["detail"].startswith("Zeile 2: Spalte „Zweck“: ")


def test_fuenfundzwanzigtausend_zeilen_aus_excel(client: TestClient) -> None:
    bau = Auszugsbau("2020-01-01")
    for i in range(HOECHSTENS_ZEILEN):
        bau.uhr += timedelta(minutes=61)
        bau.zeile(f"{i % 7 - 3}.50", f"Laden {i % 800}")
    daten = aufgeteilt(bau.daten(), wandle=IN_EXCEL)
    start = time.monotonic()
    plan = vorschau(client, daten)["konten"][0]["plan"]
    dauer = time.monotonic() - start
    logging.getLogger(__name__).info("Vorschau aus Excel: %.1f s", dauer)
    assert plan["neu"] == HOECHSTENS_ZEILEN
    assert dauer < 30


# --- Umbuchung, Umtausch, Umschichtung ----------------------------------------------------------


def test_mehrdeutige_umbuchung_bleibt_vorschlag(client: TestClient) -> None:
    bau = Auszugsbau(Giro="100.00")
    for name in ("Eins", "Eins"):
        bau.am("2025-03-03 09:00:00").sparen("5.00", name)
    assert vorschau(client, bau.daten())["umbuchungen"] == 0
    lies_ein(client, bau.daten())
    ids = [u["id"] for u in umsaetze(client)["umsaetze"] if u["betrag"] == "-5.00"]
    vorschlaege = client.get(f"{K}/umsaetze/{ids[0]}/vorschlaege").json()
    assert len(vorschlaege["umbuchungen"]) == 2


def test_umtausch_in_der_datei(umgebung: Umgebung, client: TestClient) -> None:
    bau = Auszugsbau(Giro="100.00")
    bau.zeile("-20.00", "Umtausch in USD", art="Umtausch", gebuehr="0.40")
    bau.am("2025-03-03 09:00:00").zeile("22.10", "Umtausch in USD", art="Umtausch", waehrung="USD")
    plan = vorschau(client, bau.daten())
    assert (plan["umtausche"], plan["konten"][0]["plan"]["gebuehren"]) == (1, 1)
    lies_ein(client, bau.daten())
    [zeile] = umsaetze(client, konto_id=namens(client, "Revolut Giro")["id"])["umsaetze"]
    umtausch = zeile["zuordnung"]["umtausch"]
    assert (umtausch["abgang"], umtausch["zugang"], umtausch["gebuehr"]) == (
        "-20.40",
        "22.10",
        "0.40",
    )
    assert haushaltssalden(umgebung)["konten.ausgaben"] == Decimal("0.40")


def test_umschichtung_fuer_mehrere_und_als_regel(umgebung: Umgebung, client: TestClient) -> None:
    bau = Auszugsbau(Giro="100.00").zeile("-10.00", "Auf Anlagekonto").zeile("-1.00")
    lies_ein(client, bau.zeile("3.00", "Vom Anlagekonto").daten())
    regel = {"kategorie_id": None, "suchtext": "Anlagekonto"}
    assert client.post(f"{K}/regeln", json=regel).status_code == 201
    anlage = umsaetze(client, suche="Anlagekonto")["umsaetze"]
    assert [u["vorschlag"] for u in anlage] == [{"kategorie_id": None, "name": None}] * 2
    antwort = client.post(f"{K}/regeln/anwendung", json={})
    assert antwort.json() == {"zugeordnet": 2}
    uebersicht = monat(client, "2025-03-01")
    assert (uebersicht["einnahmen"], uebersicht["ausgaben"]) == ("0.00", "1.00")
    assert namens(client, "Revolut Giro")["stand"] == "92.00"
    assert haushaltssalden(umgebung)["konten.umschichtung"] == Decimal(7)
    assert umsaetze(client, zugehoerigkeit="umschichtung")["anzahl"] == 2
    # Wieder lösen und von Hand für mehrere setzen.
    ids = [u["id"] for u in anlage]
    for umsatz_id in ids:
        assert client.delete(f"{K}/umsaetze/{umsatz_id}/zuordnung").status_code == 204
    assert monat(client, "2025-03-01")["ausgaben"] == "11.00"
    pfad = f"{K}/umsaetze/umschichtung"
    assert client.put(pfad, json={"umsatz_ids": ids}).status_code == 204
    assert monat(client, "2025-03-01")["ausgaben"] == "1.00"
    assert client.put(pfad, json={"umsatz_ids": ids}).status_code == 409


# --- Konten verwalten ---------------------------------------------------------------------------


def test_unterkonto_von_hand(client: TestClient) -> None:
    haupt = neues_konto(client, sichtbar=True)
    unter = neues_konto(client, name="Rücklage", iban=ZWEITE_IBAN, hauptkonto_id=haupt)
    topf = topf_anlegen(client, unter, "Auto")
    # Die Sichtbarkeit folgt dem Hauptkonto.
    assert [konto(client, k)["sichtbar"] for k in (unter, topf)] == [True, True]
    assert konto(client, haupt)["summe"]["betrag"] == "2000.00"
    # Ein Unterkonto kann nicht selbst Hauptkonto sein, ein Topf keinen Topf haben.
    tiefer = client.post(f"{K}/bankkonten", json=kontoangaben(hauptkonto_id=unter))
    assert tiefer.status_code == 409, tiefer.text
    im_topf = client.post(
        f"{K}/bankkonten",
        json=kontoangaben(
            hauptkonto_id=topf, topf=True, iban=None, bekannter_stand=None, bekannt_am=None
        ),
    )
    assert im_topf.status_code == 409


# --- Zwei Personen ------------------------------------------------------------------------------


@pytest.mark.parametrize("betriebsart", ["haushalt_gemeinsam", "haushalt_getrennt"])
def test_niemand_nutzt_konten_und_zuordnungen_der_anderen(
    umgebung: Umgebung, betriebsart: str
) -> None:
    client = umgebung.client
    zu_zweit(client, betriebsart)
    bau = Auszugsbau(Giro="100.00").sparen("5.00", "Urlaub").sparen("6.00", "Rad")
    daten = bau.entnehmen("1.00").daten()
    lies_ein(client, daten)
    giro, sparen = namens(client, "Revolut Giro"), namens(client, "Revolut Erspartes")
    angaben = {k: giro[k] for k in ("art", "name", "bekannter_stand", "bekannt_am")}
    antwort = client.put(f"{K}/bankkonten/{giro['id']}", json=angaben | {"sichtbar": True})
    assert antwort.status_code == 204, antwort.text
    ids = [u["id"] for u in umsaetze(client, konto_id=sparen["id"])["umsaetze"]]
    rad = namens(client, "Rad")["id"]

    als(client, GAST)
    # Das sichtbare Hauptkonto zeigt auch seine Unterkonten, ändern darf Jonas sie nicht.
    assert len(konten(client)) == 4
    assert not any(k["eigen"] for k in konten(client))
    versuche: list[tuple[str, str, Any]] = [
        ("post", f"bankkonten/{rad}/verschiebung", {"umsatz_ids": ids}),
        ("get", f"bankkonten/{sparen['id']}/aufteilung", None),
        ("post", f"bankkonten/{sparen['id']}/aufteilung", {"toepfe": []}),
        ("get", f"bankkonten/{sparen['id']}/verteilung", None),
        (
            "put",
            f"bankkonten/{sparen['id']}/verteilung",
            {"toepfe": [{"topf_id": rad, "stand": "1"}]},
        ),
        ("put", "umsaetze/umschichtung", {"umsatz_ids": ids}),
        ("post", "auszuege/vorschau", anfrage(daten, konto_id=giro["id"])),
        ("post", "auszuege", anfrage(daten, konto_id=giro["id"])),
    ]
    for methode, pfad, inhalt in versuche:
        antwort = client.request(methode, f"{K}/{pfad}", json=inhalt)
        assert antwort.status_code == 403, (pfad, antwort.text)
    # Dieselbe Datei legt für Jonas eigene Konten an; nichts verrät, dass Erika sie schon hat.
    plan = vorschau(client, daten)
    assert [(k["wahl"], k["plan"]["bekannt"]) for k in plan["konten"]] == [("neu", 0), ("neu", 0)]
    gewaehlt = {"nummer": 1, "wahl": "vorhanden", "konto_id": giro["id"]}
    antwort = client.post(f"{K}/auszuege", json=anfrage(daten, gewaehlt))
    assert antwort.status_code == 404
    antwort = client.post(f"{K}/auszuege", json=anfrage(daten))
    assert antwort.status_code == 201, antwort.text
    assert sum(k["eigen"] for k in konten(client)) == 4

    als(client, ANMELDENAME)
    assert (len(konten(client)), konto(client, giro["id"])["stand"]) == (4, giro["stand"])


def test_nicht_angemeldet(client: TestClient) -> None:
    client.cookies.clear()
    daten = Auszugsbau().zeile("1.00").daten()
    for pfad in ("auszuege/erkennen", "auszuege/vorschau", "auszuege"):
        assert client.post(f"{K}/{pfad}", json=anfrage(daten)).status_code in (401, 403)


def test_gemischte_datei_in_beliebiger_reihenfolge(client: TestClient) -> None:
    """Neueste oben, wie andere Banken es tun: Das Ergebnis ist dasselbe."""
    bau = Auszugsbau(Giro="100.00").sparen("50.00", "A").sparen("20.00", "B").entnehmen("30.00")
    lies_ein(client, als_datei(bau.zeilen[::-1]))
    assert toepfe(client, namens(client, "Revolut Erspartes")["id"]) == {"A": "20.00", "B": "20.00"}
    assert namens(client, f"Revolut {GIRO}")["stand"] == "60.00"
