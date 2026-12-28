# SPDX-License-Identifier: AGPL-3.0-or-later
"""Umsätze mit Zahlungen auf Akten verknüpfen und Umbuchungen (Fachkonzept Kap. 4.2, 4.3, 8;
E-68, E-72).

Alle Namen, IBANs und Beträge sind erfunden.
"""

import uuid
from collections.abc import Iterator
from decimal import Decimal
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import Engine, select

from app.kern.ledger import Buchung
from app.module.konten.db import UmsatzVerknuepfung
from tests.anmeldung import ANMELDENAME, richte_ein
from tests.api.test_austausch_api import IBAN, V, neue_akte, zahle
from tests.api.test_kategorien_api import kategorien, monat, neue_regel, setze, umsatz
from tests.api.test_konten_api import (
    K,
    haushaltssalden,
    importiere,
    importiert,
    konto,
    neuer_umsatz,
    neues_konto,
    offene_umgebung,
    umsaetze,
)
from tests.api.test_rechte_api import GAST, als, gib_frei, zu_zweit
from tests.api.test_schluesselwechsel_api import Umgebung
from tests.kern.import_.test_camt053 import auszug, eintrag

QUELLE = "verbindlichkeiten.akte"
RATE = {"gegenueber": "Muster Inkasso", "gegen_iban": IBAN, "verwendungszweck": "AZ 778899 Rate"}


@pytest.fixture
def umgebung(app_engine: Engine, tmp_path: Path) -> Iterator[Umgebung]:
    with offene_umgebung(app_engine, tmp_path) as offen:
        yield offen


@pytest.fixture
def client(umgebung: Umgebung) -> TestClient:
    richte_ein(umgebung.client)
    return umgebung.client


def vorschlaege(client: TestClient, umsatz_id: str) -> Any:
    antwort = client.get(f"{K}/umsaetze/{umsatz_id}/vorschlaege")
    assert antwort.status_code == 200, antwort.text
    return antwort.json()


def offene(client: TestClient) -> list[Any]:
    antwort = client.get(f"{K}/vorschlaege")
    assert antwort.status_code == 200, antwort.text
    return antwort.json()


def verknuepfe(
    client: TestClient, umsatz_id: str, *teile: tuple[str, str, str | None], quelle: str = QUELLE
) -> Any:
    eingabe = [{"ziel": z, "betrag": b, "buchung_id": id_} for z, b, id_ in teile]
    return client.post(
        f"{K}/umsaetze/{umsatz_id}/verknuepfung", json={"quelle": quelle, "teile": eingabe}
    )


def verbinde(client: TestClient, eins: str, zwei: str) -> Any:
    return client.post(f"{K}/umsaetze/{eins}/umbuchung", json={"gegenumsatz_id": zwei})


def loese(client: TestClient, umsatz_id: str) -> int:
    return client.delete(f"{K}/umsaetze/{umsatz_id}/zuordnung").status_code


def zahlungen(client: TestClient, akte_id: str) -> list[tuple[str, str]]:
    ereignisse = client.get(f"{V}/akten/{akte_id}").json()["ereignisse"]
    return [(e["datum"], e["betrag"]) for e in ereignisse if e["typ"] == "zahlung"]


def restschuld(client: TestClient) -> str:
    zeilen = client.get("/api/vermoegen").json()["zeilen"]
    return next(z["betrag"] for z in zeilen if z["kennung"] == "verbindlichkeiten.restschuld")


# --- Zahlungen auf Akten ----------------------------------------------------------------------


def test_neue_zahlung_auf_eine_akte(umgebung: Umgebung, client: TestClient) -> None:
    akte_id = neue_akte(client)
    ziel = neuer_umsatz(client, neues_konto(client), "-50.00", **RATE)
    assert haushaltssalden(umgebung)["konten.ausgaben"] == Decimal(50)
    [vorschlag] = vorschlaege(client, ziel)["zahlungen"]
    assert (vorschlag["ziel"], vorschlag["empfohlen"], vorschlag["buchung_id"]) == (
        akte_id,
        True,
        None,
    )
    assert [v["umsatz"]["id"] for v in offene(client)] == [ziel]
    assert verknuepfe(client, ziel, (akte_id, "50.00", None)).status_code == 204
    assert zahlungen(client, akte_id) == [("2025-02-03", "50.00")]
    salden = haushaltssalden(umgebung)
    # Beide Buchungen gleichen sich auf „Externe Mittel“ aus; eine Ausgabe gibt es nicht mehr.
    assert (salden["kern.externe_mittel"], salden["konten.ausgaben"]) == (0, 0)
    assert salden["konten.bankkonto"] == Decimal(950)
    assert umsatz(client, ziel)["zuordnung"] == {
        "art": "verknuepft",
        "verknuepft": [
            {
                "quelle": QUELLE,
                "quelle_name": "Zahlung auf eine Akte",
                "ziel": "Muster Inkasso, AZ-778899",
                "storniert": False,
            }
        ],
        "euro_betrag": None,
        "ist_umtausch": False,
        "umtausch": None,
        "wieder_umschichtung": False,
        "gegenumsatz_id": None,
        "gegenkonto_id": None,
    }
    assert offene(client) == []


def test_vorhandene_zahlung_wird_nur_verknuepft(umgebung: Umgebung, client: TestClient) -> None:
    akte_id = neue_akte(client)
    zahle(client, akte_id, "2025-02-01", "50.00")
    schuld = restschuld(client)
    ziel = neuer_umsatz(client, neues_konto(client), "-50.00", **RATE)
    vorschlag = next(v for v in vorschlaege(client, ziel)["zahlungen"] if v["empfohlen"])
    assert vorschlag["buchung_id"] is not None
    antwort = verknuepfe(client, ziel, (akte_id, "50.00", vorschlag["buchung_id"]))
    assert antwort.status_code == 204, antwort.text
    assert zahlungen(client, akte_id) == [("2025-02-01", "50.00")]
    assert restschuld(client) == schuld
    assert haushaltssalden(umgebung)["kern.externe_mittel"] == 0
    # Dieselbe Zahlung gehört zu keinem zweiten Umsatz und wird auch nicht mehr vorgeschlagen.
    zweiter = neuer_umsatz(client, neues_konto(client), "-50.00", **RATE)
    assert all(v["buchung_id"] is None for v in vorschlaege(client, zweiter)["zahlungen"])
    doppelt = verknuepfe(client, zweiter, (akte_id, "50.00", vorschlag["buchung_id"]))
    assert doppelt.status_code == 409


def test_ein_umsatz_fuer_zwei_akten(umgebung: Umgebung, client: TestClient) -> None:
    eins, zwei = neue_akte(client), neue_akte(client, "Beispiel GmbH", "B-1")
    ziel = neuer_umsatz(client, neues_konto(client), "-50.00")
    zu_wenig = verknuepfe(client, ziel, (eins, "20.00", None), (zwei, "29.99", None))
    assert zu_wenig.status_code == 422
    assert zahlungen(client, eins) == zahlungen(client, zwei) == []
    assert umsatz(client, ziel)["zuordnung"] is None
    gut = verknuepfe(client, ziel, (eins, "20.00", None), (zwei, "30.00", None))
    assert gut.status_code == 204, gut.text
    assert len(umsatz(client, ziel)["zuordnung"]["verknuepft"]) == 2
    assert haushaltssalden(umgebung)["kern.externe_mittel"] == 0


def test_loesen_macht_wieder_eine_ausgabe(umgebung: Umgebung, client: TestClient) -> None:
    akte_id = neue_akte(client)
    ziel = neuer_umsatz(client, neues_konto(client), "-50.00")
    assert loese(client, ziel) == 409
    verknuepfe(client, ziel, (akte_id, "50.00", None))
    assert loese(client, ziel) == 204
    assert umsatz(client, ziel)["zuordnung"] is None
    assert zahlungen(client, akte_id) == [("2025-02-03", "50.00")]  # die Zahlung bleibt
    assert haushaltssalden(umgebung)["konten.ausgaben"] == Decimal(50)


def test_kategorie_und_verknuepfung_schliessen_sich_aus(client: TestClient) -> None:
    akte_id = neue_akte(client)
    konto_id = neues_konto(client)
    ziel = neuer_umsatz(client, konto_id, "-50.00", **RATE)
    wohnen = kategorien(client)["Wohnen"]["id"]
    setze(client, ziel, (wohnen, "-50.00"))
    assert verknuepfe(client, ziel, (akte_id, "50.00", None)).status_code == 204
    neue_regel(client, wohnen, "rate")
    daten = umsatz(client, ziel)
    assert (daten["kategorien"], daten["vorschlag"]) == ([], None)
    assert setze(client, ziel, (wohnen, "-50.00")).status_code == 409
    assert client.post(f"{K}/regeln/anwendung", json={}).json() == {"zugeordnet": 0}
    assert verknuepfe(client, ziel, (akte_id, "50.00", None)).status_code == 409
    assert client.get(f"{K}/umsaetze/{ziel}/vorschlaege").status_code == 409


def test_storno_der_zahlung_in_der_akte_ist_sichtbar(
    umgebung: Umgebung, client: TestClient
) -> None:
    akte_id = neue_akte(client)
    ziel = neuer_umsatz(client, neues_konto(client), "-50.00")
    verknuepfe(client, ziel, (akte_id, "50.00", None))
    [zahlung] = [
        e for e in client.get(f"{V}/akten/{akte_id}").json()["ereignisse"] if e["typ"] == "zahlung"
    ]
    storno = client.post(f"{V}/akten/{akte_id}/zahlungen/{zahlung['id']}/storno")
    assert storno.status_code < 300, storno.text
    assert umsatz(client, ziel)["zuordnung"]["verknuepft"][0]["storniert"] is True
    assert loese(client, ziel) == 204
    assert haushaltssalden(umgebung)["kern.externe_mittel"] == 0


@pytest.mark.parametrize("weg", ["storno", "korrektur", "import"])
def test_storno_des_umsatzes_loest_die_verknuepfung(
    umgebung: Umgebung, client: TestClient, weg: str
) -> None:
    akte_id = neue_akte(client)
    konto_id = neues_konto(client)
    if weg == "import":
        lauf = importiert(importiere(client, konto_id, auszug(eintrag(betrag="50.00"))))
        ziel = umsaetze(client)["umsaetze"][0]["id"]
        pfad, koerper = f"{K}/importe/{lauf}/storno", None
    else:
        ziel = neuer_umsatz(client, konto_id, "-50.00")
        pfad, koerper = f"{K}/umsaetze/{ziel}/{weg}", None
        if weg == "korrektur":
            koerper = {"buchungstag": "2025-02-03", "betrag": "-51.00"}
    antwort = verknuepfe(client, ziel, (akte_id, "50.00", None))
    assert antwort.status_code == 204, antwort.text
    assert client.post(pfad, json=koerper).status_code < 300
    with umgebung.fabrik() as session:
        assert session.scalars(select(UmsatzVerknuepfung)).all() == []
    assert len(zahlungen(client, akte_id)) == 1
    # Übrig bleibt nur die Zahlung der Akte, wie ohne geführtes Konto.
    assert haushaltssalden(umgebung)["kern.externe_mittel"] == Decimal(-50)
    assert all(u["zuordnung"] is None for u in umsaetze(client)["umsaetze"])


# --- Umbuchungen ------------------------------------------------------------------------------


def test_umbuchung_ist_weder_einnahme_noch_ausgabe(umgebung: Umgebung, client: TestClient) -> None:
    giro, sparen = neues_konto(client), neues_konto(client, art="sparen", iban=None)
    ab = neuer_umsatz(client, giro, "-200.00", buchungstag="2025-02-03")
    zu = neuer_umsatz(client, sparen, "200.00", buchungstag="2025-02-05")
    [gegen] = vorschlaege(client, ab)["umbuchungen"]
    assert (gegen["umsatz_id"], gegen["empfohlen"]) == (zu, True)
    [offen] = offene(client)  # nur beim Abgang
    assert (offen["umsatz"]["id"], offen["umbuchungen"][0]["umsatz_id"]) == (ab, zu)
    assert verbinde(client, zu, ab).status_code == 204  # die Richtung ist gleichgültig
    salden = haushaltssalden(umgebung)
    assert (salden["konten.umbuchung"], salden["konten.einnahmen"], salden["konten.ausgaben"]) == (
        0,
        0,
        0,
    )
    uebersicht = monat(client, "2025-02-01")
    assert (uebersicht["zeilen"], uebersicht["ausgaben"]) == ([], "0.00")
    assert umsatz(client, ab)["zuordnung"] == {
        "art": "umbuchung",
        "verknuepft": [],
        "euro_betrag": None,
        "ist_umtausch": False,
        "umtausch": None,
        "wieder_umschichtung": False,
        "gegenumsatz_id": zu,
        "gegenkonto_id": sparen,
    }
    assert [u["id"] for u in umsaetze(client, zugehoerigkeit="umbuchung")["umsaetze"]] == [zu, ab]
    assert umsaetze(client, zugehoerigkeit="haushalt")["anzahl"] == 0
    assert (konto(client, giro)["stand"], konto(client, sparen)["stand"]) == ("800.00", "1200.00")


@pytest.mark.parametrize("weg", ["loesen", "storno"])
def test_andere_seite_wird_wieder_einnahme(
    umgebung: Umgebung, client: TestClient, weg: str
) -> None:
    ab = neuer_umsatz(client, neues_konto(client), "-200.00")
    zu = neuer_umsatz(client, neues_konto(client), "200.00")
    verbinde(client, ab, zu)
    if weg == "loesen":
        assert loese(client, ab) == 204
    else:
        assert client.post(f"{K}/umsaetze/{ab}/storno").status_code == 204
    assert umsatz(client, zu)["zuordnung"] is None
    salden = haushaltssalden(umgebung)
    assert (salden["konten.umbuchung"], salden["konten.einnahmen"]) == (0, Decimal(-200))
    assert salden["konten.ausgaben"] == (200 if weg == "loesen" else 0)


def test_ungueltige_umbuchungen(client: TestClient) -> None:
    giro, sparen = neues_konto(client), neues_konto(client)
    ab = neuer_umsatz(client, giro, "-200.00")
    assert verbinde(client, ab, neuer_umsatz(client, giro, "200.00")).status_code == 422
    assert verbinde(client, ab, neuer_umsatz(client, sparen, "199.99")).status_code == 422
    assert verbinde(client, ab, neuer_umsatz(client, sparen, "-200.00")).status_code == 422
    assert verbinde(client, ab, ab).status_code == 422
    assert verbinde(client, ab, str(uuid.uuid4())).status_code == 404
    zu = neuer_umsatz(client, sparen, "200.00")
    assert verbinde(client, ab, zu).status_code == 204
    dritter = neuer_umsatz(client, neues_konto(client), "200.00")
    assert verbinde(client, ab, dritter).status_code == 409


def test_vorschlag_nur_bis_fuenf_tage_und_bei_mehreren_ohne_empfehlung(client: TestClient) -> None:
    ab = neuer_umsatz(client, neues_konto(client), "-200.00", buchungstag="2025-02-10")
    sparen = neues_konto(client)
    neuer_umsatz(client, sparen, "200.00", buchungstag="2025-02-16")
    assert vorschlaege(client, ab)["umbuchungen"] == []
    fern = neuer_umsatz(client, sparen, "200.00", buchungstag="2025-02-05")
    nah = neuer_umsatz(client, sparen, "200.00", buchungstag="2025-02-11")
    umbuchungen = vorschlaege(client, ab)["umbuchungen"]
    assert [(u["umsatz_id"], u["empfohlen"]) for u in umbuchungen] == [(nah, False), (fern, False)]
    assert offene(client) == []


# --- Monatsübersicht und Rechte ---------------------------------------------------------------


def test_verknuepfte_zahlungen_stehen_im_monat_fuer_sich(client: TestClient) -> None:
    akte_id = neue_akte(client)
    konto_id = neues_konto(client)
    ziel = neuer_umsatz(client, konto_id, "-50.00")
    neuer_umsatz(client, konto_id, "-7.00")
    verknuepfe(client, ziel, (akte_id, "50.00", None))
    februar = monat(client, "2025-02-01")
    assert februar["ausgaben"] == "7.00"
    [zeile] = februar["verknuepft"]
    assert zeile == {
        "quelle": "verbindlichkeiten.akte",
        "name": "Zahlungen auf Akten",
        "richtung": "ausgabe",
        "betrag": "50.00",
        "vormonat": "0.00",
    }
    assert [(z["betrag"], z["vormonat"]) for z in monat(client, "2025-03-01")["verknuepft"]] == [
        ("0.00", "50.00")
    ]


def test_rechte_an_akte_und_konto(umgebung: Umgebung) -> None:
    client = umgebung.client
    zu_zweit(client, "haushalt_getrennt")
    als(client, ANMELDENAME)
    akte_id = neue_akte(client)
    eigenes = neues_konto(client, sichtbar=True)
    ziel = neuer_umsatz(client, eigenes, "-50.00", **RATE)
    als(client, GAST)
    fremdes = neuer_umsatz(client, neues_konto(client), "-50.00", **RATE)
    # Der Gast sieht die Akte nicht: kein Vorschlag, kein Ziel, keine Zuordnung.
    angebot = vorschlaege(client, fremdes)
    assert (angebot["zahlungen"], angebot["ziele"][0]["ziele"]) == ([], [])
    assert verknuepfe(client, fremdes, (akte_id, "50.00", None)).status_code == 404
    # Das mitgelesene Konto ändert er nicht.
    assert client.get(f"{K}/umsaetze/{ziel}/vorschlaege").status_code == 404
    assert verknuepfe(client, ziel, (akte_id, "50.00", None)).status_code == 403
    assert verbinde(client, fremdes, ziel).status_code == 403
    assert loese(client, ziel) == 403
    als(client, ANMELDENAME)
    assert verknuepfe(client, ziel, (akte_id, "50.00", None)).status_code == 204
    als(client, GAST)
    [verknuepft] = umsatz(client, ziel)["zuordnung"]["verknuepft"]
    assert verknuepft["ziel"] is None  # Name der Akte nur mit Recht an ihr
    gib_frei(als(client, ANMELDENAME), akte_id, "bearbeiten")
    als(client, GAST)
    assert umsatz(client, ziel)["zuordnung"]["verknuepft"][0]["ziel"] is not None


def test_unbekannte_quelle(client: TestClient) -> None:
    ziel = neuer_umsatz(client, neues_konto(client), "-50.00")
    antwort = verknuepfe(client, ziel, ("x", "50.00", None), quelle="depot.vorgang_x")
    assert antwort.status_code == 404


def test_jede_aenderung_ist_storno_und_neubuchung(umgebung: Umgebung, client: TestClient) -> None:
    """CLAUDE.md, Buchungen: Bestehende Buchungen bleiben unverändert."""
    akte_id = neue_akte(client)
    ziel = neuer_umsatz(client, neues_konto(client, bekannter_stand="0.00"), "-50.00")

    def arten() -> list[str]:
        with umgebung.fabrik() as session:
            abfrage = select(Buchung.art).order_by(Buchung.erfasst_am, Buchung.id)
            return sorted(session.scalars(abfrage))

    vorher = arten()
    verknuepfe(client, ziel, (akte_id, "50.00", None))
    neu = [*vorher, "kern.storno", "konten.verknuepft", "verbindlichkeiten.zahlung"]
    assert arten() == sorted(neu)
