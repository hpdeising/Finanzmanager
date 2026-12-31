# SPDX-License-Identifier: AGPL-3.0-or-later
"""Konten, Umsätze und Import in ein eigenes Konto über die Schnittstelle (Fachkonzept Kap. 4.2,
4.3, 4.5, 8, 11.1; E-68, E-72).

Jeder Test läuft in einer äußeren Transaktion, die am Ende zurückgerollt wird. Alle Namen, IBANs
und Beträge sind erfunden.
"""

import logging
import uuid
from base64 import b64encode
from collections.abc import Generator, Iterator
from contextlib import contextmanager
from datetime import date, timedelta
from decimal import Decimal
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import Engine, func, select, text, update
from sqlalchemy.orm import sessionmaker

from app.api import erzeuge_app
from app.kern.audit import AuditEintrag
from app.kern.dokumente import Ablage
from app.kern.ledger import Buchung, Konto, Posting
from app.kern.zeit import datum_text, heute
from app.module.konten.db import UmsatzZeile
from tests.anmeldung import ANMELDENAME, GUENSTIG, richte_ein
from tests.api.test_liquiditaet_api import entferne_roh
from tests.api.test_rechte_api import GAST, als, zu_zweit
from tests.api.test_schluesselwechsel_api import Umgebung, entferne, zu_dritt
from tests.kern.import_.test_camt053 import auszug, eintrag, saldo

K = "/api/konten"
HEUTE_IST = f"Heute ist der {datum_text(heute())}."
IBAN = "DE02120300000000202051"
CSV_PROFIL = {
    "name": "Musterbank",
    "spalte_buchungstag": "Buchung",
    "spalte_betrag": "Betrag",
    "spalten_verwendungszweck": ["Zweck"],
    "spalte_gegen_name": "Name",
    "spalte_gegen_iban": "IBAN",
}


@pytest.fixture
def umgebung(app_engine: Engine, tmp_path: Path) -> Iterator[Umgebung]:
    with offene_umgebung(app_engine, tmp_path) as offen:
        yield offen


@contextmanager
def offene_umgebung(app_engine: Engine, tmp_path: Path) -> Generator[Umgebung]:
    """Anwendung in einer äußeren Transaktion, die am Ende zurückgerollt wird."""
    with app_engine.connect() as verbindung:
        transaktion = verbindung.begin()
        fabrik = sessionmaker(
            bind=verbindung, join_transaction_mode="create_savepoint", expire_on_commit=False
        )
        try:
            app = erzeuge_app(fabrik, passwort_hasher=GUENSTIG, dokumente=Ablage(tmp_path))
            with TestClient(app) as testclient:
                yield Umgebung(testclient, fabrik, tmp_path)
        finally:
            transaktion.rollback()


@pytest.fixture
def client(umgebung: Umgebung) -> TestClient:
    richte_ein(umgebung.client)
    return umgebung.client


def kontoangaben(**werte: object) -> dict[str, object]:
    return {
        "art": "giro",
        "name": "Haushaltskonto",
        "bank": "Musterbank",
        "iban": IBAN,
        "bekannter_stand": "1000.00",
        "bekannt_am": "2024-12-31",
        **werte,
    }


def neues_konto(client: TestClient, **werte: object) -> str:
    antwort = client.post(f"{K}/bankkonten", json=kontoangaben(**werte))
    assert antwort.status_code == 201, antwort.text
    return antwort.json()["id"]


def konten(client: TestClient) -> list[Any]:
    antwort = client.get(f"{K}/bankkonten")
    assert antwort.status_code == 200, antwort.text
    assert antwort.headers["cache-control"] == "no-store"
    return antwort.json()


def konto(client: TestClient, konto_id: str) -> Any:
    return next(k for k in konten(client) if k["id"] == konto_id)


def neuer_umsatz(client: TestClient, konto_id: str, betrag: str, **werte: object) -> str:
    antwort = client.post(
        f"{K}/bankkonten/{konto_id}/umsaetze",
        json={"buchungstag": "2025-02-03", "betrag": betrag, **werte},
    )
    assert antwort.status_code == 201, antwort.text
    return antwort.json()["id"]


def umsaetze(client: TestClient, **filter_: Any) -> Any:
    antwort = client.post(f"{K}/umsaetze/suche", json=filter_)
    assert antwort.status_code == 200, antwort.text
    return antwort.json()


def auszugsdatei(
    konto_id: str | None, daten: bytes, *, profil_id: str | None = None, **entscheidung: Any
) -> dict[str, Any]:
    """Anfrage für eine Datei mit einem Konto; ``entscheidung`` gilt für dieses."""
    return {
        "datei": b64encode(daten).decode(),
        "profil_id": profil_id,
        "konto_id": konto_id,
        "entscheidungen": [{"nummer": 1, **entscheidung}] if entscheidung else [],
    }


def importiere(client: TestClient, konto_id: str, daten: bytes, **angaben: Any) -> Any:
    return client.post(f"{K}/auszuege", json=auszugsdatei(konto_id, daten, **angaben))


def importiert(antwort: Any) -> str:
    """Import des einzigen Kontos der Datei."""
    assert antwort.status_code == 201, antwort.text
    [eingelesen] = antwort.json()["konten"]
    return eingelesen["import_id"]


def haushaltssalden(umgebung: Umgebung) -> dict[str, Decimal]:
    """Saldo je Rolle über alle Buchungen."""
    with umgebung.fabrik() as session:
        zeilen = session.execute(
            select(Konto.rolle, func.sum(Posting.betrag))
            .join(Posting, Posting.konto_id == Konto.id)
            .group_by(Konto.rolle)
        ).all()
    return {zeile[0]: zeile[1] for zeile in zeilen}


# --- Konten -----------------------------------------------------------------------------------


def test_konto_anlegen_und_lesen(umgebung: Umgebung, client: TestClient) -> None:
    konto_id = neues_konto(client, iban="DE02 1203 0000 0000 2020 51")
    assert konten(client) == [
        {
            "id": konto_id,
            "art": "giro",
            "waehrung": "EUR",
            "name": "Haushaltskonto",
            "bank": "Musterbank",
            "iban": IBAN,
            "nicht_lesbar": False,
            "bekannter_stand": "1000.00",
            "bekannt_am": "2024-12-31",
            "bekannt_offen": False,
            "anfangsbestand": "1000.00",
            "anfang_am": "2024-12-31",
            "sichtbar": False,
            "geschlossen_am": None,
            "eigen": True,
            "stand": "1000.00",
            "umrechnung": None,
            "moegliche_dubletten": 0,
            "letzter_umsatz_am": None,
            "hauptkonto_id": None,
            "topf": False,
            "stand_mit_toepfen": None,
            "umrechnung_mit_toepfen": None,
            "stand_unklar": False,
            "summe": None,
            "stand_fehlt": False,
            "umschichtungen": [],
        }
    ]
    assert haushaltssalden(umgebung) == {
        "konten.bankkonto": Decimal(1000),
        "konten.eroeffnung": Decimal(-1000),
    }


def test_kreditkarte_mit_offenem_betrag(umgebung: Umgebung, client: TestClient) -> None:
    """Kap. 4.2: Passivkonto; ein offener Betrag ist negativ."""
    karte = neues_konto(client, art="kreditkarte", iban=None, bekannter_stand="-80.00")
    neuer_umsatz(client, karte, "-20.00")
    assert konto(client, karte)["stand"] == "-100.00"
    with umgebung.fabrik() as session:
        [zeile] = session.scalars(select(Konto).where(Konto.rolle == "konten.kreditkarte"))
        assert (zeile.kontoart, zeile.bezeichnung) == ("passiv", "Kreditkarte")


def test_anfangsbestand_null_ohne_buchung(umgebung: Umgebung, client: TestClient) -> None:
    neues_konto(client, bekannter_stand="0.00")
    assert haushaltssalden(umgebung) == {}


@pytest.mark.parametrize(
    ("werte", "meldung"),
    [
        ({"name": "   "}, "Der Name fehlt. Gib dem Konto einen."),
        ({"iban": "DE03120300000000202051"}, "Die IBAN stimmt nicht. Prüfe die Ziffern."),
        ({"iban": "12345"}, "Die IBAN stimmt nicht. Prüfe die Ziffern."),
        (
            {"bekannter_stand": "1.005"},
            "Der Betrag hat mehr als zwei Nachkommastellen. Gib ihn auf den Cent genau an.",
        ),
        (
            {"bekannt_am": (heute() + timedelta(days=1)).isoformat()},
            f"Der Tag bei „Stand vom“ darf nicht in der Zukunft liegen. {HEUTE_IST}",
        ),
        (
            {"geschlossen_am": (heute() + timedelta(days=1)).isoformat()},
            f"Der Tag bei „Geschlossen am“ darf nicht in der Zukunft liegen. {HEUTE_IST}",
        ),
        (
            {"bekannt_am": None},
            "Gib zum Kontostand auch den Tag an, für den er gilt, oder lass beides leer.",
        ),
    ],
)
def test_ungueltige_kontoangaben(
    client: TestClient, werte: dict[str, object], meldung: str
) -> None:
    antwort = client.post(f"{K}/bankkonten", json=kontoangaben(**werte))
    assert (antwort.status_code, antwort.json()["detail"]) == (422, meldung)


def test_betrag_als_zahl_wird_abgelehnt(client: TestClient) -> None:
    antwort = client.post(f"{K}/bankkonten", json=kontoangaben(bekannter_stand=1000))
    assert antwort.status_code == 422


def test_anfangsbestand_aendern_storniert_und_bucht_neu(
    umgebung: Umgebung, client: TestClient
) -> None:
    konto_id = neues_konto(client)
    pfad = f"{K}/bankkonten/{konto_id}"
    # Nur der Name: keine neue Buchung.
    assert client.put(pfad, json=kontoangaben(name="Alltag")).status_code == 204
    with umgebung.fabrik() as session:
        assert session.scalar(select(func.count()).select_from(Buchung)) == 1
    assert client.put(pfad, json=kontoangaben(bekannter_stand="900.50")).status_code == 204
    assert konto(client, konto_id)["stand"] == "900.50"
    with umgebung.fabrik() as session:
        arten = session.scalars(select(Buchung.art)).all()
    assert sorted(arten) == ["kern.storno", "konten.eroeffnung", "konten.eroeffnung"]


def test_konto_aendern_mit_umsaetzen(client: TestClient) -> None:
    konto_id = neues_konto(client)
    neuer_umsatz(client, konto_id, "-10.00")
    pfad = f"{K}/bankkonten/{konto_id}"
    zu_frueh = client.put(pfad, json=kontoangaben(geschlossen_am="2025-02-02"))
    assert zu_frueh.status_code == 409
    karte = client.put(pfad, json=kontoangaben(art="kreditkarte"))
    assert karte.status_code == 409
    assert client.put(pfad, json=kontoangaben(art="sparen")).status_code == 204


def test_geschlossenes_konto_nimmt_nichts_an(client: TestClient) -> None:
    konto_id = neues_konto(client)
    pfad = f"{K}/bankkonten/{konto_id}"
    assert client.put(pfad, json=kontoangaben(geschlossen_am="2025-03-01")).status_code == 204
    neu = {"buchungstag": "2025-02-03", "betrag": "-1.00"}
    assert client.post(f"{pfad}/umsaetze", json=neu).status_code == 409
    assert importiere(client, konto_id, auszug(eintrag())).status_code == 409
    assert client.put(pfad, json=kontoangaben()).status_code == 204
    assert client.post(f"{pfad}/umsaetze", json=neu).status_code == 201


# --- Umsätze ----------------------------------------------------------------------------------


def test_umsaetze_buchen_einnahmen_und_ausgaben(umgebung: Umgebung, client: TestClient) -> None:
    konto_id = neues_konto(client)
    neuer_umsatz(client, konto_id, "2500.00", gegenueber="Muster GmbH", verwendungszweck="Gehalt")
    neuer_umsatz(client, konto_id, "-42.17", gegenueber="Musterladen")
    assert konto(client, konto_id)["stand"] == "3457.83"
    assert haushaltssalden(umgebung) == {
        "konten.bankkonto": Decimal("3457.83"),
        "konten.eroeffnung": Decimal(-1000),
        "konten.einnahmen": Decimal(-2500),
        "konten.ausgaben": Decimal("42.17"),
    }
    liste = umsaetze(client)
    assert (liste["anzahl"], liste["eingaenge"], liste["ausgaenge"]) == (2, "2500.00", "-42.17")
    with umgebung.fabrik() as session:
        assert set(session.scalars(select(Buchung.text))) == {None}


@pytest.mark.parametrize(
    ("werte", "teil"),
    [
        ({"betrag": "0.00"}, "Der Betrag ist null."),
        ({"buchungstag": (heute() + timedelta(days=1)).isoformat()}, HEUTE_IST),
        ({"betrag": "1.234"}, "zwei Nachkommastellen"),
    ],
)
def test_ungueltiger_umsatz(client: TestClient, werte: dict[str, str], teil: str) -> None:
    konto_id = neues_konto(client)
    antwort = client.post(
        f"{K}/bankkonten/{konto_id}/umsaetze",
        json={"buchungstag": "2025-02-03", "betrag": "-1.00", **werte},
    )
    assert antwort.status_code == 422
    assert teil in antwort.json()["detail"]


def test_storno_und_korrektur(umgebung: Umgebung, client: TestClient) -> None:
    konto_id = neues_konto(client)
    alt = neuer_umsatz(client, konto_id, "-42.17", gegenueber="Musterladen")
    neu = client.post(
        f"{K}/umsaetze/{alt}/korrektur",
        json={"buchungstag": "2025-02-04", "betrag": "-24.17", "gegenueber": "Musterladen"},
    )
    assert neu.status_code == 201, neu.text
    assert konto(client, konto_id)["stand"] == "975.83"
    [zeile] = umsaetze(client)["umsaetze"]
    assert (zeile["id"], zeile["betrag"]) == (neu.json()["id"], "-24.17")
    [storniert] = umsaetze(client, staende=["storniert"])["umsaetze"]
    assert (storniert["id"], storniert["gegenueber"]) == (alt, "Musterladen")
    # Ein stornierter Umsatz lässt sich weder stornieren noch korrigieren.
    assert client.post(f"{K}/umsaetze/{alt}/storno").status_code == 409
    assert client.post(f"{K}/umsaetze/{neu.json()['id']}/storno").status_code == 204
    assert konto(client, konto_id)["stand"] == "1000.00"
    assert haushaltssalden(umgebung)["konten.ausgaben"] == 0


def test_gescheiterte_korrektur_laesst_den_umsatz(client: TestClient) -> None:
    konto_id = neues_konto(client)
    alt = neuer_umsatz(client, konto_id, "-42.17")
    antwort = client.post(
        f"{K}/umsaetze/{alt}/korrektur", json={"buchungstag": "2099-01-01", "betrag": "-1.00"}
    )
    assert antwort.status_code == 422
    assert [u["id"] for u in umsaetze(client)["umsaetze"]] == [alt]
    assert konto(client, konto_id)["stand"] == "957.83"


def test_suche_und_filter(client: TestClient) -> None:
    giro, bar = neues_konto(client), neues_konto(client, art="bargeld", iban=None)
    eins = neuer_umsatz(client, giro, "-5.00", gegenueber="Bäckerei Krümel", gegen_iban=IBAN)
    zwei = neuer_umsatz(client, giro, "-7.00", buchungstag="2025-03-01", notiz="Geburtstag")
    drei = neuer_umsatz(client, bar, "-9.00", verwendungszweck="Markt  am Hafen")

    def ids(**filter_: str) -> list[str]:
        return [u["id"] for u in umsaetze(client, **filter_)["umsaetze"]]

    assert ids()[0] == zwei
    assert ids(suche="BÄCKEREI") == [eins]
    assert ids(suche="DE02 1203") == [eins]
    assert ids(suche="markt am") == [drei]
    assert ids(suche="geburtstag") == [zwei]
    assert ids(konto_id=bar) == [drei]
    assert ids(von="2025-02-04") == [zwei]
    assert set(ids(bis="2025-02-28")) == {eins, drei}


def test_notiz_aendern_beruehrt_keine_buchung(umgebung: Umgebung, client: TestClient) -> None:
    konto_id = neues_konto(client)
    umsatz_id = neuer_umsatz(client, konto_id, "-5.00", gegenueber="Musterladen")
    pfad = f"{K}/umsaetze/{umsatz_id}/notiz"
    assert client.put(pfad, json={"notiz": "Geschenk"}).status_code == 204
    [zeile] = umsaetze(client)["umsaetze"]
    assert (zeile["notiz"], zeile["gegenueber"]) == ("Geschenk", "Musterladen")
    assert client.put(pfad, json={"notiz": None}).status_code == 204
    assert umsaetze(client)["umsaetze"][0]["notiz"] is None
    with umgebung.fabrik() as session:
        session.execute(text("SET CONSTRAINTS ALL IMMEDIATE"))
        session.execute(text("SET CONSTRAINTS ALL DEFERRED"))
        eintraege = session.execute(
            select(AuditEintrag.aktion, AuditEintrag.felder)
            .where(AuditEintrag.entitaet_id == uuid.UUID(umsatz_id))
            .order_by(AuditEintrag.id)
        ).all()
    assert [a for a, _ in eintraege] == ["anlegen", "aendern", "aendern"]
    assert [f for _, f in eintraege[1:]] == [["notiz"], ["notiz"]]


def test_seiten(client: TestClient, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr("app.module.konten.umsaetze.SEITE", 2)
    konto_id = neues_konto(client)
    for tag in ("2025-02-01", "2025-02-02", "2025-02-03"):
        neuer_umsatz(client, konto_id, "-1.00", buchungstag=tag)
    eins, zwei = umsaetze(client), umsaetze(client, seite=2)
    assert [len(eins["umsaetze"]), len(zwei["umsaetze"])] == [2, 1]
    assert eins["anzahl"] == zwei["anzahl"] == 3
    assert eins["ausgaenge"] == zwei["ausgaenge"] == "-3.00"


# --- Import -----------------------------------------------------------------------------------


def test_import_speichert_jede_zeile(umgebung: Umgebung, client: TestClient) -> None:
    """Kap. 8: Auch Gutschriften und Rückbuchungen, anders als beim Import für Akten."""
    konto_id = neues_konto(client)
    datei = auszug(
        saldo("1100.00"),
        eintrag(betrag="150.00"),
        eintrag(betrag="200.00", ind="CRDT", gegen="Dbtr", buchung="2025-02-10"),
        eintrag(betrag="50.00", ind="CRDT", storno="<RvslInd>true</RvslInd>"),
    )
    antwort = importiere(client, konto_id, datei)
    assert antwort.status_code == 201, antwort.text
    assert konto(client, konto_id)["stand"] == "1100.00"
    [lauf] = client.get(f"{K}/bankkonten/{konto_id}/importe").json()
    assert (lauf["zeilen"], lauf["gebucht"], lauf["von"], lauf["bis"]) == (
        3,
        3,
        "2025-02-03",
        "2025-02-10",
    )
    assert (lauf["schlusssaldo"], lauf["schlusssaldo_am"], lauf["berechnet"]) == (
        "1100.00",
        "2025-02-28",
        "1100.00",
    )
    assert umsaetze(client, import_id=lauf["id"])["anzahl"] == 3
    with umgebung.fabrik() as session:
        assert session.scalar(text("SELECT count(*) FROM import_zeile")) == 0


def test_dubletten_werden_markiert_und_zaehlen_erst_nach_bestaetigung(client: TestClient) -> None:
    konto_id = neues_konto(client)
    datei = auszug(saldo("550.00"), eintrag(), eintrag(), eintrag(betrag="150.01"))
    assert importiere(client, konto_id, datei).status_code == 201
    # Die zweite gleiche Zeile derselben Datei ist nur eine mögliche Dublette.
    assert konto(client, konto_id)["stand"] == "699.99"
    assert konto(client, konto_id)["moegliche_dubletten"] == 1
    [offen] = umsaetze(client, staende=["moegliche_dublette"])["umsaetze"]
    pfad = f"{K}/umsaetze/{offen['id']}/dublette"
    assert client.post(pfad, json={"ist_dublette": True}).status_code == 204
    assert konto(client, konto_id)["stand"] == "699.99"
    assert umsaetze(client)["anzahl"] == 2
    # Zurücknehmen: doch zwei gleiche Zahlungen.
    assert client.post(pfad, json={"ist_dublette": False}).status_code == 204
    assert konto(client, konto_id)["stand"] == "549.99"
    assert client.post(pfad, json={"ist_dublette": True}).status_code == 409


def test_zweiter_import_derselben_datei(client: TestClient) -> None:
    konto_id = neues_konto(client)
    datei = auszug(eintrag(), eintrag(betrag="20.00"))
    for _ in range(2):
        assert importiere(client, konto_id, datei).status_code == 201
    assert konto(client, konto_id)["stand"] == "830.00"
    assert konto(client, konto_id)["moegliche_dubletten"] == 2
    # Dieselbe Datei in ein anderes Konto ist keine Dublette.
    anderes = neues_konto(client)
    assert importiere(client, anderes, datei).status_code == 201
    assert konto(client, anderes)["moegliche_dubletten"] == 0


def test_import_zuruecknehmen(client: TestClient) -> None:
    konto_id = neues_konto(client)
    datei = auszug(eintrag(), eintrag(), eintrag(betrag="20.00"))
    lauf = importiert(importiere(client, konto_id, datei))
    assert client.post(f"{K}/importe/{lauf}/storno").status_code == 204
    assert (konto(client, konto_id)["stand"], umsaetze(client)["anzahl"]) == ("1000.00", 0)
    assert client.post(f"{K}/importe/{lauf}/storno").status_code == 409
    # Danach lässt sich die Datei wieder einlesen; stornierte Umsätze zählen nicht als Dublette.
    assert importiere(client, konto_id, datei).status_code == 201
    assert konto(client, konto_id)["moegliche_dubletten"] == 1


def test_import_ohne_umsaetze_oder_mit_falscher_datei(client: TestClient) -> None:
    konto_id = neues_konto(client)
    leer = importiere(client, konto_id, auszug(saldo("5.00")))
    assert (leer.status_code, leer.json()["detail"]) == (
        422,
        "Die Datei enthält keine Umsätze. Wähle beim Export einen längeren Zeitraum.",
    )
    assert importiere(client, konto_id, b"kein XML").status_code == 422
    ohne_profil = importiere(client, konto_id, b"a;b")
    assert ohne_profil.status_code == 422
    fremd = importiere(client, konto_id, b"a;b", profil_id=str(uuid.uuid4()))
    assert fremd.status_code == 404


def test_csv_mit_profil(client: TestClient) -> None:
    profil = client.post("/api/import/csv-profile", json=CSV_PROFIL)
    assert profil.status_code == 201, profil.text
    konto_id = neues_konto(client)
    datei = (
        "Buchung;Betrag;Name;IBAN;Zweck\n"
        f"03.02.2025;-1.150,00;Muster Wohnen;{IBAN};Miete Februar\n"
        "28.02.2025;2.500,00;Muster GmbH;;Gehalt\n"
    )
    antwort = importiere(client, konto_id, datei.encode(), profil_id=profil.json()["id"])
    assert antwort.status_code == 201, antwort.text
    assert konto(client, konto_id)["stand"] == "2350.00"
    [gehalt, miete] = umsaetze(client)["umsaetze"]
    assert (gehalt["betrag"], gehalt["gegen_iban"]) == ("2500.00", None)
    assert (miete["gegenueber"], miete["verwendungszweck"]) == ("Muster Wohnen", "Miete Februar")
    [lauf] = client.get(f"{K}/bankkonten/{konto_id}/importe").json()
    assert (lauf["format"], lauf["schlusssaldo"], lauf["berechnet"]) == ("csv", None, None)


# --- Rechte, Verschlüsselung, andere Module ----------------------------------------------------


@pytest.mark.parametrize("betriebsart", ["haushalt_gemeinsam", "haushalt_getrennt"])
def test_nur_wer_es_anlegt(umgebung: Umgebung, betriebsart: str) -> None:
    client = umgebung.client
    zu_zweit(client, betriebsart)
    konto_id = neues_konto(client)
    umsatz_id = neuer_umsatz(client, konto_id, "-5.00", gegenueber="Musterladen")
    lauf = importiert(importiere(client, konto_id, auszug(eintrag())))
    pfad = f"{K}/bankkonten/{konto_id}"
    neu = {"buchungstag": "2025-02-03", "betrag": "-1.00"}

    def versuche() -> list[int]:
        return [
            client.put(pfad, json=kontoangaben()).status_code,
            client.post(f"{pfad}/umsaetze", json=neu).status_code,
            importiere(client, konto_id, auszug(eintrag())).status_code,
            client.post(f"{K}/umsaetze/{umsatz_id}/storno").status_code,
            client.post(f"{K}/umsaetze/{umsatz_id}/korrektur", json=neu).status_code,
            client.put(f"{K}/umsaetze/{umsatz_id}/notiz", json={"notiz": "x"}).status_code,
            client.post(
                f"{K}/umsaetze/{umsatz_id}/dublette", json={"ist_dublette": True}
            ).status_code,
            client.post(f"{K}/importe/{lauf}/storno").status_code,
        ]

    als(client, GAST)
    assert konten(client) == []
    assert umsaetze(client)["anzahl"] == 0
    assert client.get(f"{pfad}/importe").status_code == 404
    assert client.get("/api/vermoegen").json()["zeilen"] == []
    assert set(versuche()) == {404}

    # Sichtbar gemacht, liest die andere Person mit und ändert weiter nichts.
    als(client, ANMELDENAME)
    assert client.put(pfad, json=kontoangaben(sichtbar=True)).status_code == 204
    als(client, GAST)
    assert [(k["id"], k["eigen"], k["name"]) for k in konten(client)] == [
        (konto_id, False, "Haushaltskonto")
    ]
    assert {u["eigen"] for u in umsaetze(client)["umsaetze"]} == {False}
    assert len(client.get(f"{pfad}/importe").json()) == 1
    assert set(versuche()) == {403}


def test_konto_einer_entfernten_person_sieht_niemand(umgebung: Umgebung) -> None:
    client = umgebung.client
    zu_zweit(client, "haushalt_gemeinsam")
    als(client, GAST)
    konto_id = neues_konto(client, sichtbar=True)
    neuer_umsatz(client, konto_id, "-5.00")
    als(client, ANMELDENAME)
    assert len(konten(client)) == 1
    entferne_roh(umgebung, GAST)
    assert konten(client) == []
    assert umsaetze(client)["anzahl"] == 0


def test_texte_sind_verschluesselt_und_nirgends_im_protokoll(
    umgebung: Umgebung, client: TestClient, caplog: pytest.LogCaptureFixture
) -> None:
    caplog.set_level(logging.DEBUG)
    konto_id = neues_konto(client, name="Geheimkonto")
    neuer_umsatz(client, konto_id, "-5.00", gegenueber="Wolkenkuckuck", gegen_iban=IBAN)
    with umgebung.fabrik() as session:
        for tabelle in ("bankkonto", "umsatz", "konto", "buchung", "audit_log"):
            inhalt = "".join(
                str(z)
                for z in session.execute(text(f"SELECT t::text FROM {tabelle} t"))  # noqa: S608
            )
            for klartext in ("Geheimkonto", "Wolkenkuckuck", IBAN):
                assert klartext not in inhalt
                assert klartext.encode().hex() not in inhalt
    assert not any(k in caplog.text for k in ("Geheimkonto", "Wolkenkuckuck", IBAN))


def test_unlesbarer_text(umgebung: Umgebung, client: TestClient) -> None:
    konto_id = neues_konto(client)
    umsatz_id = neuer_umsatz(client, konto_id, "-5.00", gegenueber="Musterladen", notiz="alt")
    with umgebung.fabrik() as session:
        session.execute(update(UmsatzZeile).values(gegenueber=b"\x00" * 40))
        session.commit()
    [zeile] = umsaetze(client)["umsaetze"]
    assert (zeile["gegenueber"], zeile["nicht_lesbar"], zeile["notiz"]) == (None, True, "alt")
    # Die Notiz lässt sich ändern, ohne den unlesbaren Text anzufassen.
    pfad = f"{K}/umsaetze/{umsatz_id}/notiz"
    assert client.put(pfad, json={"notiz": "neu"}).status_code == 204


def test_schluesselwechsel(umgebung: Umgebung) -> None:
    """E-52: Nach dem Entfernen einer Person sind alle Texte mit dem neuen DEK verschlüsselt."""
    client = umgebung.client
    zu_dritt(umgebung)
    konto_id = neues_konto(client)
    neuer_umsatz(client, konto_id, "-5.00", gegenueber="Musterladen", notiz="Notiz")
    assert entferne(client, "jonas").status_code == 200
    assert client.post("/api/schluesselwechsel/abschnitt").json()["laeuft"] is False
    assert konto(client, konto_id)["name"] == "Haushaltskonto"
    [zeile] = umsaetze(client)["umsaetze"]
    assert (zeile["gegenueber"], zeile["notiz"], zeile["nicht_lesbar"]) == (
        "Musterladen",
        "Notiz",
        False,
    )
    with umgebung.fabrik() as session:
        assert session.scalars(select(UmsatzZeile.schluesselversion)).all() == [2]


def test_vermoegen_und_schulden(client: TestClient) -> None:
    """E-72: eine Zeile je Modul; mögliche Dubletten nennt ein Hinweis."""
    konto_id = neues_konto(client)
    neues_konto(client, art="kreditkarte", iban=None, bekannter_stand="-80.00")
    assert importiere(client, konto_id, auszug(eintrag(), eintrag())).status_code == 201
    assert client.get("/api/vermoegen").json()["zeilen"] == [
        {
            "kennung": "konten.guthaben",
            "name": "Konten",
            "betrag": "770.00",
            "hinweis": "1 mögliche Dublette zählt nicht mit",
        }
    ]


def test_tag_des_importes_ohne_uhrzeit(client: TestClient) -> None:
    konto_id = neues_konto(client)
    importiere(client, konto_id, auszug(eintrag()))
    [zeile] = umsaetze(client)["umsaetze"]
    assert date.fromisoformat(zeile["buchungstag"]) == date(2025, 2, 3)
    assert zeile["valuta"] == "2025-02-04"
