# SPDX-License-Identifier: AGPL-3.0-or-later
"""Konten in fremder Währung über die Schnittstelle (Fachkonzept Kap. 4.2, 5.9, 8, 11.1; E-77).

Alle Namen, IBANs, Beträge und Wechselkurse sind erfunden. Die EZB ist ein nachgestellter Server
auf diesem Rechner; kein Test ruft die echte auf.
"""

import logging
from collections.abc import Iterator, Mapping
from datetime import date, timedelta
from decimal import Decimal
from pathlib import Path
from typing import Any, cast

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import Engine, func, select

from app.kern.ledger import Konto, Posting
from app.kern.wechselkurse import (
    EigenerWechselkurs,
    WechselkursStandZeile,
    WechselkursZeile,
    WechselkursZustimmung,
)
from app.kern.wechselkurse import ezb as kern_ezb
from app.kern.zeit import datum_text, heute
from tests.anmeldung import ANMELDENAME, richte_ein
from tests.api.test_austausch_api import neue_akte
from tests.api.test_kategorien_api import kategorien, monat, neue_kategorie, setze, umsatz
from tests.api.test_konten_api import (
    CSV_PROFIL,
    K,
    auszugsdatei,
    importiere,
    konten,
    konto,
    kontoangaben,
    neuer_umsatz,
    neues_konto,
    offene_umgebung,
    umsaetze,
)
from tests.api.test_rechte_api import GAST, als, zu_zweit
from tests.api.test_schluesselwechsel_api import Umgebung, entferne
from tests.api.test_verknuepfung_api import (
    QUELLE,
    RATE,
    loese,
    offene,
    verbinde,
    vorschlaege,
    zahlungen,
)
from tests.api.test_vorschau_api import lies, stelle_ein, wiederhole
from tests.kern.import_.test_camt053 import auszug, eintrag, saldo
from tests.kern.sprachmodell.anbieter import Server, als_json, ausgang, nachgestellter_anbieter
from tests.kern.wechselkurse.ezb import antwort as ezb_antwort

W = "/api/wechselkurse"
FREITAG = date(2025, 1, 31)
MONTAG = date(2025, 2, 3)
BIS = date(2025, 3, 10)
KURSE: Mapping[date, Mapping[str, str]] = {
    FREITAG: {"USD": "1.60", "GBP": "0.80", "JPY": "160"},
    MONTAG: {"USD": "1.25", "GBP": "0.80", "JPY": "150"},
    BIS: {"USD": "2.00", "GBP": "0.50", "JPY": "100"},
}


@pytest.fixture
def umgebung(app_engine: Engine, tmp_path: Path) -> Iterator[Umgebung]:
    with offene_umgebung(app_engine, tmp_path) as offen:
        yield offen


@pytest.fixture
def client(umgebung: Umgebung) -> TestClient:
    richte_ein(umgebung.client)
    return umgebung.client


@pytest.fixture
def geladen(umgebung: Umgebung) -> None:
    """Die Kurse der EZB sind bis ``BIS`` da."""
    with umgebung.fabrik() as session:
        session.add(WechselkursStandZeile(id=1, von=date(2024, 1, 1), bis=BIS, geladen_tag=BIS))
        for tag, kurse in KURSE.items():
            for waehrung, kurs in kurse.items():
                session.add(WechselkursZeile(tag=tag, waehrung=waehrung, kurs=Decimal(kurs)))
        session.commit()


def fremdes(client: TestClient, waehrung: str, stand: str = "100", **werte: object) -> str:
    return neues_konto(client, waehrung=waehrung, name=f"Konto {waehrung}", iban=None,
                       bekannter_stand=stand, **werte)  # fmt: skip


def salden(umgebung: Umgebung) -> dict[tuple[str, str], Decimal]:
    """Saldo je Rolle und Währung; je Währung ist die Summe null."""
    with umgebung.fabrik() as session:
        zeilen = session.execute(
            select(Konto.waehrung, Konto.rolle, func.sum(Posting.betrag))
            .join(Posting, Posting.konto_id == Konto.id)
            .group_by(Konto.waehrung, Konto.rolle)
        ).all()
    for waehrung in {w for w, _, _ in zeilen}:
        assert sum(b for w, _, b in zeilen if w == waehrung) == 0
    return {(w, r.removeprefix("konten.")): b for w, r, b in zeilen if b}


def trage_ein(client: TestClient, waehrung: str, tag: str, kurs: str) -> Any:
    return client.post(f"{W}/eigene", json={"waehrung": waehrung, "tag": tag, "kurs": kurs})


def guthaben(client: TestClient) -> tuple[str, str | None]:
    [zeile] = [
        z
        for z in client.get("/api/vermoegen").json()["zeilen"]
        if z["kennung"] == "konten.guthaben"
    ]
    return zeile["betrag"], zeile["hinweis"]


# --- Konten -------------------------------------------------------------------------------------


def test_konten_in_vier_waehrungen(umgebung: Umgebung, client: TestClient, geladen: None) -> None:
    """KWD kennt die EZB hier nicht: Der Stand steht da, fehlt aber sichtbar in der Summe."""
    neues_konto(client, bekannter_stand="10.00")
    for waehrung, stand in (("USD", "100.50"), ("GBP", "20"), ("JPY", "1500"), ("KWD", "7.125")):
        fremdes(client, waehrung, stand)
    zeilen = {k["waehrung"]: k for k in konten(client)}
    assert Decimal(zeilen["JPY"]["stand"]) == 1500
    assert Decimal(zeilen["KWD"]["stand"]) == Decimal("7.125")
    assert {w: k["umrechnung"] and k["umrechnung"]["betrag"] for w, k in zeilen.items()} == {
        "EUR": None,
        "USD": "50.25",
        "GBP": "40.00",
        "JPY": "15.00",
        "KWD": None,
    }
    assert zeilen["USD"]["umrechnung"] == {
        "betrag": "50.25",
        "kurs": "2",
        "tag": BIS.isoformat(),
        "eigener": False,
    }
    umgerechnet = f"umgerechnet zum Kurs vom {datum_text(BIS)}"
    assert guthaben(client) == ("115.25", f"bei 1 Konto fehlt der Wechselkurs, {umgerechnet}")
    assert salden(umgebung)["KWD", "bankkonto"] == Decimal("7.125")

    assert trage_ein(client, "KWD", "2025-03-01", "0.5").status_code == 201
    assert konto(client, zeilen["KWD"]["id"])["umrechnung"] == {
        "betrag": "14.25",
        "kurs": "0.5",
        "tag": "2025-03-01",
        "eigener": True,
    }
    assert guthaben(client) == (
        "129.50",
        f"umgerechnet zu Kursen vom 01.03.2025 bis {datum_text(BIS)}",
    )


@pytest.mark.parametrize(
    ("waehrung", "stand", "teil"),
    [
        ("JPY", "1.5", "JPY (Japanischer Yen) hat keine Nachkommastellen"),
        ("KWD", "1.2345", "höchstens drei Nachkommastellen"),
        ("USD", "1.234", "höchstens zwei Nachkommastellen"),
        ("XAU", "1", "kennt das Programm nicht"),
        ("usd", "1", "kennt das Programm nicht"),
    ],
)
def test_ungueltiges_konto(client: TestClient, waehrung: str, stand: str, teil: str) -> None:
    antwort = client.post(
        f"{K}/bankkonten", json=kontoangaben(waehrung=waehrung, bekannter_stand=stand)
    )
    assert (antwort.status_code, teil in antwort.json()["detail"]) == (422, True), antwort.text


def test_waehrung_steht_nach_dem_anlegen_fest(client: TestClient) -> None:
    dollar = fremdes(client, "USD")
    antwort = client.put(f"{K}/bankkonten/{dollar}", json=kontoangaben(waehrung="GBP"))
    assert antwort.status_code == 409
    assert "steht fest" in antwort.json()["detail"]
    geaendert = client.put(
        f"{K}/bankkonten/{dollar}", json=kontoangaben(waehrung="USD", bekannter_stand="7")
    )
    assert geaendert.status_code == 204
    assert (konto(client, dollar)["waehrung"], konto(client, dollar)["stand"]) == ("USD", "7.00")


# --- Umsätze und Monatsübersicht ----------------------------------------------------------------


def test_umsaetze_zum_kurs_des_buchungstags(client: TestClient, geladen: None) -> None:
    """Sonntag: Es gilt der Freitag. Ein Konto summiert in seiner Währung, alle in Euro."""
    dollar, dinar, euro = fremdes(client, "USD"), fremdes(client, "KWD"), neues_konto(client)
    sonntag = neuer_umsatz(client, dollar, "-16.00", buchungstag="2025-02-02")
    neuer_umsatz(client, dollar, "10.00")
    neuer_umsatz(client, dinar, "-1.500")
    neuer_umsatz(client, euro, "-1.00")
    zeile = umsatz(client, sonntag)
    assert (zeile["waehrung"], zeile["umrechnung"]) == (
        "USD",
        {"betrag": "-10.00", "kurs": "1.6", "tag": FREITAG.isoformat(), "eigener": False},
    )
    alle = umsaetze(client)
    assert (alle["waehrung"], alle["eingaenge"], alle["ausgaenge"], alle["umgerechnet"]) == (
        "EUR",
        "8.00",
        "-11.00",
        True,
    )
    [fehlt] = alle["ohne_kurs"]
    assert (fehlt["waehrung"], Decimal(fehlt["ausgaenge"])) == ("KWD", Decimal("-1.5"))
    eines = umsaetze(client, konto_id=dollar)
    assert (eines["waehrung"], eines["eingaenge"], eines["ausgaenge"]) == ("USD", "10.00", "-16.00")
    assert (eines["umgerechnet"], eines["ohne_kurs"]) == (False, [])
    leer = umsaetze(client, konto_id=dinar, von="2025-03-01")
    assert (leer["waehrung"], leer["anzahl"]) == ("KWD", 0)


def test_betrag_passt_zur_waehrung(client: TestClient) -> None:
    yen = fremdes(client, "JPY")
    antwort = client.post(
        f"{K}/bankkonten/{yen}/umsaetze", json={"buchungstag": "2025-02-03", "betrag": "-1.50"}
    )
    assert antwort.status_code == 422
    assert "JPY (Japanischer Yen) hat keine Nachkommastellen" in antwort.json()["detail"]
    ziel = neuer_umsatz(client, yen, "-3")
    kategorie = neue_kategorie(client, "Reise")
    geteilt = setze(client, ziel, (kategorie, "-1.5"), (neue_kategorie(client, "Essen"), "-1.5"))
    assert geteilt.status_code == 422


def test_monat_budget_und_was_fehlt(client: TestClient, geladen: None) -> None:
    dollar, dinar = fremdes(client, "USD"), fremdes(client, "KWD")
    reise = neue_kategorie(client, "Reise")
    client.put(
        f"{K}/kategorien/{reise}/budget", json={"ab_monat": "2025-01-01", "monatsbetrag": "20.00"}
    )
    # Je Teil gerundet: zweimal 0,10 USD sind zweimal 0,08 EUR.
    ab = neuer_umsatz(client, dollar, "-0.20")
    essen = neue_kategorie(client, "Essen")
    assert setze(client, ab, (reise, "-0.10"), (essen, "-0.10")).status_code == 204
    fremd = neuer_umsatz(client, dinar, "-2.000")
    assert setze(client, fremd, (reise, "-2.000")).status_code == 204
    uebersicht = monat(client, "2025-02-01")
    zeilen = {z["name"]: z for z in uebersicht["zeilen"]}
    assert (zeilen["Reise"]["betrag"], zeilen["Essen"]["betrag"]) == ("0.08", "0.08")
    assert zeilen["Reise"]["budget"]["rest"] == "19.92"
    [fehlt] = zeilen["Reise"]["ohne_kurs"]
    assert (fehlt["waehrung"], Decimal(fehlt["betrag"])) == ("KWD", 2)
    assert zeilen["Essen"]["ohne_kurs"] == []
    assert (uebersicht["ausgaben"], uebersicht["umgerechnet"], uebersicht["unvollstaendig"]) == (
        "0.16",
        True,
        True,
    )
    naechster = monat(client, "2025-03-01")
    assert (naechster["unvollstaendig"], naechster["vormonat_unvollstaendig"]) == (False, True)


def test_nur_ein_anderer_wechselkurs_ist_keine_einnahme(
    umgebung: Umgebung, client: TestClient, geladen: None
) -> None:
    dollar = fremdes(client, "USD", "100", bekannt_am="2025-01-01")
    assert konto(client, dollar)["umrechnung"]["betrag"] == "50.00"
    vorher = salden(umgebung)
    with umgebung.fabrik() as session:
        morgen = BIS + timedelta(days=1)
        session.add(WechselkursZeile(tag=morgen, waehrung="USD", kurs=Decimal("1.00")))
        session.get_one(WechselkursStandZeile, 1).bis = morgen
        session.commit()
    assert konto(client, dollar)["umrechnung"]["betrag"] == "100.00"
    assert salden(umgebung) == vorher
    for tag in ("2025-02-01", "2025-03-01"):
        assert (monat(client, tag)["zeilen"], monat(client, tag)["einnahmen"]) == ([], "0.00")


# --- Umtausch -----------------------------------------------------------------------------------


def tausche(client: TestClient, eins: str, zwei: str, **werte: object) -> Any:
    return client.post(f"{K}/umsaetze/{eins}/umbuchung", json={"gegenumsatz_id": zwei, **werte})


def test_umtausch_bucht_je_waehrung(umgebung: Umgebung, client: TestClient) -> None:
    """Ohne Wechselkurs: Gebucht werden nur die beiden Beträge der Bank."""
    euro, dollar = (
        neues_konto(client, bekannter_stand=None, bekannt_am=None),
        fremdes(client, "USD"),
    )
    ab = neuer_umsatz(client, euro, "-100.00")
    zu = neuer_umsatz(client, dollar, "112.34", buchungstag="2025-02-05")
    assert verbinde(client, zu, ab).status_code == 204
    assert salden(umgebung) == {
        ("EUR", "bankkonto"): Decimal(-100),
        ("EUR", "umtausch"): Decimal(100),
        ("USD", "bankkonto"): Decimal("212.34"),
        ("USD", "eroeffnung"): Decimal(-100),
        ("USD", "umtausch"): Decimal("-112.34"),
    }
    assert monat(client, "2025-02-01")["zeilen"] == []
    beide = {
        "abgang": "-100.00",
        "abgang_waehrung": "EUR",
        "zugang": "112.34",
        "zugang_waehrung": "USD",
        "gebuehr": None,
        "gebuehr_kategorie": None,
    }
    for eigener, anderer in ((ab, zu), (zu, ab)):
        zuordnung = umsatz(client, eigener)["zuordnung"]
        assert (zuordnung["art"], zuordnung["ist_umtausch"]) == ("umbuchung", True)
        assert (zuordnung["gegenumsatz_id"], zuordnung["umtausch"]) == (anderer, beide)
    assert loese(client, zu) == 204
    danach = salden(umgebung)
    assert (danach["EUR", "ausgaben"], danach["USD", "einnahmen"]) == (100, Decimal("-112.34"))
    assert not {r for _, r in danach} & {"umtausch"}


def test_umtausch_mit_gebuehr(umgebung: Umgebung, client: TestClient, geladen: None) -> None:
    """Die Gebühr steckt im Abgang und ist eine Ausgabe ihrer Kategorie."""
    dollar, yen = fremdes(client, "USD"), fremdes(client, "JPY")
    ab, zu = neuer_umsatz(client, dollar, "-51.25"), neuer_umsatz(client, yen, "6000")
    gebuehren = neue_kategorie(client, "Umtauschgebühr")
    gebuehr = {"betrag": "1.25", "kategorie_id": gebuehren}
    assert tausche(client, ab, zu, gebuehr=gebuehr).status_code == 204
    stand = salden(umgebung)
    assert (stand["USD", "umtausch"], stand["USD", "ausgaben"]) == (50, Decimal("1.25"))
    assert stand["JPY", "umtausch"] == -6000
    [zeile] = monat(client, "2025-02-01")["zeilen"]
    assert (zeile["name"], zeile["betrag"], zeile["umgerechnet"]) == (
        "Umtauschgebühr",
        "1.00",
        True,
    )
    umtausch = umsatz(client, zu)["zuordnung"]["umtausch"]
    assert (umtausch["gebuehr"], umtausch["gebuehr_kategorie"]) == ("1.25", "Umtauschgebühr")
    assert [u["id"] for u in umsaetze(client, kategorie_id=gebuehren)["umsaetze"]] == [ab]
    # Die Kategorie ist in Gebrauch, bis der Umtausch getrennt ist.
    assert kategorien(client)["Umtauschgebühr"]["benutzt"] is True
    assert client.delete(f"{K}/kategorien/{gebuehren}").status_code == 409
    assert loese(client, ab) == 204
    assert client.delete(f"{K}/kategorien/{gebuehren}").status_code == 204
    assert salden(umgebung)["USD", "ausgaben"] == Decimal("51.25")


@pytest.mark.parametrize(
    ("betraege", "gebuehr", "teil"),
    [
        (("-50.00", "-6000"), None, "in der anderen Richtung"),
        (("50.00", "6000"), None, "in der anderen Richtung"),
        (("-50.00", "6000"), "50.00", "kleiner als der Abgang"),
        (("-50.00", "6000"), "0", "größer als null"),
        (("-50.00", "6000"), "1.001", "höchstens zwei Nachkommastellen"),
        # Die Gebühr steht in der Währung des Abgangs, hier Yen.
        (("50.00", "-6000"), "1.50", "keine Nachkommastellen"),
    ],
)
def test_ungueltiger_umtausch(
    client: TestClient, betraege: tuple[str, str], gebuehr: str | None, teil: str
) -> None:
    eins = neuer_umsatz(client, fremdes(client, "USD"), betraege[0])
    zwei = neuer_umsatz(client, fremdes(client, "JPY"), betraege[1])
    werte = {
        "gebuehr": gebuehr
        and {"betrag": gebuehr, "kategorie_id": neue_kategorie(client, "Umtauschgebühr")}
    }
    antwort = tausche(client, eins, zwei, **werte)
    assert (antwort.status_code, teil in antwort.json()["detail"]) == (422, True), antwort.text


def test_gebuehr_nur_beim_umtausch_und_nur_als_ausgabe(client: TestClient) -> None:
    eins, zwei = neues_konto(client), neues_konto(client, name="Sparen", iban=None)
    ab, zu = neuer_umsatz(client, eins, "-5.00"), neuer_umsatz(client, zwei, "5.00")
    ausgabe, einnahme = neue_kategorie(client, "A"), neue_kategorie(client, "E", "einnahme")
    antwort = tausche(client, ab, zu, gebuehr={"betrag": "1", "kategorie_id": ausgabe})
    assert (antwort.status_code, "verschiedene Währungen" in antwort.json()["detail"]) == (
        422,
        True,
    )
    fremd = neuer_umsatz(client, fremdes(client, "USD"), "5.00")
    antwort = tausche(client, ab, fremd, gebuehr={"betrag": "1", "kategorie_id": einnahme})
    assert (antwort.status_code, "Kategorie für Ausgaben" in antwort.json()["detail"]) == (
        422,
        True,
    )


def test_vorschlag_fuer_einen_umtausch(client: TestClient, geladen: None) -> None:
    """100 EUR sind 125 USD. Bis 5 % Abweichung gilt der Vorschlag als sicher."""
    euro, dollar = neues_konto(client), fremdes(client, "USD")
    ab = neuer_umsatz(client, euro, "-100.00")
    weit = neuer_umsatz(client, dollar, "80.00")
    nah = neuer_umsatz(client, dollar, "121.00", buchungstag="2025-02-06")
    neuer_umsatz(client, dollar, "125.00", buchungstag="2025-02-09")  # sechs Tage
    neuer_umsatz(client, dollar, "-125.00")
    gefunden = vorschlaege(client, ab)["umbuchungen"]
    assert [(g["umsatz_id"], g["waehrung"], g["empfohlen"]) for g in gefunden] == [
        (nah, "USD", True),
        (weit, "USD", False),
    ]
    assert gefunden[0]["betrag"] == "121.00"
    assert [v["umsatz"]["id"] for v in offene(client)] == [ab]
    zweiter = neuer_umsatz(client, dollar, "126.00")
    assert [(g["umsatz_id"], g["empfohlen"]) for g in vorschlaege(client, ab)["umbuchungen"]] == [
        (zweiter, False),
        (nah, False),
        (weit, False),
    ]
    assert offene(client) == []


@pytest.mark.parametrize(
    ("dollar_betrag", "empfohlen"),
    # 94,80 €, 95,00 €, 105,26 € und 105,32 €; gemessen am größeren der beiden Werte.
    [("118.50", False), ("118.75", True), ("131.57", True), ("131.65", False)],
)
def test_vorauswahl_eines_umtauschs_bis_fuenf_prozent(
    client: TestClient, geladen: None, dollar_betrag: str, *, empfohlen: bool
) -> None:
    ab = neuer_umsatz(client, neues_konto(client), "-100.00")
    neuer_umsatz(client, fremdes(client, "USD"), dollar_betrag)
    assert [g["empfohlen"] for g in vorschlaege(client, ab)["umbuchungen"]] == [empfohlen]


def test_umtausch_ohne_kurs_ohne_vorauswahl(client: TestClient) -> None:
    ab = neuer_umsatz(client, neues_konto(client), "-100.00")
    zu = neuer_umsatz(client, fremdes(client, "KWD"), "33.500")
    [einziger] = vorschlaege(client, ab)["umbuchungen"]
    assert (einziger["umsatz_id"], einziger["empfohlen"]) == (zu, False)


def test_gleicher_betrag_in_anderer_waehrung_ist_keine_umbuchung(
    client: TestClient, geladen: None
) -> None:
    ab = neuer_umsatz(client, neues_konto(client), "-100.00")
    neuer_umsatz(client, fremdes(client, "USD"), "100.00")
    assert [g["empfohlen"] for g in vorschlaege(client, ab)["umbuchungen"]] == [False]


# --- Zahlungen an andere Module -----------------------------------------------------------------


def test_zahlung_auf_eine_akte_in_euro(
    umgebung: Umgebung, client: TestClient, geladen: None
) -> None:
    akte_id = neue_akte(client)
    ab = neuer_umsatz(client, fremdes(client, "USD"), "-62.50", **RATE)
    [vorschlag] = vorschlaege(client, ab)["zahlungen"]
    assert (vorschlag["ziel"], vorschlag["empfohlen"]) == (akte_id, True)

    def verknuepfe(euro: str | None, teil: str) -> Any:
        teile = [{"ziel": akte_id, "betrag": teil}]
        eingabe = {"quelle": QUELLE, "teile": teile, "euro_betrag": euro}
        return client.post(f"{K}/umsaetze/{ab}/verknuepfung", json=eingabe)

    for euro, teil, meldung in (
        (None, "50.00", "wie er in der Abrechnung steht"),
        ("0", "50.00", "größer als null"),
        ("49.505", "49.505", "mehr als zwei Nachkommastellen"),
    ):
        antwort = verknuepfe(euro, teil)
        assert (antwort.status_code, meldung in antwort.json()["detail"]) == (422, True), euro
    assert verknuepfe("49.50", "50.00").status_code in (409, 422)
    assert verknuepfe("49.50", "49.50").status_code == 204
    assert zahlungen(client, akte_id) == [("2025-02-03", "49.50")]
    # „Externe Mittel“ gleicht sich über Währungsgrenzen nicht aus.
    stand = salden(umgebung)
    assert stand["USD", "kern.externe_mittel"] == Decimal("62.50")
    assert stand["EUR", "kern.externe_mittel"] == Decimal("-49.50")
    assert konto(client, umsatz(client, ab)["bankkonto_id"])["stand"] == "37.50"
    assert umsatz(client, ab)["zuordnung"]["euro_betrag"] == "49.50"
    [zeile] = monat(client, "2025-02-01")["verknuepft"]
    assert (zeile["richtung"], zeile["betrag"]) == ("ausgabe", "49.50")
    assert loese(client, ab) == 204
    assert salden(umgebung)["USD", "ausgaben"] == Decimal("62.50")


def test_schon_erfasste_zahlung_findet_der_betrag_laut_abrechnung(
    client: TestClient, geladen: None
) -> None:
    akte_id = neue_akte(client)
    euro = neuer_umsatz(client, neues_konto(client), "-49.50", **RATE)
    eingabe = {"quelle": QUELLE, "teile": [{"ziel": akte_id, "betrag": "49.50"}]}
    assert client.post(f"{K}/umsaetze/{euro}/verknuepfung", json=eingabe).status_code == 204
    assert loese(client, euro) == 204  # die Zahlung auf die Akte bleibt
    ab = neuer_umsatz(client, fremdes(client, "USD"), "-62.50", **RATE)
    pfad = f"{K}/umsaetze/{ab}/vorschlaege"
    genau = client.post(pfad, json={"euro_betrag": "49.50"}).json()["zahlungen"]
    [erfasst] = [v for v in genau if v["buchung_id"]]
    teil = {"ziel": akte_id, "betrag": "49.50", "buchung_id": erfasst["buchung_id"]}
    eingabe = {"quelle": QUELLE, "euro_betrag": "49.50", "teile": [teil]}
    assert client.post(f"{K}/umsaetze/{ab}/verknuepfung", json=eingabe).status_code == 204
    assert zahlungen(client, akte_id) == [("2025-02-03", "49.50")]
    assert client.post(
        f"{K}/umsaetze/{euro}/vorschlaege", json={"euro_betrag": "1"}
    ).status_code == (422)


# --- Liquidität ---------------------------------------------------------------------------------


def test_startbestand_nur_mit_kurs(client: TestClient, geladen: None) -> None:
    fremdes(client, "USD", "100")
    dinar = fremdes(client, "KWD", "5")
    bestaende = {b["bezeichnung"]: b for b in lies(client, "einstellung")["geldbestaende"]}
    assert {n: b["betrag"] for n, b in bestaende.items()} == {
        "Konto USD (USD)": "50.00",
        "Konto KWD (KWD)": None,
    }
    kennungen = [b["kennung"] for b in bestaende.values()]
    abgelehnt = stelle_ein(client, geldbestaende=kennungen)
    assert (abgelehnt.status_code, "fehlt der Wechselkurs" in abgelehnt.json()["detail"]) == (
        422,
        True,
    )
    trage_ein(client, "KWD", "2025-01-01", "0.5")
    assert stelle_ein(client, geldbestaende=kennungen).status_code == 204
    assert lies(client, "vorschau")["startbestand"] == "60.00"
    # Fällt der Kurs weg, bleibt die Wahl; der Betrag fehlt mit Hinweis.
    [eigener] = client.get(W).json()["eigene"]
    client.delete(f"{W}/eigene/{eigener['id']}")
    v = lies(client, "vorschau")
    assert (v["startbestand"], v["bestaende_ohne_kurs"], v["fehlende_bestaende"]) == ("50.00", 1, 0)
    assert stelle_ein(client, geldbestaende=kennungen, puffer="1").status_code == 204
    assert konto(client, dinar)["umrechnung"] is None


def test_regelzahlung_in_euro(client: TestClient, geladen: None) -> None:
    dollar = fremdes(client, "USD", bekannt_am="2019-12-31")
    dinar = fremdes(client, "KWD", bekannt_am="2019-12-31")
    wiederhole(client, dollar, "-30.00", "Beispiel Software Inc")
    wiederhole(client, dinar, "-30.000", "Muster Kuwait")
    [vorschlag] = lies(client, "posten/vorschlaege")
    assert (vorschlag["bezeichnung"], vorschlag["betrag"], vorschlag["schwankt"]) == (
        "Beispiel Software Inc",
        "15.00",
        True,
    )


# --- Einlesen -----------------------------------------------------------------------------------


def mit_waehrung(client: TestClient) -> str:
    antwort = client.post(
        "/api/import/csv-profile", json=CSV_PROFIL | {"spalte_waehrung": "Währung"}
    )
    assert antwort.status_code == 201, antwort.text
    return antwort.json()["id"]


def csv(*zeilen: str) -> bytes:
    return "\n".join(["Buchung;Betrag;Zweck;Name;IBAN;Währung", *zeilen]).encode()


def vorschau(client: TestClient, konto_id: str, daten: bytes, **angaben: Any) -> Any:
    return client.post(f"{K}/auszuege/vorschau", json=auszugsdatei(konto_id, daten, **angaben))


def test_csv_mit_waehrung(client: TestClient) -> None:
    csv_datei = {"profil_id": mit_waehrung(client)}
    dinar = fremdes(client, "KWD")
    daten = csv("03.02.2025;-1,250;Eins;Muster;;KWD", "04.02.2025;2,000;Zwei;Muster;; kwd ")
    gezeigt = vorschau(client, dinar, daten, **csv_datei)
    assert gezeigt.status_code == 200, gezeigt.text
    [im_auszug] = gezeigt.json()["konten"]
    assert (im_auszug["waehrung"], im_auszug["konto_id"]) == ("KWD", dinar)
    assert importiere(client, dinar, daten, **csv_datei).status_code == 201
    assert Decimal(konto(client, dinar)["stand"]) == Decimal("100.75")


def test_andere_waehrung_wird_ein_unterkonto(client: TestClient) -> None:
    """Kap. 8 (E-78): Ein Konto hat eine Währung; was in einer anderen steht, bekommt ein eigenes
    darunter."""
    profil = mit_waehrung(client)
    euro = neues_konto(client)
    daten = csv("03.02.2025;-1;E;M;;EUR", "03.02.2025;-2,50;E;M;;USD", "04.02.2025;4;E;M;;USD")
    im_euro, im_dollar = vorschau(client, euro, daten, profil_id=profil).json()["konten"]
    assert (im_euro["konto_id"], im_euro["plan"]["neu"]) == (euro, 1)
    assert (im_dollar["wahl"], im_dollar["unter_id"], im_dollar["waehrung"]) == ("neu", euro, "USD")
    antwort = importiere(client, euro, daten, profil_id=profil)
    assert antwort.status_code == 201, antwort.text
    [dollar] = [k for k in konten(client) if k["id"] != euro]
    assert (dollar["hauptkonto_id"], dollar["waehrung"], dollar["stand"]) == (euro, "USD", "1.50")
    assert konto(client, euro)["stand"] == "999.00"
    # Beim nächsten Mal gilt es als bekannt.
    naechste = csv("05.02.2025;-1;E;M;;EUR", "05.02.2025;-1,50;E;M;;USD")
    gezeigt = vorschau(client, euro, naechste, profil_id=profil).json()["konten"]
    assert [k["konto_id"] for k in gezeigt] == [euro, dollar["id"]]


def test_konto_in_anderer_waehrung_laesst_sich_nicht_waehlen(client: TestClient) -> None:
    profil, euro = mit_waehrung(client), neues_konto(client)
    datei = auszugsdatei(euro, csv("03.02.2025;-1;E;M;;USD"), profil_id=profil)
    datei["entscheidungen"] = [{"nummer": 1, "wahl": "vorhanden", "konto_id": euro}]
    antwort = client.post(f"{K}/auszuege", json=datei)
    assert (antwort.status_code, umsaetze(client)["anzahl"]) == (422, 0)


@pytest.mark.parametrize(
    ("zelle", "teil"), [("", "fehlt die Währung"), ("Taler", "kein Kürzel einer Währung")]
)
def test_unlesbare_waehrung_nennt_zeile_und_spalte(
    client: TestClient, zelle: str, teil: str
) -> None:
    csv_datei = {"profil_id": mit_waehrung(client)}
    daten = csv("03.02.2025;-1;E;M;;EUR", f"03.02.2025;-1;E;M;;{zelle}")
    detail = vorschau(client, neues_konto(client), daten, **csv_datei).json()["detail"]
    assert detail.startswith("Zeile 3: In der Spalte „Währung“")
    assert (teil in detail, "Taler" in detail) == (True, False)


def test_ohne_waehrungsspalte_gilt_die_des_kontos(client: TestClient) -> None:
    profil = client.post("/api/import/csv-profile", json=CSV_PROFIL).json()["id"]
    yen = fremdes(client, "JPY")
    csv_datei = {"profil_id": profil}
    assert importiere(client, yen, csv("03.02.2025;-90;E;M;;"), **csv_datei).status_code == 201
    assert Decimal(konto(client, yen)["stand"]) == 10
    zu_genau = importiere(client, yen, csv("03.02.2025;-90,5;E;M;;"), **csv_datei)
    assert (zu_genau.status_code, "Nachkommastellen" in zu_genau.json()["detail"]) == (422, True)
    assert "90,5" not in zu_genau.json()["detail"]


def test_camt_in_fremder_waehrung(client: TestClient) -> None:
    daten = auszug(saldo("80.00", tag="2025-02-03"), eintrag(betrag="20.00")).replace(
        b'Ccy="EUR"', b'Ccy="USD"'
    )
    dollar = fremdes(client, "USD")
    [gezeigt] = vorschau(client, dollar, daten).json()["konten"]
    assert (gezeigt["plan"]["schlusssaldo"], gezeigt["plan"]["abweichung"]) == ("80.00", None)
    assert importiere(client, dollar, daten).status_code == 201


def test_zahlungen_auf_akten_nur_aus_dateien_in_euro(client: TestClient) -> None:
    antwort = client.post(
        "/api/import/laeufe",
        params={"dateiformat": "camt053"},
        content=auszug(eintrag()).replace(b'Ccy="EUR"', b'Ccy="USD"'),
        headers={"content-type": "application/octet-stream"},
    )
    assert (antwort.status_code, "fremder Währung" in antwort.json()["detail"]) == (422, True)


# --- Wechselkurse laden -------------------------------------------------------------------------


@pytest.fixture
def ezb(umgebung: Umgebung, monkeypatch: pytest.MonkeyPatch) -> Iterator[Server]:
    with nachgestellter_anbieter() as server:
        cast("FastAPI", umgebung.client.app).state.ausgang = ausgang()
        monkeypatch.setattr(kern_ezb, "ADRESSE", f"http://ezb.test:{server.port}/")
        monkeypatch.setattr("app.module.konten.api.wechselkurse.heute", lambda: BIS)
        yield server


# Die Datei der EZB reicht 90 Tage zurück.
TAFEL = {"2024-12-12": {"USD": "1.70"}} | {t.isoformat(): kurse for t, kurse in KURSE.items()}


def lade(client: TestClient, *, von_selbst: bool = False) -> Any:
    return client.post(f"{K}/wechselkurse/abruf", json={"von_selbst": von_selbst})


def test_laden_nur_mit_zustimmung_und_fremdem_konto(
    client: TestClient, ezb: Server, caplog: pytest.LogCaptureFixture
) -> None:
    neues_konto(client)
    assert client.put(f"{W}/zustimmung").json()["zugestimmt"] is True
    assert lade(client).json() == {"neu": False, "meldung": None}
    dollar = fremdes(client, "USD", "100")
    neuer_umsatz(client, dollar, "-3.17")
    assert client.delete(f"{W}/zustimmung").json()["zugestimmt"] is False
    assert lade(client).status_code == 409
    assert ezb.anfragen == []

    client.put(f"{W}/zustimmung")
    ezb.antwortet(ezb_antwort(TAFEL))
    with caplog.at_level(logging.DEBUG):
        assert lade(client, von_selbst=True).json() == {"neu": True, "meldung": None}
    [anfrage] = ezb.anfragen
    for geheim in ("USD", "3.17", "Konto"):
        assert geheim not in f"{anfrage.pfad} {anfrage.kopf} {anfrage.koerper}"
        assert geheim not in caplog.text
    assert client.get(W).json()["bis"] == BIS.isoformat()
    assert konto(client, dollar)["umrechnung"]["kurs"] == "2"
    assert lade(client).json() == {"neu": False, "meldung": None}
    assert len(ezb.anfragen) == 1


def test_ezb_nicht_erreichbar(client: TestClient, ezb: Server) -> None:
    """Von selbst nur einmal am Tag, auf Knopfdruck wieder."""
    fremdes(client, "USD")
    client.put(f"{W}/zustimmung")
    ezb.antwortet(als_json({}, 503))
    antwort = lade(client, von_selbst=True).json()
    assert (antwort["neu"], "nicht abrufbar" in antwort["meldung"]) == (False, True)
    assert lade(client, von_selbst=True).json() == {"neu": False, "meldung": None}
    assert len(ezb.anfragen) == 1
    ezb.antwortet(ezb_antwort(TAFEL))
    assert lade(client).json()["neu"] is True


def test_aelterer_umsatz_laedt_nach(client: TestClient, ezb: Server) -> None:
    dollar = fremdes(client, "USD", bekannt_am="2020-01-01")
    client.put(f"{W}/zustimmung")
    ezb.antwortet(ezb_antwort(TAFEL))
    lade(client)
    alt = neuer_umsatz(client, dollar, "-3.00", buchungstag="2023-05-03")
    assert umsatz(client, alt)["umrechnung"] is None
    ezb.antwortet(ezb_antwort(TAFEL | {"2023-05-02": {"USD": "1.5"}}))
    assert lade(client).json() == {"neu": True, "meldung": None}
    assert [a.pfad for a in ezb.anfragen][-1] == "/eurofxref-hist.xml"
    assert umsatz(client, alt)["umrechnung"]["betrag"] == "-2.00"


# --- Eigene Kurse -------------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("waehrung", "tag", "kurs", "teil"),
    [
        ("EUR", "2025-02-03", "1", "fremde Währung"),
        ("XYZ", "2025-02-03", "1", "fremde Währung"),
        ("KWD", (heute() + timedelta(days=1)).isoformat(), "1", "Zukunft"),
        ("KWD", "2025-02-03", "0", "größer als null"),
        ("KWD", "2025-02-03", "0.123456789", "acht nach dem Komma"),
        ("USD", "2025-02-02", "1", "Kurs der Europäischen Zentralbank"),
    ],
)
def test_ungueltiger_eigener_kurs(
    client: TestClient, geladen: None, waehrung: str, tag: str, kurs: str, teil: str
) -> None:
    antwort = trage_ein(client, waehrung, tag, kurs)
    assert (antwort.status_code, teil in antwort.json()["detail"]) == (422, True), antwort.text
    assert client.get(W).json()["eigene"] == []


def test_eigener_kurs_wird_am_selben_tag_ersetzt(client: TestClient) -> None:
    trage_ein(client, "KWD", "2025-02-03", "0.3")
    trage_ein(client, "KWD", "2025-02-03", "0.4")
    [kurs] = trage_ein(client, "KWD", "2025-02-01", "0.5").json()["eigene"][:1]
    assert (kurs["tag"], kurs["kurs"]) == ("2025-02-03", "0.4")
    assert len(client.get(W).json()["eigene"]) == 2


def test_kurse_und_zustimmung_gelten_nur_fuer_die_person(umgebung: Umgebung) -> None:
    """Auf einem für alle sichtbaren Konto rechnet jede Person mit ihren eigenen Kursen."""
    client = umgebung.client
    zu_zweit(client, "haushalt_gemeinsam")
    dinar = fremdes(client, "KWD", "5", sichtbar=True)
    trage_ein(client, "KWD", "2025-01-01", "0.5")
    client.put(f"{W}/zustimmung")
    [kurs] = client.get(W).json()["eigene"]
    als(client, GAST)
    fremd = client.get(W).json()
    assert (fremd["zugestimmt"], fremd["eigene"]) == (False, [])
    assert konto(client, dinar)["umrechnung"] is None
    assert client.delete(f"{W}/eigene/{kurs['id']}").status_code == 404
    trage_ein(client, "KWD", "2025-01-01", "0.25")
    client.put(f"{W}/zustimmung")
    assert konto(client, dinar)["umrechnung"]["betrag"] == "20.00"
    als(client, ANMELDENAME)
    assert konto(client, dinar)["umrechnung"]["betrag"] == "10.00"

    assert entferne(client, GAST).status_code < 300
    with umgebung.fabrik() as session:
        for tabelle in (EigenerWechselkurs, WechselkursZustimmung):
            assert session.scalar(select(func.count()).select_from(tabelle)) == 1
