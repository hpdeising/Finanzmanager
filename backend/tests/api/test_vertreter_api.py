# SPDX-License-Identifier: AGPL-3.0-or-later
"""Vertreter, Aktenzeichen und Vertreterwechsel über die Schnittstelle (Fachkonzept Kap. 4.5,
11.1; E-55, E-59, E-62).

Erfundene Personen: ``erika`` richtet den Haushalt ein und lädt ``jonas`` ein. Jeder Test läuft
in einer äußeren Transaktion, die am Ende zurückgerollt wird. Alle Angaben sind erfunden.
"""

import uuid
from collections.abc import Iterator
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import Engine, select, text, update
from sqlalchemy.orm import Session, sessionmaker

from app.api import erzeuge_app
from app.kern.audit import AuditEintrag
from app.kern.dokumente import Ablage
from app.module.verbindlichkeiten.db import Vertreter
from tests.anmeldung import ANMELDENAME, GUENSTIG, richte_ein
from tests.api.test_rechte_api import GAST, als, gib_frei, zu_zweit

V = "/api/verbindlichkeiten"
ANGABEN: dict[str, object] = {
    "name": "Beispiel Forderungsmanagement GmbH",
    "art": "inkasso",
    "anschrift": "Postfach 9 87\n54321 Musterort",
    "ansprechpartner": "Herr Muster",
    "telefon": "0987 654321",
    "email": "akten@forderung.example",
    "notiz": "Ruft nur vormittags an.",
}
LEER: dict[str, object] = {
    "anschrift": None,
    "ansprechpartner": None,
    "telefon": None,
    "email": None,
    "notiz": None,
    "notiz_nicht_lesbar": False,
    "bearbeiten": True,
}
NUR_LESEN = "Diesen Vertreter kann nur ändern, wer ihn angelegt hat."


@dataclass
class Umgebung:
    client: TestClient
    fabrik: sessionmaker[Session]


@pytest.fixture
def umgebung(app_engine: Engine, tmp_path: Path) -> Iterator[Umgebung]:
    with app_engine.connect() as verbindung:
        transaktion = verbindung.begin()
        fabrik = sessionmaker(
            bind=verbindung, join_transaction_mode="create_savepoint", expire_on_commit=False
        )
        try:
            app = erzeuge_app(fabrik, passwort_hasher=GUENSTIG, dokumente=Ablage(tmp_path))
            with TestClient(app) as testclient:
                yield Umgebung(testclient, fabrik)
        finally:
            transaktion.rollback()


@pytest.fixture
def client(umgebung: Umgebung) -> TestClient:
    richte_ein(umgebung.client)
    return umgebung.client


def pfad(vertreter_id: str) -> str:
    return f"{V}/vertreter/{vertreter_id}"


def neuer_vertreter(client: TestClient, **angaben: object) -> str:
    eingabe = {"name": "Kanzlei Beispiel", "art": "rechtsanwalt", **angaben}
    antwort = client.post(f"{V}/vertreter", json=eingabe)
    assert antwort.status_code == 201, antwort.text
    return antwort.json()["id"]


def neue_akte(client: TestClient, aktenzeichen: str | None = "AZ-7") -> str:
    glaeubiger = client.post(f"{V}/glaeubiger", json={"name": "Muster Bank AG"})
    assert glaeubiger.status_code == 201, glaeubiger.text
    antwort = client.post(
        f"{V}/akten",
        json={"glaeubiger_id": glaeubiger.json()["id"], "aktenzeichen_glaeubiger": aktenzeichen},
    )
    assert antwort.status_code == 201, antwort.text
    return antwort.json()["id"]


def detail(client: TestClient, akte_id: str, stichtag: str | None = None) -> Any:
    parameter = {"stichtag": stichtag} if stichtag else {}
    antwort = client.get(f"{V}/akten/{akte_id}", params=parameter)
    assert antwort.status_code == 200, antwort.text
    return antwort.json()


def zeichen(client: TestClient, akte_id: str, **eingabe: object) -> Any:
    return client.post(f"{V}/akten/{akte_id}/aktenzeichen", json=eingabe)


def wechsel(client: TestClient, akte_id: str, datum: str | None, vertreter_id: str | None) -> Any:
    return client.post(
        f"{V}/akten/{akte_id}/ereignisse",
        json={"typ": "vertreterwechsel", "datum": datum, "vertreter_id": vertreter_id},
    )


def zeile(umgebung: Umgebung, vertreter_id: str) -> Vertreter:
    with umgebung.fabrik() as session:
        return session.get_one(Vertreter, uuid.UUID(vertreter_id))


def audit(umgebung: Umgebung, typ: str, entitaet_id: str) -> list[tuple[str, list[str] | None]]:
    """Aktion und Felder im Audit-Log (Trigger vorher auslösen, wie in
    ``test_aktentexte_api``)."""
    with umgebung.fabrik() as session:
        session.execute(text("SET CONSTRAINTS ALL IMMEDIATE"))
        session.execute(text("SET CONSTRAINTS ALL DEFERRED"))
        return [
            (e.aktion, e.felder)
            for e in session.scalars(
                select(AuditEintrag)
                .where(
                    AuditEintrag.entitaet_typ == typ,
                    AuditEintrag.entitaet_id == uuid.UUID(entitaet_id),
                )
                .order_by(AuditEintrag.id)
            )
        ]


# --- Vertreter anlegen, lesen, ändern -----------------------------------------------------------


def test_neuer_vertreter_mit_name_und_art(client: TestClient) -> None:
    vertreter_id = neuer_vertreter(client)
    antwort = client.get(pfad(vertreter_id))
    assert antwort.status_code == 200, antwort.text
    assert antwort.json() == {
        "id": vertreter_id,
        "name": "Kanzlei Beispiel",
        "art": "rechtsanwalt",
        **LEER,
    }
    assert antwort.headers["Cache-Control"] == "no-store"


def test_anlegen_mit_allen_angaben_ausser_notiz(client: TestClient) -> None:
    ohne_notiz = {k: v for k, v in ANGABEN.items() if k != "notiz"}
    vertreter_id = neuer_vertreter(client, **ohne_notiz)
    assert client.get(pfad(vertreter_id)).json() == {"id": vertreter_id, **LEER, **ohne_notiz}


def test_aendern_ersetzt_alle_angaben(umgebung: Umgebung, client: TestClient) -> None:
    vertreter_id = neuer_vertreter(client)
    assert client.put(pfad(vertreter_id), json=ANGABEN).status_code == 204
    assert client.get(pfad(vertreter_id)).json() == {"id": vertreter_id, **LEER, **ANGABEN}
    roh = zeile(umgebung, vertreter_id)
    assert roh.schluesselversion == 1
    assert isinstance(roh.notiz, bytes)
    assert b"vormittags" not in roh.notiz
    neu = {"name": "  Kanzlei Muster  ", "art": "sonstige", "telefon": " ", "notiz": " \n"}
    assert client.put(pfad(vertreter_id), json=neu).status_code == 204
    assert client.get(pfad(vertreter_id)).json() == {
        "id": vertreter_id,
        **LEER,
        "name": "Kanzlei Muster",
        "art": "sonstige",
    }
    roh = zeile(umgebung, vertreter_id)
    assert (roh.notiz, roh.schluesselversion) == (None, None)


def test_liste_nach_namen(client: TestClient) -> None:
    b = neuer_vertreter(client, name="B-Kanzlei")
    a = neuer_vertreter(client, name="A-Inkasso", art="inkasso")
    assert client.get(f"{V}/vertreter").json() == [
        {"id": a, "name": "A-Inkasso", "art": "inkasso"},
        {"id": b, "name": "B-Kanzlei", "art": "rechtsanwalt"},
    ]


@pytest.mark.parametrize(
    "eingabe",
    [
        {"name": "X"},
        {"name": "", "art": "inkasso"},
        {"name": "  ", "art": "inkasso"},
        {"name": "X", "art": "erwerber"},
        {"name": "X", "art": "inkasso", "telefon": "0123\n456"},
        {"name": "X", "art": "inkasso", "email": "e" * 301},
        {"name": "X", "art": "inkasso", "notiz": "n" * 20_001},
        {"name": "X", "art": "inkasso", "iban": "DE02120300000000202051"},
    ],
)
def test_ungueltige_angaben(client: TestClient, eingabe: dict[str, object]) -> None:
    vertreter_id = neuer_vertreter(client)
    assert client.put(pfad(vertreter_id), json=eingabe).status_code == 422
    assert client.get(pfad(vertreter_id)).json()["name"] == "Kanzlei Beispiel"


def test_zu_lange_notiz_steht_nicht_in_der_meldung(client: TestClient) -> None:
    vertreter_id = neuer_vertreter(client)
    antwort = client.put(
        pfad(vertreter_id), json={"name": "X", "art": "inkasso", "notiz": "Wort " * 4_001}
    )
    assert antwort.status_code == 422
    assert "Wort" not in antwort.text


def test_unbekannter_vertreter(client: TestClient) -> None:
    unbekannt = str(uuid.UUID(int=7))
    assert client.get(pfad(unbekannt)).status_code == 404
    assert client.put(pfad(unbekannt), json={"name": "X", "art": "inkasso"}).status_code == 404


def test_audit_log_nennt_nur_geaenderte_felder(umgebung: Umgebung, client: TestClient) -> None:
    """Eine unveränderte Notiz behält ihr Chiffrat; das Log nennt Felder, nie Werte (E-55)."""
    vertreter_id = neuer_vertreter(client)
    client.put(pfad(vertreter_id), json=ANGABEN)
    vorher = zeile(umgebung, vertreter_id).notiz
    client.put(pfad(vertreter_id), json={**ANGABEN, "telefon": "0987 1"})
    assert zeile(umgebung, vertreter_id).notiz == vorher
    eintraege = audit(umgebung, "vertreter", vertreter_id)
    assert eintraege[0][0] == "anlegen"
    assert eintraege[-1] == ("aendern", ["telefon"])


def test_nicht_lesbare_notiz(umgebung: Umgebung, client: TestClient) -> None:
    vertreter_id = neuer_vertreter(client)
    client.put(pfad(vertreter_id), json=ANGABEN)
    roh = zeile(umgebung, vertreter_id).notiz
    assert roh is not None
    with umgebung.fabrik() as session:
        session.execute(
            update(Vertreter)
            .where(Vertreter.id == uuid.UUID(vertreter_id))
            .values(notiz=roh[:-1] + bytes([roh[-1] ^ 1]))
        )
        session.commit()
    gelesen = client.get(pfad(vertreter_id)).json()
    assert (gelesen["notiz"], gelesen["notiz_nicht_lesbar"]) == (None, True)
    assert client.put(pfad(vertreter_id), json={**ANGABEN, "notiz": "neu"}).status_code == 204
    assert client.get(pfad(vertreter_id)).json()["notiz"] == "neu"


# --- Aktenzeichen der Akte ----------------------------------------------------------------------


def test_aktenzeichen_beim_anlegen_wird_erste_zeile(client: TestClient) -> None:
    akte_id = neue_akte(client, "  AZ 4711/25 ")
    [eintrag] = detail(client, akte_id)["aktenzeichen"]
    assert eintrag["stelle"] == "glaeubiger"
    assert eintrag["aktenzeichen"] == "AZ 4711/25"
    assert eintrag["vertreter"] is None
    ohne = neue_akte(client, "  ")
    assert detail(client, ohne)["aktenzeichen"] == []
    zeilen = {a["id"]: a["aktenzeichen_glaeubiger"] for a in client.get(f"{V}/akten").json()}
    assert zeilen == {akte_id: "AZ 4711/25", ohne: None}


def test_akte_mit_mehrzeiligem_aktenzeichen_entsteht_nicht(client: TestClient) -> None:
    glaeubiger = client.post(f"{V}/glaeubiger", json={"name": "Muster Bank AG"}).json()["id"]
    antwort = client.post(
        f"{V}/akten", json={"glaeubiger_id": glaeubiger, "aktenzeichen_glaeubiger": "AZ\n1"}
    )
    assert antwort.status_code == 422
    assert client.get(f"{V}/akten").json() == []


def test_weitere_aktenzeichen_in_der_reihenfolge_der_erfassung(client: TestClient) -> None:
    akte_id = neue_akte(client)
    vertreter_id = neuer_vertreter(client)
    assert zeichen(client, akte_id, stelle="gericht", aktenzeichen="12 C 345/25").status_code == 201
    assert (
        zeichen(
            client, akte_id, stelle="vertreter", aktenzeichen="K-99", vertreter_id=vertreter_id
        ).status_code
        == 201
    )
    assert [
        (z["stelle"], z["aktenzeichen"], z["vertreter"])
        for z in detail(client, akte_id)["aktenzeichen"]
    ] == [
        ("glaeubiger", "AZ-7", None),
        ("gericht", "12 C 345/25", None),
        (
            "vertreter",
            "K-99",
            {"id": vertreter_id, "name": "Kanzlei Beispiel", "art": "rechtsanwalt"},
        ),
    ]


@pytest.mark.parametrize(
    ("eingabe", "meldung"),
    [
        ({"stelle": "vertreter", "aktenzeichen": "K-1"}, "fehlt der Vertreter"),
        ({"stelle": "gericht", "aktenzeichen": " "}, "Das Aktenzeichen fehlt."),
        ({"stelle": "gericht", "aktenzeichen": "A\nB"}, "Das Aktenzeichen steht in einer Zeile"),
        ({"stelle": "gericht", "aktenzeichen": "A" * 301}, "höchstens 300 Zeichen"),
    ],
)
def test_ungueltiges_aktenzeichen(
    client: TestClient, eingabe: dict[str, object], meldung: str
) -> None:
    akte_id = neue_akte(client)
    antwort = zeichen(client, akte_id, **eingabe)
    assert antwort.status_code == 422
    assert meldung in antwort.json()["detail"]


def test_vertreter_nur_bei_seiner_stelle(client: TestClient) -> None:
    akte_id = neue_akte(client)
    vertreter_id = neuer_vertreter(client)
    antwort = zeichen(
        client, akte_id, stelle="behoerde", aktenzeichen="B-1", vertreter_id=vertreter_id
    )
    assert antwort.status_code == 422
    assert antwort.json()["detail"] == "Einen Vertreter nennt nur ein Aktenzeichen des Vertreters."
    unbekannt = str(uuid.UUID(int=9))
    antwort = zeichen(client, akte_id, stelle="vertreter", aktenzeichen="K", vertreter_id=unbekannt)
    assert antwort.status_code == 404


def test_aktenzeichen_loeschen(umgebung: Umgebung, client: TestClient) -> None:
    akte_id = neue_akte(client)
    andere = neue_akte(client)
    [eintrag] = detail(client, akte_id)["aktenzeichen"]
    pfad_ = f"{V}/akten/{akte_id}/aktenzeichen/{eintrag['id']}"
    assert client.delete(f"{V}/akten/{andere}/aktenzeichen/{eintrag['id']}").status_code == 404
    assert client.delete(pfad_).status_code == 204
    assert detail(client, akte_id)["aktenzeichen"] == []
    assert client.delete(pfad_).status_code == 404
    # Protokolliert unter der Akte, ohne den Wert (E-55).
    aktionen = [aktion for aktion, _ in audit(umgebung, "akte_aktenzeichen", akte_id)]
    assert aktionen == ["anlegen", "loeschen"]


def test_irrtuemlich_geschlossene_akte_nimmt_aktenzeichen_an(client: TestClient) -> None:
    """E-46 sperrt nur Ereignisse, Zahlungen und Bestandteile; ein Aktenzeichen hilft, die
    Akte wiederzufinden."""
    akte_id = neue_akte(client)
    zahlung = client.post(
        f"{V}/akten/{akte_id}/zahlungen", json={"datum": "2025-03-01", "betrag": "10.00"}
    )
    assert zahlung.status_code == 201, zahlung.text
    assert client.post(f"{V}/akten/{akte_id}/irrtuemlich").status_code == 204
    assert zeichen(client, akte_id, stelle="sonstige", aktenzeichen="S-1").status_code == 201


def test_lesende_aendern_keine_aktenzeichen(umgebung: Umgebung) -> None:
    client = umgebung.client
    zu_zweit(client, "haushalt_getrennt")
    akte_id = neue_akte(client)
    [eintrag] = detail(client, akte_id)["aktenzeichen"]
    assert gib_frei(client, akte_id, "lesen").status_code == 204
    als(client, GAST)
    assert zeichen(client, akte_id, stelle="gericht", aktenzeichen="1").status_code == 403
    assert client.delete(f"{V}/akten/{akte_id}/aktenzeichen/{eintrag['id']}").status_code == 403


def test_geloeschte_akte_nimmt_ihre_aktenzeichen_mit(client: TestClient) -> None:
    """Der Vertreter bleibt; er kann an einer anderen Akte wieder vorkommen."""
    akte_id = neue_akte(client)
    vertreter_id = neuer_vertreter(client)
    zeichen(client, akte_id, stelle="vertreter", aktenzeichen="K-1", vertreter_id=vertreter_id)
    assert wechsel(client, akte_id, "2025-01-01", vertreter_id).status_code == 201
    assert client.delete(f"{V}/akten/{akte_id}").status_code == 204
    assert client.get(pfad(vertreter_id)).status_code == 200


# --- Vertreterwechsel ---------------------------------------------------------------------------


def test_vertreter_am_stichtag(client: TestClient) -> None:
    """E-59: Es gilt der letzte Wechsel bis zum Stichtag; „kein Vertreter“ heißt, der Gläubiger
    schreibt selbst."""
    akte_id = neue_akte(client)
    kanzlei = neuer_vertreter(client)
    inkasso = neuer_vertreter(client, name="Beispiel Inkasso", art="inkasso")
    assert wechsel(client, akte_id, "2025-03-01", kanzlei).status_code == 201
    assert wechsel(client, akte_id, "2025-06-01", inkasso).status_code == 201
    assert wechsel(client, akte_id, "2025-09-01", None).status_code == 201
    erwartet = {
        "2025-02-28": None,
        "2025-03-01": kanzlei,
        "2025-05-31": kanzlei,
        "2025-06-01": inkasso,
        "2025-09-01": None,
    }
    for tag, vertreter_id in erwartet.items():
        vertreter: dict[str, str] | None = detail(client, akte_id, tag)["vertreter"]
        assert (None if vertreter is None else vertreter["id"]) == vertreter_id, tag
    ereignisse = [
        (e["datum"], None if e["vertreter"] is None else e["vertreter"]["name"])
        for e in detail(client, akte_id)["ereignisse"]
        if e["typ"] == "vertreterwechsel"
    ]
    assert ereignisse == [
        ("2025-03-01", "Kanzlei Beispiel"),
        ("2025-06-01", "Beispiel Inkasso"),
        ("2025-09-01", None),
    ]


def test_wechsel_braucht_ein_datum(client: TestClient) -> None:
    akte_id = neue_akte(client)
    antwort = wechsel(client, akte_id, None, neuer_vertreter(client))
    assert antwort.status_code == 422
    assert antwort.json()["detail"] == "Ein Vertreterwechsel braucht ein Datum."


def test_vertreter_nur_beim_wechsel(client: TestClient) -> None:
    akte_id = neue_akte(client)
    antwort = client.post(
        f"{V}/akten/{akte_id}/ereignisse",
        json={"typ": "mahnung", "datum": "2025-01-01", "vertreter_id": neuer_vertreter(client)},
    )
    assert antwort.status_code == 422


def test_wechsel_zu_unbekanntem_vertreter(client: TestClient) -> None:
    akte_id = neue_akte(client)
    assert wechsel(client, akte_id, "2025-01-01", str(uuid.UUID(int=5))).status_code == 404
    assert detail(client, akte_id)["ereignisse"] == []


# --- Rechte -------------------------------------------------------------------------------------


def test_gemeinsam_aendern_alle(umgebung: Umgebung) -> None:
    client = umgebung.client
    zu_zweit(client, "haushalt_gemeinsam")
    vertreter_id = neuer_vertreter(client)
    als(client, GAST)
    assert client.get(pfad(vertreter_id)).json()["bearbeiten"] is True
    assert client.put(pfad(vertreter_id), json=ANGABEN).status_code == 204
    als(client, ANMELDENAME)
    assert client.get(pfad(vertreter_id)).json()["notiz"] == ANGABEN["notiz"]


@pytest.mark.parametrize("ueber", ["aktenzeichen", "wechsel"])
def test_getrennt_ueber_eine_akte_nur_lesen(umgebung: Umgebung, ueber: str) -> None:
    """Sichtbar wie ein Gläubiger: über eine Akte, die ihn nennt, nur zum Lesen (Annahme M9b)."""
    client = umgebung.client
    zu_zweit(client, "haushalt_getrennt")
    vertreter_id = neuer_vertreter(client)
    client.put(pfad(vertreter_id), json=ANGABEN)
    akte_id = neue_akte(client)
    if ueber == "aktenzeichen":
        zeichen(client, akte_id, stelle="vertreter", aktenzeichen="K-1", vertreter_id=vertreter_id)
    else:
        wechsel(client, akte_id, "2025-01-01", vertreter_id)
    als(client, GAST)
    assert client.get(pfad(vertreter_id)).status_code == 404
    als(client, ANMELDENAME)
    assert gib_frei(client, akte_id, "bearbeiten").status_code == 204
    als(client, GAST)
    assert client.get(pfad(vertreter_id)).json() == {
        "id": vertreter_id,
        **LEER,
        **ANGABEN,
        "bearbeiten": False,
    }
    assert [v["id"] for v in client.get(f"{V}/vertreter").json()] == [vertreter_id]
    antwort = client.put(pfad(vertreter_id), json=ANGABEN)
    assert antwort.status_code == 403
    assert antwort.json()["detail"] == NUR_LESEN


def test_getrennt_fremden_vertreter_nicht_verwenden(umgebung: Umgebung) -> None:
    """Wer einen Vertreter nicht sieht, kann ihn auch nicht an seine Akte hängen."""
    client = umgebung.client
    zu_zweit(client, "haushalt_getrennt")
    fremd = neuer_vertreter(client)
    als(client, GAST)
    akte_id = neue_akte(client)
    assert client.get(f"{V}/vertreter").json() == []
    assert wechsel(client, akte_id, "2025-01-01", fremd).status_code == 404
    antwort = zeichen(client, akte_id, stelle="vertreter", aktenzeichen="K", vertreter_id=fremd)
    assert antwort.status_code == 404
    assert client.put(pfad(fremd), json=ANGABEN).status_code == 404
