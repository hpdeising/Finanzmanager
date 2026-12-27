# SPDX-License-Identifier: AGPL-3.0-or-later
"""Eigene Forderungen über die Schnittstelle (Fachkonzept Kap. 4.2, 4.3, 4.5, 5, 9, 11.1; E-70,
E-72).

Alle Namen, Anschriften und Beträge sind erfunden.
"""

import io
import logging
import uuid
from collections.abc import Iterator
from datetime import date, timedelta
from decimal import Decimal
from pathlib import Path
from typing import Any

import pytest
from docx import Document
from fastapi.testclient import TestClient
from sqlalchemy import Engine, select, text

from app.kern.audit import AuditEintrag
from app.kern.ledger import Buchung
from app.kern.zeit import heute
from app.module.forderungen.db import (
    ForderungBestandteil,
    ForderungDokument,
    ForderungTitel,
    ForderungWiedervorlage,
    ForderungZeile,
    Schuldner,
)
from tests.anmeldung import ANMELDENAME, richte_ein
from tests.api.test_konten_api import (
    K,
    haushaltssalden,
    konto,
    neuer_umsatz,
    neues_konto,
    offene_umgebung,
)
from tests.api.test_rechte_api import GAST, als, zu_zweit
from tests.api.test_schluesselwechsel_api import Umgebung, entferne, zu_dritt
from tests.kern.dokumente.beispiele import PDF

F = "/api/forderungen"
SCHULDNER = {"name": "Max Muster", "anschrift": "Musterweg 4\n12345 Musterstadt"}
HAUPT: dict[str, object] = {
    "art": "hauptforderung",
    "betrag": "500.00",
    "entstanden_am": "2025-02-01",
    "faellig_am": "2025-03-01",
}
ANSCHRIFT = {"name": "Erika Beispiel", "zeilen": ["Testweg 1"], "plz": "12345", "ort": "Teststadt"}


@pytest.fixture
def umgebung(app_engine: Engine, tmp_path: Path) -> Iterator[Umgebung]:
    with offene_umgebung(app_engine, tmp_path) as offen:
        yield offen


@pytest.fixture
def client(umgebung: Umgebung) -> TestClient:
    richte_ein(umgebung.client)
    return umgebung.client


def neue_forderung(client: TestClient, *teile: dict[str, object], **werte: object) -> str:
    antwort = client.post(
        f"{F}/forderungen",
        json={
            "schuldner": SCHULDNER,
            "bezeichnung": "Darlehen Fahrrad",
            "bestandteile": list(teile) or [HAUPT],
            **werte,
        },
    )
    assert antwort.status_code == 201, antwort.text
    return antwort.json()["id"]


def lies(client: TestClient, forderung_id: str, **parameter: str) -> Any:
    antwort = client.get(f"{F}/forderungen/{forderung_id}", params=parameter)
    assert antwort.status_code == 200, antwort.text
    assert antwort.headers["cache-control"] == "no-store"
    return antwort.json()


def liste(client: TestClient) -> list[Any]:
    antwort = client.get(f"{F}/forderungen")
    assert antwort.status_code == 200, antwort.text
    return antwort.json()


def sende(client: TestClient, forderung_id: str, pfad: str, **werte: object) -> Any:
    return client.post(f"{F}/forderungen/{forderung_id}/{pfad}", json=werte)


def angelegt(antwort: Any) -> str:
    assert antwort.status_code == 201, antwort.text
    return antwort.json()["id"]


# --- Anlegen, Rechnen, Buchen -----------------------------------------------------------------


def test_anlegen_und_lesen(umgebung: Umgebung, client: TestClient) -> None:
    """Der Betrag steht im Soll des Bestandteils, die Gegenseite ist die Eröffnung (Kap. 4.3)."""
    forderung_id = neue_forderung(client, rechtsgrund="Privates Darlehen", notiz="bar übergeben")
    daten = lies(client, forderung_id, stichtag="2025-06-30")
    assert daten["schuldner"]["name"] == "Max Muster"
    assert (daten["bezeichnung"], daten["rechtsgrund"], daten["notiz"]) == (
        "Darlehen Fahrrad",
        "Privates Darlehen",
        "bar übergeben",
    )
    assert (daten["zustand"], daten["berechnung"]["offen"]) == ("offen", "500.00")
    assert daten["berechnung"]["zinsen"] == "0.00"
    [teil] = daten["bestandteile"]
    assert (teil["kennung"], teil["betrag"], teil["storniert_am"]) == (
        "Hauptforderung",
        "500.00",
        None,
    )
    assert haushaltssalden(umgebung) == {
        "forderungen.bestandteil": Decimal(500),
        "forderungen.eroeffnung": Decimal(-500),
    }
    [zeile] = liste(client)
    assert (zeile["id"], zeile["schuldner_name"], zeile["offen"]) == (
        forderung_id,
        "Max Muster",
        "500.00",
    )
    with umgebung.fabrik() as session:
        [buchung] = session.scalars(select(Buchung)).all()
        assert (buchung.art, buchung.wertstellung, buchung.text) == (
            "forderungen.entstehung",
            date(2025, 2, 1),
            None,
        )


def test_kein_automatischer_verzug_zinsen_nur_nach_regel(client: TestClient) -> None:
    """Ohne Zinsregel entsteht kein Zins, auch lange nach der Fälligkeit (E-70)."""
    forderung_id = neue_forderung(client)
    assert lies(client, forderung_id, stichtag="2026-06-30")["berechnung"]["zinsen"] == "0.00"
    teil = lies(client, forderung_id)["bestandteile"][0]
    regel = {"typ": "fest", "satz": "4.00", "ab": "2025-03-01"}
    antwort = client.put(
        f"{F}/forderungen/{forderung_id}/bestandteile/{teil['id']}",
        json={"faellig_am": "2025-03-01", "zinsregeln": [regel]},
    )
    assert antwort.status_code == 204, antwort.text
    # 500 x 4 % x 365 / 365 für ein volles Jahr
    berechnung = lies(client, forderung_id, stichtag="2026-02-28")["berechnung"]
    assert berechnung["zinsen"] == "20.00"
    assert {a["bestandteil"] for a in berechnung["abschnitte"]} == {"Hauptforderung"}


def test_zahlung_wird_gebucht_angerechnet_und_storniert(
    umgebung: Umgebung, client: TestClient
) -> None:
    """Kosten vor Hauptforderung (§ 367 Abs. 1 BGB); nach dem Storno gilt sie als nie geschehen."""
    kosten: dict[str, object] = {
        "art": "kosten_vorgerichtlich",
        "betrag": "20.00",
        "bezeichnung": "Mahnporto",
        "entstanden_am": "2025-04-01",
    }
    forderung_id = neue_forderung(client, HAUPT, kosten)
    zahlung = angelegt(
        sende(client, forderung_id, "zahlungen", datum="2025-05-01", betrag="100.00")
    )
    berechnung = lies(client, forderung_id, stichtag="2025-06-30")["berechnung"]
    assert (berechnung["kosten"], berechnung["hauptforderung"], berechnung["offen"]) == (
        "0.00",
        "420.00",
        "420.00",
    )
    assert [(z["bestandteil"], z["betrag"]) for z in berechnung["anrechnungen"]] == [
        ("Vorgerichtliche Kosten", "20.00"),
        ("Hauptforderung", "80.00"),
    ]
    assert haushaltssalden(umgebung)["kern.externe_mittel"] == Decimal(100)
    assert haushaltssalden(umgebung)["forderungen.zahlungen"] == Decimal(-100)
    storno = client.post(f"{F}/forderungen/{forderung_id}/zahlungen/{zahlung}/storno")
    assert storno.status_code == 204, storno.text
    daten = lies(client, forderung_id)
    assert daten["berechnung"]["offen"] == "520.00"
    [ereignis] = daten["ereignisse"]
    assert (ereignis["typ"], ereignis["betrag"], ereignis["storniert"]) == (
        "zahlung",
        "100.00",
        True,
    )
    assert haushaltssalden(umgebung)["forderungen.zahlungen"] == 0
    nochmal = client.post(f"{F}/forderungen/{forderung_id}/zahlungen/{zahlung}/storno")
    assert nochmal.status_code == 409
    geloescht = client.delete(f"{F}/forderungen/{forderung_id}/ereignisse/{zahlung}")
    assert geloescht.status_code == 409


def test_bestandteil_stornieren_und_neu_erfassen(umgebung: Umgebung, client: TestClient) -> None:
    forderung_id = neue_forderung(client)
    [teil] = lies(client, forderung_id)["bestandteile"]
    pfad = f"{F}/forderungen/{forderung_id}/bestandteile"
    assert client.post(f"{pfad}/{teil['id']}/storno").status_code == 204
    assert client.post(f"{pfad}/{teil['id']}/storno").status_code == 409
    angelegt(client.post(pfad, json=HAUPT | {"betrag": "450.00"}))
    daten = lies(client, forderung_id)
    assert daten["berechnung"]["offen"] == "450.00"
    assert [(b["kennung"], b["storniert_am"]) for b in daten["bestandteile"]] == [
        ("Hauptforderung", heute().isoformat()),
        ("Hauptforderung 2", None),
    ]
    assert haushaltssalden(umgebung)["forderungen.bestandteil"] == Decimal(450)


def test_verzicht_mindert_den_offenen_betrag_ohne_buchung(
    umgebung: Umgebung, client: TestClient
) -> None:
    forderung_id = neue_forderung(client)
    [teil] = lies(client, forderung_id)["bestandteile"]
    vorher = haushaltssalden(umgebung)
    verzicht = angelegt(
        sende(
            client,
            forderung_id,
            "ereignisse",
            typ="erlass",
            datum="2025-06-01",
            umfang="betrag",
            betrag="150.00",
            bestandteile=["Hauptforderung"],
        )
    )
    berechnung = lies(client, forderung_id)["berechnung"]
    assert berechnung["offen"] == "350.00"
    assert [(z["verzicht"], z["betrag"]) for z in berechnung["anrechnungen"]] == [(True, "150.00")]
    assert haushaltssalden(umgebung) == vorher
    storno = f"{F}/forderungen/{forderung_id}/bestandteile/{teil['id']}/storno"
    assert client.post(storno).status_code == 409  # der Verzicht nennt ihn
    assert client.delete(f"{F}/forderungen/{forderung_id}/ereignisse/{verzicht}").status_code == 204
    angelegt(
        sende(client, forderung_id, "ereignisse", typ="erlass", datum="2025-06-01", umfang="rest")
    )
    daten = lies(client, forderung_id)
    assert (daten["zustand"], daten["berechnung"]["offen"]) == ("ausgeglichen", "0.00")
    assert daten["verjaehrung"] == []


def test_irrtuemlich_schliessen_storniert_alles(umgebung: Umgebung, client: TestClient) -> None:
    forderung_id = neue_forderung(client)
    angelegt(sende(client, forderung_id, "zahlungen", datum="2025-05-01", betrag="100.00"))
    antwort = client.post(f"{F}/forderungen/{forderung_id}/irrtuemlich")
    assert (antwort.status_code, antwort.json()) == (200, {"stornos": 2})
    assert set(haushaltssalden(umgebung).values()) == {Decimal(0)}
    daten = lies(client, forderung_id)
    assert (daten["zustand"], daten["berechnung"]) == ("irrtuemlich", None)
    assert liste(client)[0]["offen"] == "0.00"
    for pfad, werte in (
        ("zahlungen", {"datum": "2025-05-01", "betrag": "1.00"}),
        ("bestandteile", HAUPT),
        ("irrtuemlich", {}),
    ):
        assert sende(client, forderung_id, pfad, **werte).status_code == 409, pfad


# --- Verjährung (Kap. 5.5) -------------------------------------------------------------------


def test_verjaehrung_zeigt_das_fruehere_ende_mit_grund(client: TestClient) -> None:
    """Fällig 2025: Ende am 31.12.2028. Eine Teilzahlung vor dem Beginn der Frist ist ungeklärt;
    im Zweifel zählt der frühere Tag (E-70)."""
    forderung_id = neue_forderung(client)
    ohne = lies(client, forderung_id, stichtag="2025-12-01")
    [eintrag] = ohne["verjaehrung"]
    assert eintrag["ende"] == "2028-12-31"
    angelegt(sende(client, forderung_id, "zahlungen", datum="2025-05-01", betrag="100.00"))
    [mit] = lies(client, forderung_id, stichtag="2025-12-01")["verjaehrung"]
    assert mit["ende"] == "2028-05-01"
    assert any("Neubeginn vor dem Anfang" in g for g in mit["gruende"])


def test_bezahlte_teile_bestimmen_die_verjaehrung_nicht(client: TestClient) -> None:
    """Beispiel aus dem Review zu #246: Die Kosten sind bezahlt; ihr früheres Ende zählt nicht."""
    faellig: dict[str, object] = {
        "entstanden_am": "2022-03-01",
        "faellig_am": "2022-03-01",
        "zinsregeln": [],
    }
    forderung_id = neue_forderung(
        client,
        {"art": "hauptforderung", "betrag": "1000.00", **faellig},
        {"art": "kosten_vorgerichtlich", "betrag": "80.00", **faellig},
    )
    angelegt(sende(client, forderung_id, "zahlungen", datum="2024-02-14", betrag="80.00"))
    angelegt(sende(client, forderung_id, "zahlungen", datum="2025-11-10", betrag="500.00"))
    haupt, kosten = lies(client, forderung_id)["verjaehrung"]
    assert (haupt["ende"], haupt["erledigung"]) == ("2028-11-10", None)
    assert (kosten["ende"], kosten["erledigung"]) == (None, "bezahlt")
    assert kosten["gruende"] == []
    assert liste(client)[0]["verjaehrt_ab"] == "2028-11-10"
    angelegt(
        sende(
            client,
            forderung_id,
            "ereignisse",
            typ="erlass",
            datum="2025-12-01",
            umfang="betrag",
            betrag="500.00",
        )
    )
    assert lies(client, forderung_id)["zustand"] == "ausgeglichen"


def test_zurueckgegebene_zahlung_mindert_nichts(umgebung: Umgebung, client: TestClient) -> None:
    """P-17 bleibt offen: Sie steht ohne Buchung da und mindert den offenen Betrag nicht."""
    forderung_id = neue_forderung(client)
    vorher = haushaltssalden(umgebung)
    angelegt(
        sende(
            client,
            forderung_id,
            "ereignisse",
            typ="zahlung",
            datum="2026-02-01",
            zurueckgegeben=True,
        )
    )
    daten = lies(client, forderung_id)
    assert daten["berechnung"]["offen"] == "500.00"
    assert [e["typ"] for e in daten["ereignisse"]] == ["zahlung_zurueckgegeben"]
    assert haushaltssalden(umgebung) == vorher


# --- Eingaben ---------------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("aenderung", "meldung"),
    [
        ({"betrag": "0.00"}, "größer als null"),
        ({"betrag": "1.005"}, "zwei Nachkommastellen"),
        (
            {"entstanden_am": "2999-01-01", "faellig_am": None},
            "darf nicht in der Zukunft liegen. Heute ist der ",
        ),
        ({"faellig_am": "2025-01-01"}, "liegt vor dem Tag der Entstehung"),
        ({"art": "nebenforderung_unaufgeteilt"}, "Diese Art gibt es"),
        (
            {"art": "zinsen", "zinsregeln": [{"typ": "fest", "satz": "4", "ab": "2025-03-01"}]},
            "nie verzinslich",
        ),
    ],
)
def test_ungueltiger_bestandteil(
    umgebung: Umgebung, client: TestClient, aenderung: dict[str, object], meldung: str
) -> None:
    antwort = client.post(
        f"{F}/forderungen",
        json={"schuldner": SCHULDNER, "bezeichnung": "x", "bestandteile": [HAUPT | aenderung]},
    )
    assert antwort.status_code == 422
    assert meldung in antwort.json()["detail"]
    assert client.get(f"{F}/schuldner").json() == []


@pytest.mark.parametrize(
    "ereignis",
    [
        {"typ": "zahlung", "datum": "2025-05-01"},
        {"typ": "akte_ruht", "datum": "2025-05-01"},
        {"typ": "ratenplan_vereinbart", "datum": "2025-05-01"},
        {"typ": "anerkenntnis", "datum": "2999-05-01"},
        {"typ": "anerkenntnis", "datum": "2025-05-01", "gericht_land": "NI"},
        {
            "typ": "erlass",
            "datum": "2025-05-01",
            "umfang": "betrag",
            "betrag": "1.00",
            "bestandteile": ["Zinsen"],
        },
    ],
)
def test_ungueltiges_ereignis(client: TestClient, ereignis: dict[str, object]) -> None:
    forderung_id = neue_forderung(client)
    assert sende(client, forderung_id, "ereignisse", **ereignis).status_code == 422
    assert lies(client, forderung_id)["ereignisse"] == []


@pytest.mark.parametrize("regel", ["bgb_497"])
def test_regel_fuer_verbraucherdarlehen_gibt_es_nicht(client: TestClient, regel: str) -> None:
    antwort = client.post(
        f"{F}/forderungen",
        json={
            "schuldner": SCHULDNER,
            "bezeichnung": "x",
            "bestandteile": [HAUPT],
            "vorgaben": {"anrechnung": regel},
        },
    )
    assert antwort.status_code == 422


def test_schuldner_gehoert_zur_forderung(client: TestClient) -> None:
    forderung_id = neue_forderung(client)
    [schuldner] = client.get(f"{F}/schuldner").json()
    assert client.delete(f"{F}/schuldner/{schuldner['id']}").status_code == 409
    for werte in ({}, {"schuldner_id": schuldner["id"], "schuldner": SCHULDNER}):
        antwort = client.post(
            f"{F}/forderungen", json={"bezeichnung": "x", "bestandteile": [HAUPT], **werte}
        )
        assert antwort.status_code == 422
    neu = client.post(f"{F}/schuldner", json={"name": "Moritz Beispiel"}).json()["id"]
    antwort = client.put(
        f"{F}/forderungen/{forderung_id}",
        json={
            "schuldner_id": neu,
            "bezeichnung": "Darlehen Roller",
            "vorgaben": {"p01": "verschieben"},
        },
    )
    assert antwort.status_code == 204, antwort.text
    daten = lies(client, forderung_id)
    assert (daten["schuldner"]["name"], daten["bezeichnung"], daten["vorgaben"]["p01"]) == (
        "Moritz Beispiel",
        "Darlehen Roller",
        "verschieben",
    )
    assert client.delete(f"{F}/schuldner/{schuldner['id']}").status_code == 204
    antwort = client.put(
        f"{F}/schuldner/{neu}", json={"name": "Moritz Neu", "kontakt": "Telefon 1"}
    )
    assert antwort.status_code == 204
    assert lies(client, forderung_id)["schuldner"]["kontakt"] == "Telefon 1"


# --- Titel, Wiedervorlagen, Dokumente ---------------------------------------------------------


def test_titel_mit_ereignis(client: TestClient) -> None:
    forderung_id = neue_forderung(client)
    titel = angelegt(
        sende(
            client,
            forderung_id,
            "titel",
            art="vollstreckungsbescheid",
            stelle="Amtsgericht Musterstadt",
            aktenzeichen="11 B 1/25",
            land="NI",
            erlassen_am="2025-08-01",
        )
    )
    ereignis = angelegt(
        sende(
            client,
            forderung_id,
            "ereignisse",
            typ="zustellung_vollstreckungsbescheid",
            datum="2025-08-05",
            titel_id=titel,
            gericht_land="NI",
        )
    )
    daten = lies(client, forderung_id)
    assert daten["titel"][0]["aktenzeichen"] == "11 B 1/25"
    assert daten["ereignisse"][0]["titel_id"] == titel
    pfad = f"{F}/forderungen/{forderung_id}/titel/{titel}"
    assert client.delete(pfad).status_code == 409
    assert client.put(pfad, json={"art": "urteil"}).status_code == 204
    assert lies(client, forderung_id)["titel"][0]["stelle"] is None
    client.delete(f"{F}/forderungen/{forderung_id}/ereignisse/{ereignis}")
    assert client.delete(pfad).status_code == 204
    andere = neue_forderung(client)
    fremd = angelegt(sende(client, andere, "titel", art="urteil"))
    antwort = sende(
        client, forderung_id, "ereignisse", typ="rechtskraft", datum="2025-09-01", titel_id=fremd
    )
    assert antwort.status_code == 404


def test_wiedervorlagen(client: TestClient) -> None:
    forderung_id = neue_forderung(client)
    morgen = (heute() + timedelta(days=1)).isoformat()
    spaeter = (heute() + timedelta(days=9)).isoformat()
    eins = angelegt(
        sende(client, forderung_id, "wiedervorlagen", betreff="Nachfragen", faellig_am=morgen)
    )
    angelegt(sende(client, forderung_id, "wiedervorlagen", betreff="Prüfen", faellig_am=spaeter))
    assert liste(client)[0]["naechste_wiedervorlage"] == morgen
    pfad = f"{F}/forderungen/{forderung_id}/wiedervorlagen/{eins}"
    erledigt = {"betreff": "Nachfragen", "faellig_am": morgen, "erledigt_am": heute().isoformat()}
    assert client.put(pfad, json=erledigt).status_code == 204
    assert liste(client)[0]["naechste_wiedervorlage"] == spaeter
    assert [w["betreff"] for w in lies(client, forderung_id)["wiedervorlagen"]] == [
        "Prüfen",
        "Nachfragen",
    ]
    assert client.delete(pfad).status_code == 204
    assert len(lies(client, forderung_id)["wiedervorlagen"]) == 1


def lade_hoch(client: TestClient, forderung_id: str, name: str = "Vertrag.pdf") -> str:
    return angelegt(
        client.post(
            f"{F}/forderungen/{forderung_id}/dokumente",
            content=PDF,
            headers={
                "content-type": "application/octet-stream",
                "X-Dateiname": f"UTF-8''{name}",
            },
        )
    )


def test_dokumente(umgebung: Umgebung, client: TestClient) -> None:
    forderung_id, andere = neue_forderung(client), neue_forderung(client)
    dokument = lade_hoch(client, forderung_id)
    pfad = f"{F}/forderungen/{forderung_id}/dokumente/{dokument}"
    angaben = {"bezeichnung": "Vertrag Fahrrad", "datum_schreiben": "2025-02-01"}
    assert client.put(f"{pfad}/schriftstueck", json=angaben).status_code == 204
    [eintrag] = lies(client, forderung_id)["dokumente"]
    assert (eintrag["dateiname"], eintrag["bezeichnung"], eintrag["entwurf"]) == (
        "Vertrag.pdf",
        "Vertrag Fahrrad",
        False,
    )
    datei = client.get(f"{pfad}/inhalt")
    assert datei.content == PDF
    assert datei.headers["x-content-type-options"] == "nosniff"
    assert PDF not in b"".join(p.read_bytes() for p in umgebung.ablage.rglob("*") if p.is_file())
    fremd = f"{F}/forderungen/{andere}/dokumente/{dokument}"
    assert client.get(f"{fremd}/inhalt").status_code == 404
    assert client.delete(fremd).status_code == 404
    assert client.delete(pfad).status_code == 204
    assert lies(client, forderung_id)["dokumente"] == []


# --- Schreiben --------------------------------------------------------------------------------


def schreibe(client: TestClient, forderung_id: str, nummer: str, **werte: object) -> Any:
    return client.post(
        f"{F}/forderungen/{forderung_id}/schreiben/{nummer}",
        params={"format": "docx"},
        json={"absender": ANSCHRIFT, "empfaenger": ANSCHRIFT | {"name": "Max Muster"}, **werte},
    )


def test_forderungsaufstellung_als_word(client: TestClient) -> None:
    regel = {"typ": "fest", "satz": "4.00", "ab": "2025-03-01"}
    forderung_id = neue_forderung(client, HAUPT | {"zinsregeln": [regel]})
    angelegt(sende(client, forderung_id, "zahlungen", datum="2026-03-01", betrag="100.00"))
    vorbelegt = client.get(f"{F}/forderungen/{forderung_id}/schreiben").json()["empfaenger"]
    assert (vorbelegt["name"], vorbelegt["ort"]) == ("Max Muster", "Musterstadt")
    antwort = schreibe(client, forderung_id, "F-02", stichtag="2026-03-31")
    assert antwort.status_code == 200, antwort.text
    text = "\n".join(p.text for p in Document(io.BytesIO(antwort.content)).paragraphs)
    berechnung = lies(client, forderung_id, stichtag="2026-03-31")["berechnung"]
    offen = berechnung["offen"].replace(".", ",")
    assert f"Zusammen: {offen}\u00a0€" in text
    assert "01.03.2026: 100,00\u00a0€, angerechnet auf Zinsen 20" in text
    assert "4 % auf 500,00\u00a0€" in text


def test_zahlungserinnerung_nur_wenn_etwas_offen_ist(client: TestClient) -> None:
    forderung_id = neue_forderung(client)
    antwort = schreibe(client, forderung_id, "F-01", zahlbar_bis="2026-12-31", zahlungsweg="IBAN 1")
    assert antwort.status_code == 200, antwort.text
    text = "\n".join(p.text for p in Document(io.BytesIO(antwort.content)).paragraphs)
    assert "noch 500,00\u00a0€ offen" in text
    assert "bis zum 31.12.2026" in text
    angelegt(sende(client, forderung_id, "zahlungen", datum="2025-05-01", betrag="500.00"))
    assert schreibe(client, forderung_id, "F-01").status_code == 409
    assert schreibe(client, forderung_id, "F-02").status_code == 200


def test_pdf_ohne_dienst(client: TestClient) -> None:
    forderung_id = neue_forderung(client)
    antwort = client.post(
        f"{F}/forderungen/{forderung_id}/schreiben/F-01",
        json={"absender": ANSCHRIFT, "empfaenger": ANSCHRIFT},
    )
    assert antwort.status_code == 503


# --- Austausch (E-72) -------------------------------------------------------------------------

QUELLE = "forderungen.forderung"


def verknuepfe(
    client: TestClient, umsatz_id: str, ziel: str, betrag: str, buchung_id: str | None = None
) -> Any:
    return client.post(
        f"{K}/umsaetze/{umsatz_id}/verknuepfung",
        json={
            "quelle": QUELLE,
            "teile": [{"ziel": ziel, "betrag": betrag, "buchung_id": buchung_id}],
        },
    )


def test_gutschrift_wird_zahlung_ohne_doppelzaehlung(
    umgebung: Umgebung, client: TestClient
) -> None:
    forderung_id = neue_forderung(client)
    konto_id = neues_konto(client)
    umsatz = neuer_umsatz(client, konto_id, "100.00", gegenueber="MAX MUSTER")
    assert forderung_id in client.get(f"{K}/umsaetze/{umsatz}/vorschlaege").text
    antwort = verknuepfe(client, umsatz, forderung_id, "100.00")
    assert antwort.status_code == 204, antwort.text
    daten = lies(client, forderung_id)
    assert daten["berechnung"]["offen"] == "400.00"
    assert [e["datum"] for e in daten["ereignisse"]] == ["2025-02-03"]
    salden = haushaltssalden(umgebung)
    assert konto(client, konto_id)["stand"] == "1100.00"
    assert salden.get("konten.einnahmen", Decimal(0)) == 0
    assert salden["forderungen.zahlungen"] == Decimal(-100)
    belastung = neuer_umsatz(client, konto_id, "-100.00")
    assert verknuepfe(client, belastung, forderung_id, "100.00").status_code == 422


def test_vermoegenslage_und_zahlungsplan(client: TestClient) -> None:
    """Der offene Betrag steht bei „Vermögen und Schulden“; Raten sind erwartete Eingänge."""
    forderung_id = neue_forderung(client)
    zeilen = client.get("/api/vermoegen").json()["zeilen"]
    assert ("Eigene Forderungen", "500.00") in [(z["name"], z["betrag"]) for z in zeilen]
    angelegt(
        sende(
            client,
            forderung_id,
            "ereignisse",
            typ="ratenplan_vereinbart",
            datum=heute().isoformat(),
            rate="50.00",
        )
    )
    assert lies(client, forderung_id)["laufende_rate"] == "50.00"
    einstellung = client.get("/api/liquiditaet/einstellung")
    assert einstellung.status_code == 200, einstellung.text
    [quelle] = [q for q in einstellung.json()["quellen"] if q["kennung"] == "forderungen.eingaenge"]
    assert quelle["eingeschaltet"] is False  # Erwartete Eingänge sind anfangs aus (E-69).


# --- Rechte, Verschlüsselung, Audit-Log -------------------------------------------------------


@pytest.mark.parametrize("betriebsart", ["haushalt_gemeinsam", "haushalt_getrennt"])
def test_nur_der_eigentuemer_sieht_etwas(umgebung: Umgebung, betriebsart: str) -> None:
    client = umgebung.client
    zu_zweit(client, betriebsart)
    als(client, ANMELDENAME)
    forderung_id = neue_forderung(client)
    dokument = lade_hoch(client, forderung_id)
    [schuldner] = client.get(f"{F}/schuldner").json()
    als(client, GAST)
    assert liste(client) == []
    assert client.get(f"{F}/schuldner").json() == []
    pfad = f"{F}/forderungen/{forderung_id}"
    assert client.get(pfad).status_code == 404
    assert client.get(f"{pfad}/dokumente/{dokument}/inhalt").status_code == 404
    assert client.get(f"{pfad}/schreiben").status_code == 404
    assert client.post(f"{pfad}/irrtuemlich").status_code == 404
    assert (
        sende(client, forderung_id, "zahlungen", datum="2025-05-01", betrag="1.00").status_code
        == 404
    )
    assert client.delete(f"{F}/schuldner/{schuldner['id']}").status_code == 404
    antwort = client.post(
        f"{F}/forderungen",
        json={"schuldner_id": schuldner["id"], "bezeichnung": "x", "bestandteile": [HAUPT]},
    )
    assert antwort.status_code == 404
    assert "Eigene Forderungen" not in client.get("/api/vermoegen").text
    umsatz = neuer_umsatz(client, neues_konto(client), "100.00", gegenueber="Max Muster")
    assert verknuepfe(client, umsatz, forderung_id, "100.00").status_code == 404
    assert forderung_id not in client.get(f"{K}/umsaetze/{umsatz}/vorschlaege").text


def test_schluesselwechsel_beim_entfernen_einer_person(umgebung: Umgebung) -> None:
    """Der neue DEK öffnet alle Texte; Forderungen der entfernten Person sieht niemand (E-54)."""
    zu_dritt(umgebung)
    client = umgebung.client
    forderung_id = neue_forderung(client, HAUPT | {"bezeichnung": "Teil eins"}, notiz="geheim")
    angelegt(sende(client, forderung_id, "titel", art="urteil", stelle="Amtsgericht"))
    dokument = lade_hoch(client, forderung_id)
    als(client, "jonas")
    fremd = neue_forderung(client)
    als(client, ANMELDENAME)
    vorher = lies(client, forderung_id)
    assert entferne(client, "jonas").status_code in {200, 204}
    als(client, ANMELDENAME)
    nachher = lies(client, forderung_id)
    assert nachher == vorher
    assert client.get(f"{F}/forderungen/{forderung_id}/dokumente/{dokument}/inhalt").content == PDF
    assert client.get(f"{F}/forderungen/{fremd}").status_code == 404


def test_texte_verschluesselt_und_nicht_im_protokoll(
    umgebung: Umgebung, client: TestClient, caplog: pytest.LogCaptureFixture
) -> None:
    caplog.set_level(logging.DEBUG)
    geheim = ["Max Muster", "Darlehen Fahrrad", "Teil eins", "Amtsgericht", "Nachfragen", "Brief"]
    forderung_id = neue_forderung(client, HAUPT | {"bezeichnung": "Teil eins"})
    angelegt(sende(client, forderung_id, "titel", art="urteil", stelle="Amtsgericht"))
    angelegt(
        sende(client, forderung_id, "wiedervorlagen", betreff="Nachfragen", faellig_am="2027-01-01")
    )
    dokument = lade_hoch(client, forderung_id, "Scan.pdf")
    client.put(
        f"{F}/forderungen/{forderung_id}/dokumente/{dokument}/schriftstueck",
        json={"bezeichnung": "Brief"},
    )
    with umgebung.fabrik() as session:
        roh = b"".join(
            wert
            for modell in (
                Schuldner,
                ForderungZeile,
                ForderungBestandteil,
                ForderungTitel,
                ForderungWiedervorlage,
                ForderungDokument,
            )
            for zeile in session.scalars(select(modell))
            for wert in vars(zeile).values()
            if isinstance(wert, bytes)
        )
        # Das Audit-Log schreibt am Ende der Transaktion; in dieser hier vorgezogen.
        session.execute(text("SET CONSTRAINTS ALL IMMEDIATE"))
        eintraege = session.scalars(
            select(AuditEintrag).where(
                AuditEintrag.entitaet_typ.in_(["schuldner"])
                | AuditEintrag.entitaet_typ.like("forderung%")
            )
        ).all()
    assert roh
    protokoll = caplog.text + " ".join(str(e.felder) for e in eintraege)
    for wort in geheim:
        assert wort.encode() not in roh
        assert wort not in protokoll
    assert {e.entitaet_typ for e in eintraege} == {
        "schuldner",
        "forderung",
        "forderung_konto",
        "forderung_bestandteil",
        "forderung_titel",
        "forderung_wiedervorlage",
        "forderung_dokument",
    }
    assert uuid.UUID(forderung_id) in {e.entitaet_id for e in eintraege}
