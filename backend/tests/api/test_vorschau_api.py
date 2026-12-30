# SPDX-License-Identifier: AGPL-3.0-or-later
"""Liquiditätsvorschau über die Schnittstelle (Fachkonzept Kap. 4.5, 4.6, 5.6, 11.1; E-69, E-72).

``erika`` richtet den Haushalt ein und lädt ``jonas`` ein. Alle Werte und Texte sind erfunden.
"""

import logging
import uuid
from collections.abc import Iterator
from datetime import date, timedelta
from decimal import Decimal
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import Engine, select, text

from app.kern.audit import AuditEintrag
from app.kern.austausch import (
    ZAHLUNGSPLAENE,
    Blick,
    ErwarteteZahlung,
    Planquelle,
    Register,
    Zahlungsrichtung,
)
from app.kern.zeit import heute, monate_spaeter
from app.module.liquiditaet.db import Liquiditaetsposten
from tests.anmeldung import ANMELDENAME, richte_ein
from tests.api.test_konten_api import neuer_umsatz, neues_konto, offene_umgebung
from tests.api.test_rechte_api import GAST, als, zu_zweit
from tests.api.test_schluesselwechsel_api import Umgebung

L = "/api/liquiditaet"
NAECHSTER = monate_spaeter(heute().replace(day=1), 1)
"""Der erste volle Monat der Vorschau."""


@pytest.fixture
def umgebung(app_engine: Engine, tmp_path: Path) -> Iterator[Umgebung]:
    with offene_umgebung(app_engine, tmp_path) as umgebung:
        yield umgebung


@pytest.fixture
def client(umgebung: Umgebung) -> TestClient:
    richte_ein(umgebung.client)
    return umgebung.client


def plan(blick: Blick, von: date, bis: date) -> tuple[ErwarteteZahlung, ...]:
    assert von <= NAECHSTER <= bis
    return (ErwarteteZahlung(NAECHSTER, Decimal(75), Zahlungsrichtung.AUSGANG, "Muster Inkasso"),)


def eingaenge(blick: Blick, von: date, bis: date) -> tuple[ErwarteteZahlung, ...]:
    return (ErwarteteZahlung(NAECHSTER, Decimal(40), Zahlungsrichtung.EINGANG, "Max Muster"),)


@pytest.fixture
def quellen(monkeypatch: pytest.MonkeyPatch) -> None:
    """Zwei erfundene Quellen statt der angemeldeten."""
    register = Register[Planquelle]()
    register.melde_an(Planquelle("test.raten", "Raten", 1, Zahlungsrichtung.AUSGANG, plan))
    register.melde_an(
        Planquelle("test.eingaenge", "Eingänge", 2, Zahlungsrichtung.EINGANG, eingaenge)
    )
    monkeypatch.setattr("app.module.liquiditaet.rechnung.ZAHLUNGSPLAENE", register)
    monkeypatch.setattr("app.module.liquiditaet.api.vorschau_routen.ZAHLUNGSPLAENE", register)
    monkeypatch.setattr("app.module.liquiditaet.vorschlaege.ZAHLUNGSPLAENE", register)


def angaben(**werte: object) -> dict[str, object]:
    return {
        "bezeichnung": "Miete Musterweg",
        "richtung": "ausgabe",
        "betrag": "650.00",
        "rhythmus": "monatlich",
        "beginn": "2020-01-01",
        **werte,
    }


def neuer_posten(client: TestClient, **werte: object) -> str:
    antwort = client.post(f"{L}/posten", json=angaben(**werte))
    assert antwort.status_code == 201, antwort.text
    return antwort.json()["id"]


def lies(client: TestClient, pfad: str) -> Any:
    antwort = client.get(f"{L}/{pfad}")
    assert antwort.status_code == 200, antwort.text
    assert antwort.headers["Cache-Control"] == "no-store"
    return antwort.json()


def stelle_ein(client: TestClient, **werte: object) -> Any:
    return client.put(f"{L}/einstellung", json={"puffer": "0", **werte})


# --- Vorschläge aus Umsätzen ------------------------------------------------------------------


def wiederhole(client: TestClient, konto_id: str, betrag: str, gegenueber: str) -> str:
    """Vor drei, zwei und einem Monat je ein Umsatz; zurück kommt der letzte."""
    for zurueck in (3, 2, 1):
        letzter = neuer_umsatz(
            client,
            konto_id,
            betrag,
            gegenueber=gegenueber,
            buchungstag=monate_spaeter(heute(), -zurueck).isoformat(),
        )
    return letzter


def test_wiederkehrende_umsaetze_als_vorschlag(client: TestClient, quellen: None) -> None:
    konto_id = neues_konto(client, bekannt_am="2019-12-31")
    assert lies(client, "posten/vorschlaege") == []
    wiederhole(client, konto_id, "-650.00", "Hausverwaltung Muster")
    wiederhole(client, konto_id, "2100.00", "Beispiel GmbH")
    # Steht schon im Zahlungsplan einer Quelle, hier mit 75 Euro.
    wiederhole(client, konto_id, "-75.00", "Muster Inkasso")
    lohn, miete = lies(client, "posten/vorschlaege")
    assert lohn["richtung"] == "einnahme"
    assert miete == {
        "bezeichnung": "Hausverwaltung Muster",
        "richtung": "ausgabe",
        "betrag": "650.00",
        "schwankt": False,
        "rhythmus": "monatlich",
        "beginn": monate_spaeter(heute(), -1).isoformat(),
        "quelle": "Konten",
    }
    # Eingetragen, auch unter eigenem Namen oder mit eigenem Betrag: kein Vorschlag mehr.
    neuer_posten(client, bezeichnung="Miete")
    neuer_posten(client, bezeichnung="beispiel gmbh", richtung="einnahme", betrag="2000.00")
    assert lies(client, "posten/vorschlaege") == []


def test_vorschlag_nur_aus_eigenen_freien_umsaetzen(umgebung: Umgebung, quellen: None) -> None:
    client = umgebung.client
    zu_zweit(client, "haushalt_gemeinsam")
    konto_id = neues_konto(client, bekannt_am="2019-12-31", sichtbar=True)
    letzter = wiederhole(client, konto_id, "-650.00", "Hausverwaltung Muster")
    assert len(lies(client, "posten/vorschlaege")) == 1
    # Jonas liest das Konto mit, aber es ist nicht seins.
    als(client, GAST)
    assert lies(client, "posten/vorschlaege") == []
    als(client, ANMELDENAME)
    antwort = client.post(f"/api/konten/umsaetze/{letzter}/storno")
    assert antwort.status_code in (200, 204), antwort.text
    assert lies(client, "posten/vorschlaege") == []


# --- Posten -------------------------------------------------------------------------------------


def test_posten_anlegen_aendern_loeschen(client: TestClient) -> None:
    posten_id = neuer_posten(client)
    neuer_posten(client, bezeichnung=" Lohn ", richtung="einnahme", betrag="2100", ende=None)
    lohn, miete = lies(client, "posten")
    assert (lohn["bezeichnung"], lohn["betrag"], lohn["ende"]) == ("Lohn", "2100.00", None)
    assert miete == angaben(id=posten_id, nicht_lesbar=False, ende=None)

    neu = angaben(rhythmus="vierteljaehrlich", ende="2030-12-31", bezeichnung="Garage")
    assert client.put(f"{L}/posten/{posten_id}", json=neu).status_code == 204
    assert lies(client, "posten")[1] == neu | {"id": posten_id, "nicht_lesbar": False}
    assert client.delete(f"{L}/posten/{posten_id}").status_code == 204
    assert len(lies(client, "posten")) == 1


@pytest.mark.parametrize(
    ("werte", "teil"),
    [
        ({"betrag": "0"}, "größer als null"),
        ({"betrag": "-5"}, "größer als null"),
        ({"betrag": "1.23456"}, "nach dem Komma"),
        ({"ende": "2019-12-31"}, "vor dem Beginn"),
        ({"rhythmus": "einmalig", "ende": "2021-01-01"}, "kein Ende"),
        ({"bezeichnung": "   "}, "Bezeichnung"),
    ],
)
def test_ungueltiger_posten(client: TestClient, werte: dict[str, str], teil: str) -> None:
    antwort = client.post(f"{L}/posten", json=angaben(**werte))
    assert antwort.status_code == 422
    assert teil in antwort.text


def test_betrag_als_zahl_wird_abgelehnt(client: TestClient) -> None:
    assert client.post(f"{L}/posten", json=angaben(betrag=650)).status_code == 422


# --- Vorschau -----------------------------------------------------------------------------------


def test_leer_bis_zur_ersten_angabe(client: TestClient) -> None:
    v = lies(client, "vorschau")
    assert (v["leer"], v["ohne_startbestand"], v["schritte"]) == (True, True, [])
    assert v["niedrigster"] == {"betrag": "0.00", "tag": heute().isoformat()}
    neuer_posten(client)
    assert lies(client, "vorschau")["leer"] is False


def test_vorschau_aus_posten_und_startbestand(client: TestClient) -> None:
    neuer_posten(client)
    neuer_posten(client, bezeichnung="Lohn", richtung="einnahme", betrag="1000")
    antwort = stelle_ein(
        client, puffer="100", startbestand="500", startbestand_am=heute().isoformat()
    )
    assert antwort.status_code == 204
    v = lies(client, "vorschau")
    assert (v["startbestand"], v["puffer"], v["frei_je_monat"]) == ("500.00", "100.00", "350.00")
    # Am Ersten gehen erst 650 ab, dann kommen 1000 dazu.
    assert v["niedrigster"] == {"betrag": "-150.00", "tag": NAECHSTER.isoformat()}
    assert v["niedrigster_ohne_puffer"] == "-250.00"
    assert v["schritte"][0] == {
        "von": NAECHSTER.isoformat(),
        "bis": NAECHSTER.isoformat(),
        "anzahl": 1,
        "richtung": "ausgabe",
        "betrag": "650.00",
        "herkunft": "Miete Musterweg",
        "quelle": None,
        "stand": "-150.00",
    }
    volle = [m for m in v["monate"] if m["voll"]]
    assert len(volle) == 12
    assert volle[0]["ueberschuss"] == "350.00"
    assert volle[-1]["stand"] == "4700.00"
    widget = client.get(f"{L}/dashboard/stand").json()
    assert widget == {
        "stand": None,
        "niedrigster": v["niedrigster"],
        "startbestand_unklar": False,
    }


def test_startbestand_aus_konten(client: TestClient) -> None:
    neues_konto(client, name="Giro", bekannter_stand="300")
    neues_konto(client, name="Sparen", art="sparen", bekannter_stand="50")
    bestaende = lies(client, "einstellung")["geldbestaende"]
    assert sorted((b["bezeichnung"], b["betrag"], b["gewaehlt"]) for b in bestaende) == [
        ("Giro", "300.00", False),
        ("Sparen", "50.00", False),
    ]
    kennungen = [b["kennung"] for b in bestaende]
    assert stelle_ein(client, geldbestaende=kennungen).status_code == 204
    assert all(b["gewaehlt"] for b in lies(client, "einstellung")["geldbestaende"])
    v = lies(client, "vorschau")
    assert (v["startbestand"], v["leer"], v["fehlende_bestaende"]) == ("350.00", False, 0)


@pytest.mark.parametrize(
    ("werte", "teil"),
    [
        ({"puffer": "-1"}, "Puffer"),
        ({"startbestand": "5"}, "sein Tag"),
        (
            {
                "startbestand": "5",
                "startbestand_am": (heute() + timedelta(days=1)).isoformat(),
            },
            "Zukunft",
        ),
        (
            {"startbestand": "5", "startbestand_am": "2026-01-01", "geldbestaende": ["x:y"]},
            "nicht aus beidem",
        ),
        ({"geldbestaende": ["konten.konto:gibt-es-nicht"]}, "gibt es nicht mehr"),
        ({"quellen_ein": ["gibt.es.nicht"]}, "Quellen"),
        ({"quellen_ein": ["a"], "quellen_aus": ["a"]}, "entweder"),
    ],
)
def test_ungueltige_einstellung(client: TestClient, werte: dict[str, object], teil: str) -> None:
    antwort = stelle_ein(client, **werte)
    assert antwort.status_code == 422
    assert teil in antwort.text


@pytest.mark.usefixtures("quellen")
def test_erwartete_eingaenge_sind_anfangs_aus(client: TestClient) -> None:
    def eingeschaltet() -> dict[str, bool]:
        return {q["kennung"]: q["eingeschaltet"] for q in lies(client, "einstellung")["quellen"]}

    def herkunft() -> list[tuple[str, str]]:
        return [(s["quelle"], s["herkunft"]) for s in lies(client, "vorschau")["schritte"]]

    assert eingeschaltet() == {"test.raten": True, "test.eingaenge": False}
    assert herkunft() == [("Raten", "Muster Inkasso")]
    stelle_ein(client, quellen_ein=["test.eingaenge"], quellen_aus=["test.raten"])
    assert eingeschaltet() == {"test.raten": False, "test.eingaenge": True}
    assert herkunft() == [("Eingänge", "Max Muster")]


@pytest.mark.usefixtures("quellen")
def test_gleicher_betrag_wird_als_moegliche_doppelung_genannt(client: TestClient) -> None:
    """Nur ein Hinweis; gestrichen wird nichts."""
    neuer_posten(client, bezeichnung="Rate Inkasso", betrag="75")
    neuer_posten(client, bezeichnung="Kurs", betrag="75", richtung="einnahme")
    neuer_posten(client, bezeichnung="Abgelaufen", betrag="75", ende="2020-06-01")
    v = lies(client, "vorschau")
    assert v["doppelungen"] == [
        {"posten": "Rate Inkasso", "quelle": "Raten", "herkunft": "Muster Inkasso"}
    ]
    assert [s["betrag"] for s in v["schritte"][:3]] == ["75.00", "75.00", "75.00"]


def test_was_waere_wenn_speichert_nichts(client: TestClient) -> None:
    neuer_posten(client, bezeichnung="Lohn", richtung="einnahme", betrag="100")
    vorher = lies(client, "vorschau")
    zusatz = {
        "richtung": "ausgabe",
        "betrag": "30",
        "rhythmus": "monatlich",
        "beginn": NAECHSTER.isoformat(),
    }
    antwort = client.post(f"{L}/vorschau/was-waere-wenn", json=zusatz)
    assert antwort.status_code == 200, antwort.text
    mit = antwort.json()
    assert (vorher["frei_je_monat"], mit["frei_je_monat"]) == ("100.00", "70.00")
    assert mit["niedrigster"] == {"betrag": "-30.00", "tag": NAECHSTER.isoformat()}
    assert lies(client, "vorschau") == vorher
    assert len(lies(client, "posten")) == 1
    falsch = client.post(f"{L}/vorschau/was-waere-wenn", json=zusatz | {"betrag": "0"})
    assert falsch.status_code == 422


def test_was_waere_wenn_nennt_zahlungen_bis_heute(client: TestClient) -> None:
    """Kap. 5.6 Nr. 8: Was bis zum Stichtag fällig war, steckt schon im Startbestand."""
    pfad = f"{L}/vorschau/was-waere-wenn"
    text = "Zahlungen bis heute stecken schon im Startbestand."
    stichtag = date.fromisoformat(lies(client, "vorschau")["stichtag"])
    zusatz = {"richtung": "ausgabe", "betrag": "2000", "rhythmus": "einmalig"}
    for tag in (stichtag, stichtag - timedelta(days=3)):
        antwort = client.post(pfad, json=zusatz | {"beginn": tag.isoformat()})
        assert (antwort.status_code, antwort.json()["detail"]) == (422, text)
        mit = client.post(
            pfad, json=zusatz | {"rhythmus": "monatlich", "beginn": tag.isoformat()}
        ).json()
        assert mit["hinweis"] == text
        assert len(mit["schritte"]) >= 12
    morgen = {"beginn": (stichtag + timedelta(days=1)).isoformat()}
    mit = client.post(pfad, json=zusatz | morgen).json()
    assert mit["hinweis"] is None
    assert mit["niedrigster"] == {"betrag": "-2000.00", "tag": morgen["beginn"]}


def test_wochentage_und_wochen_im_rechenweg(client: TestClient) -> None:
    """Kap. 5.6 Nr. 3 und 4: je Monat und Herkunft eine Zeile mit Anzahl und Summe."""
    neuer_posten(client, bezeichnung="Kantine", betrag="4", rhythmus="taeglich")
    neuer_posten(client, bezeichnung="Markt", betrag="10", rhythmus="woechentlich")
    letzter = monate_spaeter(NAECHSTER, 1) - timedelta(days=1)
    tage = [NAECHSTER + timedelta(days=n) for n in range(letzter.day)]
    # Der Posten beginnt am 01.01.2020, einem Mittwoch.
    erwartet = {
        "Kantine": ([t for t in tage if t.isoweekday() <= 5], 4),
        "Markt": ([t for t in tage if t.isoweekday() == 3], 10),
    }
    v = lies(client, "vorschau")
    zeilen = {s["herkunft"]: s for s in v["schritte"] if s["bis"][:7] == str(NAECHSTER)[:7]}
    assert {name: (s["von"], s["bis"], s["anzahl"], s["betrag"]) for name, s in zeilen.items()} == {
        name: (str(faellig[0]), str(faellig[-1]), len(faellig), f"{len(faellig) * betrag}.00")
        for name, (faellig, betrag) in erwartet.items()
    }
    # Dreizehn Monate, am Monatsletzten zwölf, mit je höchstens einer Zeile.
    assert len(v["schritte"]) <= 26
    [monat] = [m for m in v["monate"] if m["von"] == NAECHSTER.isoformat()]
    summe = sum(len(faellig) * betrag for faellig, betrag in erwartet.values())
    assert monat["ausgaben"] == f"{summe}.00"
    assert {p["rhythmus"] for p in lies(client, "posten")} == {"taeglich", "woechentlich"}


def test_was_waere_wenn_mit_taeglicher_rate(client: TestClient) -> None:
    zusatz = {
        "richtung": "ausgabe",
        "betrag": "2",
        "rhythmus": "taeglich",
        "beginn": NAECHSTER.isoformat(),
        "ende": (NAECHSTER + timedelta(days=6)).isoformat(),
    }
    antwort = client.post(f"{L}/vorschau/was-waere-wenn", json=zusatz)
    assert antwort.status_code == 200, antwort.text
    # Sieben Tage am Stück haben immer fünf Tage von Montag bis Freitag.
    [zeile] = antwort.json()["schritte"]
    assert (zeile["anzahl"], zeile["betrag"], zeile["stand"]) == (5, "10.00", "-10.00")


def test_echte_quellen_sind_angemeldet() -> None:
    assert "verbindlichkeiten" in {q.kennung.split(".")[0] for q in ZAHLUNGSPLAENE.alle()}


# --- Rechte und Schutz --------------------------------------------------------------------------


@pytest.mark.parametrize("betriebsart", ["haushalt_gemeinsam", "haushalt_getrennt"])
def test_nur_wer_es_anlegt(umgebung: Umgebung, betriebsart: str) -> None:
    client = umgebung.client
    zu_zweit(client, betriebsart)
    posten_id = neuer_posten(client)
    stelle_ein(client, puffer="77")

    als(client, GAST)
    assert lies(client, "posten") == []
    assert lies(client, "einstellung")["puffer"] == "0.00"
    assert lies(client, "vorschau")["leer"] is True
    pfad = f"{L}/posten/{posten_id}"
    assert client.put(pfad, json=angaben()).status_code == 404
    assert client.delete(pfad).status_code == 404

    als(client, ANMELDENAME)
    assert [p["id"] for p in lies(client, "posten")] == [posten_id]
    assert lies(client, "einstellung")["puffer"] == "77.00"


def test_ohne_anmeldung_nichts(client: TestClient) -> None:
    client.cookies.clear()
    for pfad in ("posten", "einstellung", "vorschau"):
        assert client.get(f"{L}/{pfad}").status_code == 401
    assert client.post(f"{L}/vorschau/was-waere-wenn", json={}).status_code == 401


def test_bezeichnung_nie_im_klartext(
    umgebung: Umgebung, client: TestClient, caplog: pytest.LogCaptureFixture
) -> None:
    caplog.set_level(logging.DEBUG)
    geheim = "Wolkenkuckucksheim"
    posten_id = neuer_posten(client, bezeichnung=geheim, betrag="4711.11")
    client.put(f"{L}/posten/{posten_id}", json=angaben(bezeichnung=geheim, betrag="4711.12"))
    client.post(f"{L}/posten", json=angaben(bezeichnung=geheim, betrag="0"))
    with umgebung.fabrik() as session:
        zeile = session.get_one(Liquiditaetsposten, uuid.UUID(posten_id))
        assert geheim.encode() not in zeile.bezeichnung
        # Das Audit-Log schreibt am Ende der Transaktion; in dieser hier vorgezogen.
        session.execute(text("SET CONSTRAINTS ALL IMMEDIATE"))
        eintraege = session.scalars(
            select(AuditEintrag).where(AuditEintrag.entitaet_typ == "liquiditaet_posten")
        ).all()
        assert [e.felder for e in eintraege if e.aktion == "aendern"] == [["betrag"]]
        spuren = " ".join(str(vars(e)) for e in eintraege)
    for wert in (geheim, "4711"):
        assert wert not in spuren
        assert wert not in caplog.text
