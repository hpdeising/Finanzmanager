# SPDX-License-Identifier: AGPL-3.0-or-later
"""Bekannter Kontostand als fester Punkt, Vorschau und Abgleich über die Schnittstelle (Fachkonzept
Kap. 5.8, 8, 12; E-76). Alle Namen und Beträge sind erfunden.
"""

from collections.abc import Iterator
from datetime import date, timedelta
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import Engine, func, select

from app.kern.ledger import Buchung
from app.kern.zeit import datum_text, heute, monate_spaeter
from tests.anmeldung import richte_ein
from tests.api.test_konten_api import (
    CSV_PROFIL,
    HEUTE_IST,
    K,
    haushaltssalden,
    importiere,
    konto,
    kontoangaben,
    neuer_umsatz,
    neues_konto,
    offene_umgebung,
    umsaetze,
)
from tests.api.test_rechte_api import GAST, als, zu_zweit
from tests.api.test_schluesselwechsel_api import Umgebung
from tests.kern.import_.test_camt053 import auszug, eintrag, saldo

HEUTE = heute()
KOPF = "Buchung;Name;IBAN;Zweck;Betrag;Saldo"


@pytest.fixture
def umgebung(app_engine: Engine, tmp_path: Path) -> Iterator[Umgebung]:
    with offene_umgebung(app_engine, tmp_path) as offen:
        yield offen


@pytest.fixture
def client(umgebung: Umgebung) -> TestClient:
    richte_ein(umgebung.client)
    return umgebung.client


def vor(tage: int) -> date:
    return HEUTE - timedelta(days=tage)


def konto_mit_stand_heute(client: TestClient, stand: str = "1000.00", **werte: object) -> str:
    return neues_konto(client, bekannter_stand=stand, bekannt_am=HEUTE.isoformat(), **werte)


def camt(*zeilen: tuple[date, str, str], schluss: tuple[date, str] | None = None) -> bytes:
    """Auszug aus (Tag, Betrag, Zweck); ein negativer Betrag ist ein Ausgang."""

    def richtung(betrag: str, **werte: Any) -> dict[str, Any]:
        soll = betrag.startswith("-")
        return {"betrag": betrag.lstrip("-"), "ind": "DBIT" if soll else "CRDT", **werte}

    return auszug(
        *(
            [saldo(**richtung(schluss[1], tag=schluss[0].isoformat()))]
            if schluss is not None
            else []
        ),
        *(
            eintrag(
                **richtung(
                    betrag,
                    buchung=tag.isoformat(),
                    valuta=None,
                    details=f"<TxDtls><RmtInf><Ustrd>{zweck}</Ustrd></RmtInf></TxDtls>",
                )
            )
            for tag, betrag, zweck in zeilen
        ),
    )


def vorschau(client: TestClient, konto_id: str, daten: bytes, **parameter: str) -> Any:
    antwort = client.post(
        f"{K}/bankkonten/{konto_id}/importe/vorschau",
        params={"dateiformat": "camt053", **parameter},
        content=daten,
        headers={"content-type": "application/octet-stream"},
    )
    assert antwort.status_code == 200, antwort.text
    return antwort.json()


def lies_ein(client: TestClient, konto_id: str, daten: bytes, **parameter: str) -> str:
    """Einlesen und prüfen, dass die Vorschau genau das Ergebnis genannt hat."""
    plan = vorschau(client, konto_id, daten, **parameter)
    antwort = importiere(client, konto_id, daten, **parameter)
    assert antwort.status_code == 201, antwort.text
    assert lagebild(client, konto_id) == plan["nachher"]
    return antwort.json()["id"]


def lagebild(client: TestClient, konto_id: str) -> dict[str, str]:
    k = konto(client, konto_id)
    return {
        "anfang_am": k["anfang_am"],
        "anfangsbestand": k["anfangsbestand"],
        "stand_heute": k["stand"],
    }


def erwartet(anfang_am: date, anfangsbestand: str, stand_heute: str) -> dict[str, str]:
    return {
        "anfang_am": anfang_am.isoformat(),
        "anfangsbestand": anfangsbestand,
        "stand_heute": stand_heute,
    }


def eroeffnungen(umgebung: Umgebung) -> int:
    with umgebung.fabrik() as session:
        return (
            session.scalar(
                select(func.count()).select_from(Buchung).where(Buchung.art == "konten.eroeffnung")
            )
            or 0
        )


def csv_profil(client: TestClient) -> str:
    antwort = client.post("/api/import/csv-profile", json={**CSV_PROFIL, "spalte_saldo": "Saldo"})
    assert antwort.status_code == 201, antwort.text
    return antwort.json()["id"]


def csv(*zeilen: tuple[date, str, str, str]) -> bytes:
    """Datei aus (Tag, Zweck, Betrag, Saldo)."""
    return "\n".join([KOPF, *(f"{t:%d.%m.%Y};;;{z};{b};{s}" for t, z, b, s in zeilen)]).encode()


# --- Ältere Umsätze ---------------------------------------------------------------------------


def test_stand_heute_und_danach_zwoelf_monate_alte_umsaetze(
    umgebung: Umgebung, client: TestClient
) -> None:
    konto_id = konto_mit_stand_heute(client)
    assert lagebild(client, konto_id) == erwartet(HEUTE, "1000.00", "1000.00")
    monate = [(vor(30 * n + 1), "2000.00", f"Gehalt {n}") for n in range(12)]
    mieten = [(vor(30 * n + 3), "-1950.00", f"Miete {n}") for n in range(12)]
    daten = camt(*monate, *mieten)
    plan = vorschau(client, konto_id, daten)
    assert (plan["zeilen"], plan["von"], plan["bis"]) == (
        24,
        vor(333).isoformat(),
        vor(1).isoformat(),
    )
    assert plan["vorher"] == erwartet(HEUTE, "1000.00", "1000.00")
    # 1000 - 12 mal (2000 - 1950) = 400
    assert plan["nachher"] == erwartet(vor(333), "400.00", "1000.00")
    # Die Vorschau speichert nichts.
    assert umsaetze(client)["anzahl"] == 0
    lies_ein(client, konto_id, daten)
    assert konto(client, konto_id)["bekannter_stand"] == "1000.00"
    # Genau eine neue Eröffnung für 24 Umsätze.
    assert eroeffnungen(umgebung) == 2
    assert haushaltssalden(umgebung) == {
        "konten.bankkonto": 1000,
        "konten.eroeffnung": -400,
        "konten.einnahmen": -24000,
        "konten.ausgaben": 23400,
    }


def test_zweiter_noch_aelterer_auszug_und_ueberlappung(client: TestClient) -> None:
    konto_id = konto_mit_stand_heute(client)
    juli, juni, mai = (vor(100), "-10.00", "a"), (vor(130), "-20.00", "b"), (vor(160), "50.00", "c")
    lies_ein(client, konto_id, camt(juli, juni))
    assert lagebild(client, konto_id) == erwartet(vor(130), "1030.00", "1000.00")
    lauf = lies_ein(client, konto_id, camt(juni, mai))
    # Die doppelte Zeile zählt nicht: 1000 + 10 + 20 - 50
    assert lagebild(client, konto_id) == erwartet(vor(160), "980.00", "1000.00")
    bestaetigt = client.post(f"{K}/importe/{lauf}/dubletten", json={"anzahl": 1})
    assert bestaetigt.status_code == 204
    assert lagebild(client, konto_id) == erwartet(vor(160), "980.00", "1000.00")


def test_dublette_zaehlt_im_anfangsbestand_erst_als_eigener_umsatz(client: TestClient) -> None:
    konto_id = konto_mit_stand_heute(client)
    zeile = (vor(40), "-20.00", "Abo")
    lies_ein(client, konto_id, camt(zeile, zeile))
    assert konto(client, konto_id)["anfangsbestand"] == "1020.00"
    [offen] = umsaetze(client, staende=["moegliche_dublette"])["umsaetze"]
    pfad = f"{K}/umsaetze/{offen['id']}/dublette"
    assert client.post(pfad, json={"ist_dublette": False}).status_code == 204
    assert lagebild(client, konto_id) == erwartet(vor(40), "1040.00", "1000.00")


def test_von_hand_storno_und_korrektur(client: TestClient) -> None:
    konto_id = konto_mit_stand_heute(client)
    alt = neuer_umsatz(client, konto_id, "-70.00", buchungstag=vor(400).isoformat())
    assert lagebild(client, konto_id) == erwartet(vor(400), "1070.00", "1000.00")
    neu = client.post(
        f"{K}/umsaetze/{alt}/korrektur",
        json={"buchungstag": vor(300).isoformat(), "betrag": "-7.00"},
    )
    assert neu.status_code == 201
    assert lagebild(client, konto_id) == erwartet(vor(300), "1007.00", "1000.00")
    assert client.post(f"{K}/umsaetze/{neu.json()['id']}/storno").status_code == 204
    assert lagebild(client, konto_id) == erwartet(HEUTE, "1000.00", "1000.00")


def test_import_zuruecknehmen(umgebung: Umgebung, client: TestClient) -> None:
    konto_id = konto_mit_stand_heute(client)
    lauf = lies_ein(client, konto_id, camt((vor(9), "-1.00", "a"), (vor(8), "-2.00", "b")))
    assert client.post(f"{K}/importe/{lauf}/storno").status_code == 204
    assert lagebild(client, konto_id) == erwartet(HEUTE, "1000.00", "1000.00")
    assert eroeffnungen(umgebung) == 3


def test_kreditkarte_und_ueberzogenes_konto(client: TestClient) -> None:
    karte = konto_mit_stand_heute(client, "-250.00", art="kreditkarte", iban=None)
    lies_ein(client, karte, camt((vor(20), "-300.00", "Reise"), (vor(5), "100.00", "Ausgleich")))
    # -250 - (-300 + 100) = -50: So viel war vorher offen.
    assert lagebild(client, karte) == erwartet(vor(20), "-50.00", "-250.00")
    giro = konto_mit_stand_heute(client, "-80.00")
    lies_ein(client, giro, camt((vor(20), "-300.00", "Kaution")))
    assert lagebild(client, giro) == erwartet(vor(20), "220.00", "-80.00")


def test_umsaetze_nach_dem_stand_veraendern_ihn(client: TestClient) -> None:
    konto_id = neues_konto(client, bekannter_stand="500.00", bekannt_am=vor(10).isoformat())
    lies_ein(client, konto_id, camt((vor(12), "-30.00", "davor"), (vor(2), "-5.00", "danach")))
    assert lagebild(client, konto_id) == erwartet(vor(12), "530.00", "495.00")


def test_konto_ohne_bekannten_stand(umgebung: Umgebung, client: TestClient) -> None:
    konto_id = neues_konto(client, bekannter_stand=None, bekannt_am=None)
    assert lagebild(client, konto_id) == erwartet(HEUTE, "0.00", "0.00")
    lies_ein(client, konto_id, camt((vor(30), "80.00", "a"), (vor(60), "-30.00", "b")))
    assert lagebild(client, konto_id) == erwartet(vor(60), "0.00", "50.00")
    assert eroeffnungen(umgebung) == 0
    # Danach lässt sich jederzeit ein Stand angeben.
    pfad = f"{K}/bankkonten/{konto_id}"
    angaben = kontoangaben(bekannter_stand="75.00", bekannt_am=vor(1).isoformat())
    assert client.put(pfad, json=angaben).status_code == 204
    assert lagebild(client, konto_id) == erwartet(vor(60), "25.00", "75.00")


def test_neuerer_stand_und_schliessen(client: TestClient) -> None:
    konto_id = neues_konto(client)
    neuer_umsatz(client, konto_id, "-10.00")
    pfad = f"{K}/bankkonten/{konto_id}"
    neuer = kontoangaben(bekannter_stand="700.00", bekannt_am=vor(1).isoformat())
    assert client.put(pfad, json=neuer).status_code == 204
    assert lagebild(client, konto_id) == erwartet(date(2025, 2, 3), "710.00", "700.00")
    # Schließen geht auch zu einem Tag vor dem bekannten Stand, nur nicht vor einem Umsatz.
    frueh = client.put(pfad, json={**neuer, "geschlossen_am": "2025-02-02"})
    assert frueh.status_code == 409
    assert client.put(pfad, json={**neuer, "geschlossen_am": "2025-03-01"}).status_code == 204
    assert konto(client, konto_id)["stand"] == "700.00"
    leer = neues_konto(client, bekannt_am=vor(1).isoformat())
    zu = kontoangaben(bekannt_am=vor(1).isoformat(), geschlossen_am=vor(9).isoformat())
    assert client.put(f"{K}/bankkonten/{leer}", json=zu).status_code == 204
    assert lagebild(client, leer) == erwartet(vor(9), "1000.00", "1000.00")
    del zu["geschlossen_am"]
    assert client.put(f"{K}/bankkonten/{leer}", json=zu).status_code == 204
    assert lagebild(client, leer) == erwartet(vor(1), "1000.00", "1000.00")


# --- Tag des bekannten Stands -----------------------------------------------------------------


@pytest.mark.parametrize(
    ("enthalten", "ergebnis"),
    [("true", ("1025.00", "1000.00")), ("false", ("1000.00", "975.00"))],
)
def test_frage_zum_tag_des_stands_im_auszug(
    client: TestClient, enthalten: str, ergebnis: tuple[str, str]
) -> None:
    konto_id = konto_mit_stand_heute(client)
    daten = camt((HEUTE, "-20.00", "a"), (HEUTE, "-5.00", "b"))
    plan = vorschau(client, konto_id, daten)
    assert plan["frage"] == {
        "tag": HEUTE.isoformat(),
        "umsaetze": 2,
        "enthalten": 2,
        "antwort": "offen",
    }
    ohne = importiere(client, konto_id, daten)
    assert ohne.status_code == 422
    assert f"gilt für den {datum_text(HEUTE)}. Gib an, ob" in ohne.json()["detail"]
    lies_ein(client, konto_id, daten, im_stand_enthalten=enthalten)
    assert lagebild(client, konto_id) == erwartet(HEUTE, *ergebnis)
    # Dieselbe Datei noch einmal: Alles gleicht schon erfassten Umsätzen, gefragt wird nicht.
    assert vorschau(client, konto_id, daten)["frage"] is None
    lies_ein(client, konto_id, daten)
    assert lagebild(client, konto_id) == erwartet(HEUTE, *ergebnis)


def test_frage_zum_tag_des_stands_von_hand(client: TestClient) -> None:
    konto_id = konto_mit_stand_heute(client)
    pfad = f"{K}/bankkonten/{konto_id}/umsaetze"
    neu = {"buchungstag": HEUTE.isoformat(), "betrag": "-20.00"}
    assert client.post(pfad, json=neu).status_code == 422
    antwort = client.post(pfad, json={**neu, "im_stand_enthalten": False})
    assert antwort.status_code == 201
    assert lagebild(client, konto_id) == erwartet(HEUTE, "1000.00", "980.00")
    # Eine Korrektur am selben Tag behält die Antwort.
    korrektur = client.post(
        f"{K}/umsaetze/{antwort.json()['id']}/korrektur", json={**neu, "betrag": "-30.00"}
    )
    assert korrektur.status_code == 201, korrektur.text
    assert lagebild(client, konto_id) == erwartet(HEUTE, "1000.00", "970.00")
    # Mit einem neuen Stand ist alles Erfasste darin enthalten.
    stand = kontoangaben(bekannter_stand="950.00", bekannt_am=HEUTE.isoformat())
    assert client.put(f"{K}/bankkonten/{konto_id}", json=stand).status_code == 204
    assert lagebild(client, konto_id) == erwartet(HEUTE, "980.00", "950.00")


def test_stand_eines_vergangenen_tages_fragt_nicht(client: TestClient) -> None:
    konto_id = neues_konto(client, bekannt_am=vor(3).isoformat())
    neuer_umsatz(client, konto_id, "-20.00", buchungstag=vor(3).isoformat())
    assert lagebild(client, konto_id) == erwartet(vor(3), "1020.00", "1000.00")


@pytest.mark.parametrize(
    ("schluss", "enthalten", "ergebnis"),
    [("1000.00", 1, ("1020.00", "1000.00")), ("980.00", 0, ("1000.00", "980.00"))],
)
def test_schlusssaldo_beantwortet_die_frage(
    client: TestClient, schluss: str, enthalten: int, ergebnis: tuple[str, str]
) -> None:
    konto_id = konto_mit_stand_heute(client)
    daten = camt((HEUTE, "-20.00", "a"), schluss=(HEUTE, schluss))
    plan = vorschau(client, konto_id, daten)
    assert (plan["frage"]["antwort"], plan["frage"]["enthalten"]) == ("datei", enthalten)
    assert plan["abweichung"] is None
    lies_ein(client, konto_id, daten)
    assert lagebild(client, konto_id) == erwartet(HEUTE, *ergebnis)


def test_saldo_je_umsatz_findet_die_stelle_im_tag(client: TestClient) -> None:
    """Der Stand 1000 lag zwischen dem zweiten und dritten Umsatz des Tages."""
    konto_id, profil = konto_mit_stand_heute(client), csv_profil(client)
    zeilen = [
        (vor(1), "Gestern", "10,00", "1.050,00"),
        (HEUTE, "Eins", "-30,00", "1.020,00"),
        (HEUTE, "Zwei", "-20,00", "1.000,00"),
        (HEUTE, "Drei", "-5,00", "995,00"),
    ]
    for daten in (csv(*zeilen), csv(*zeilen[::-1])):
        plan = vorschau(client, konto_id, daten, dateiformat="csv", profil_id=profil)
        assert plan["frage"] == {
            "tag": HEUTE.isoformat(),
            "umsaetze": 3,
            "enthalten": 2,
            "antwort": "datei",
        }
        assert plan["nachher"] == erwartet(vor(1), "1040.00", "995.00")
        assert plan["abweichung"] is None
    lies_ein(client, konto_id, csv(*zeilen[::-1]), dateiformat="csv", profil_id=profil)


# --- Abgleich mit der Datei -------------------------------------------------------------------


def test_abweichung_nennt_den_ersten_tag_und_aendert_nichts(client: TestClient) -> None:
    konto_id, profil = konto_mit_stand_heute(client), csv_profil(client)
    neuer_umsatz(client, konto_id, "-15.00", buchungstag=vor(4).isoformat())
    daten = csv(
        (vor(6), "Eins", "-10,00", "1.015,00"),
        (vor(5), "Zwei", "5,00", "1.020,00"),
        (vor(2), "Drei", "-7,00", "1.013,00"),
    )
    plan = vorschau(client, konto_id, daten, dateiformat="csv", profil_id=profil)
    # Bis vor 5 Tagen: 1000 + 7 + 15 = 1022, laut Datei 1020.
    assert plan["abweichung"] == {
        "tag": vor(6).isoformat(),
        "laut_datei": "1015.00",
        "berechnet": "1017.00",
        "differenz": "-2.00",
    }
    lauf = lies_ein(client, konto_id, daten, dateiformat="csv", profil_id=profil)
    k = konto(client, konto_id)
    assert (k["stand"], k["bekannter_stand"], k["bekannt_am"]) == (
        "1000.00",
        "1000.00",
        HEUTE.isoformat(),
    )
    # Später übernehmen: 1013 am Ende von vor 2 Tagen.
    assert client.post(f"{K}/importe/{lauf}/stand").status_code == 204
    k = konto(client, konto_id)
    assert (k["stand"], k["bekannter_stand"], k["bekannt_am"]) == (
        "1013.00",
        "1013.00",
        vor(2).isoformat(),
    )
    [importdaten] = client.get(f"{K}/bankkonten/{konto_id}/importe").json()
    assert importdaten["schlusssaldo"] == importdaten["berechnet"] == "1013.00"


def test_stand_beim_einlesen_uebernehmen(client: TestClient) -> None:
    konto_id = neues_konto(client, bekannter_stand=None, bekannt_am=None)
    daten = camt((vor(9), "-20.00", "a"), (vor(7), "5.00", "b"), schluss=(vor(7), "310.00"))
    ohne = vorschau(client, konto_id, daten)
    assert ohne["abweichung"]["differenz"] == "325.00"
    mit = vorschau(client, konto_id, daten, stand_uebernehmen="true")
    assert (mit["abweichung"], mit["frage"]) == (None, None)
    lies_ein(client, konto_id, daten, stand_uebernehmen="true")
    assert lagebild(client, konto_id) == erwartet(vor(9), "325.00", "310.00")
    assert konto(client, konto_id)["bekannt_am"] == vor(7).isoformat()


def test_ohne_brauchbaren_saldo(client: TestClient) -> None:
    konto_id, profil = konto_mit_stand_heute(client), csv_profil(client)
    daten = csv((vor(6), "Eins", "-10,00", "1.015,00"), (vor(5), "Zwei", "5,00", "77,00"))
    plan = vorschau(client, konto_id, daten, dateiformat="csv", profil_id=profil)
    assert (plan["schlusssaldo"], plan["abweichung"]) == (None, None)
    assert "Umsatz Nr. 2" in plan["saldo_hinweis"]
    wahl = {"dateiformat": "csv", "profil_id": profil}
    antwort = importiere(client, konto_id, daten, stand_uebernehmen="true", **wahl)
    assert antwort.status_code == 422
    lauf = lies_ein(client, konto_id, daten, **wahl)
    assert client.post(f"{K}/importe/{lauf}/stand").status_code == 409


# --- Andere Module und andere Personen --------------------------------------------------------


def test_lage_und_geldbestaende_nennen_ein_konto_ohne_stand(client: TestClient) -> None:
    neues_konto(client)
    neues_konto(client, name="Neu", bekannter_stand=None, bekannt_am=None)
    [zeile] = client.get("/api/vermoegen").json()["zeilen"]
    assert (zeile["betrag"], zeile["hinweis"]) == (
        "1000.00",
        "bei 1 Konto fehlt der Kontostand",
    )


def test_aeltere_umsaetze_zaehlen_in_keinem_bereich_doppelt(
    umgebung: Umgebung, client: TestClient
) -> None:
    """Vermögen, Vorschau, Monat, Regelzahlungen und Umbuchungen mit verschobenem Beginn."""

    def bestaende() -> list[str]:
        alle = client.get("/api/liquiditaet/einstellung").json()["geldbestaende"]
        return sorted(b["betrag"] for b in alle)

    giro = konto_mit_stand_heute(client)
    sparen = konto_mit_stand_heute(client, "500.00", name="Sparen", art="sparen")
    [zeile] = client.get("/api/vermoegen").json()["zeilen"]
    assert (zeile["betrag"], bestaende()) == ("1500.00", ["1000.00", "500.00"])

    tage = [monate_spaeter(HEUTE, -n) for n in (3, 2, 1)]
    for tag in tage:
        neuer_umsatz(
            client, giro, "-650.00", gegenueber="Hausverwaltung", buchungstag=tag.isoformat()
        )
    lies_ein(client, giro, camt((tage[1], "-200.00", "Umbuchung")))
    lies_ein(client, sparen, camt((tage[1], "200.00", "Umbuchung")))
    ab, zu = (
        next(u["id"] for u in umsaetze(client)["umsaetze"] if u["betrag"] == betrag)
        for betrag in ("-200.00", "200.00")
    )
    antwort = client.post(f"{K}/umsaetze/{ab}/umbuchung", json={"gegenumsatz_id": zu})
    assert antwort.status_code == 204, antwort.text

    # Die Stände von heute bleiben; nur die Anfangsbestände haben sich verschoben.
    assert lagebild(client, giro) == erwartet(tage[0], "3150.00", "1000.00")
    assert lagebild(client, sparen) == erwartet(tage[1], "300.00", "500.00")
    [zeile] = client.get("/api/vermoegen").json()["zeilen"]
    assert (zeile["betrag"], bestaende()) == ("1500.00", ["1000.00", "500.00"])
    # Der Anfangsbestand ist keine Einnahme, die Umbuchung weder Einnahme noch Ausgabe.
    for tag in tage:
        monat = client.get(f"{K}/monat", params={"stichtag": tag.isoformat()}).json()
        assert (monat["einnahmen"], monat["ausgaben"]) == ("0.00", "650.00")
    salden = haushaltssalden(umgebung)
    assert (salden["konten.umbuchung"], salden["konten.ausgaben"]) == (0, 3 * 650)
    [vorschlag] = client.get("/api/liquiditaet/posten/vorschlaege").json()
    assert (vorschlag["bezeichnung"], vorschlag["betrag"]) == ("Hausverwaltung", "650.00")


@pytest.mark.parametrize("betriebsart", ["haushalt_gemeinsam", "haushalt_getrennt"])
def test_nur_der_eigentuemer(umgebung: Umgebung, betriebsart: str) -> None:
    client = umgebung.client
    zu_zweit(client, betriebsart)
    konto_id = konto_mit_stand_heute(client, sichtbar=True)
    daten = camt((vor(3), "-1.00", "a"), schluss=(vor(3), "5.00"))
    lauf = lies_ein(client, konto_id, daten)
    als(client, GAST)
    for pfad, inhalt in (
        (f"{K}/bankkonten/{konto_id}/importe/vorschau", daten),
        (f"{K}/importe/{lauf}/stand", b""),
    ):
        antwort = client.post(
            pfad,
            params={"dateiformat": "camt053"},
            headers={"content-type": "application/octet-stream"},
            content=inhalt,
        )
        assert antwort.status_code == 403, antwort.text


def test_zukunft_nennt_heute(client: TestClient) -> None:
    konto_id = neues_konto(client)
    antwort = client.post(
        f"{K}/bankkonten/{konto_id}/umsaetze",
        json={"buchungstag": (HEUTE + timedelta(days=1)).isoformat(), "betrag": "1.00"},
    )
    assert antwort.json()["detail"] == (
        f"Der Buchungstag darf nicht in der Zukunft liegen. {HEUTE_IST}"
    )
