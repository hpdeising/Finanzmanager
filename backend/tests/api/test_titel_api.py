# SPDX-License-Identifier: AGPL-3.0-or-later
"""Titel einer Akte über die Schnittstelle (Fachkonzept Kap. 4.5, 11.1; E-55, E-59).

Erfundene Personen: ``erika`` richtet den Haushalt ein und lädt ``jonas`` ein. Jeder Test läuft
in einer äußeren Transaktion, die am Ende zurückgerollt wird. Alle Angaben sind erfunden.
"""

from collections.abc import Iterator
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import Engine
from sqlalchemy.orm import sessionmaker

from app.api import erzeuge_app
from app.kern.dokumente import Ablage
from app.module.verbindlichkeiten.domain import TITEL_EREIGNISSE, Ereignistyp
from tests.anmeldung import GUENSTIG, richte_ein
from tests.api.test_rechte_api import GAST, als, gib_frei, zu_zweit
from tests.api.test_vertreter_api import Umgebung, audit, detail, neue_akte

V = "/api/verbindlichkeiten"
BESCHEID: dict[str, object] = {
    "art": "vollstreckungsbescheid",
    "stelle": "Amtsgericht Beispielstadt",
    "land": "BY",
    "aktenzeichen": "25-0000001-0-1",
    "erlassen_am": "2025-02-03",
    "nachweis": "liegt_vor",
}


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


def titel(client: TestClient, akte_id: str, **angaben: object) -> Any:
    return client.post(f"{V}/akten/{akte_id}/titel", json={**BESCHEID, **angaben})


def neuer_titel(client: TestClient, akte_id: str, **angaben: object) -> str:
    antwort = titel(client, akte_id, **angaben)
    assert antwort.status_code == 201, antwort.text
    return antwort.json()["id"]


def ereignis(client: TestClient, akte_id: str, typ: str, titel_id: str | None) -> Any:
    return client.post(
        f"{V}/akten/{akte_id}/ereignisse",
        json={"typ": typ, "datum": "2025-02-10", "titel_id": titel_id},
    )


# --- Titel anlegen, ändern, löschen -------------------------------------------------------------


def test_titel_in_der_reihenfolge_der_erfassung(client: TestClient) -> None:
    akte_id = neue_akte(client)
    assert detail(client, akte_id)["titel"] == []
    erster = neuer_titel(client, akte_id)
    zweiter = neuer_titel(
        client,
        akte_id,
        art="kostenfestsetzungsbeschluss",
        stelle="  Landgericht Musterstadt ",
        land=None,
        erlassen_am=None,
        nachweis="behauptet",
    )
    assert detail(client, akte_id)["titel"] == [
        {"id": erster, **BESCHEID},
        {
            "id": zweiter,
            "art": "kostenfestsetzungsbeschluss",
            "stelle": "Landgericht Musterstadt",
            "land": None,
            "aktenzeichen": "25-0000001-0-1",
            "erlassen_am": None,
            "nachweis": "behauptet",
        },
    ]


def test_aendern_ersetzt_alle_angaben(umgebung: Umgebung, client: TestClient) -> None:
    """Etwa wenn ein behaupteter Titel nun vorliegt; das Audit-Log nennt nur geänderte Felder."""
    akte_id = neue_akte(client)
    titel_id = neuer_titel(client, akte_id, nachweis="behauptet", land=None)
    neu = {**BESCHEID, "nachweis": "liegt_vor", "erlassen_am": "2025-02-04"}
    antwort = client.put(f"{V}/akten/{akte_id}/titel/{titel_id}", json=neu)
    assert antwort.status_code == 204, antwort.text
    assert detail(client, akte_id)["titel"] == [{"id": titel_id, **neu}]
    assert audit(umgebung, "titel", akte_id) == [
        ("anlegen", None),
        ("aendern", ["erlassen_am", "land", "nachweis"]),
    ]


@pytest.mark.parametrize(
    "angaben",
    [
        {"art": "mahnbescheid"},
        {"nachweis": "vermutet"},
        {"stelle": "Amtsgericht\nBeispielstadt"},
        {"stelle": "A" * 301},
        {"aktenzeichen": "AZ\t1"},
        {"aktenzeichen": "A" * 301},
        {"land": "XX"},
        {"land": "DE-BY"},
        {"erlassen_am": "gestern"},
        {"unbekannt": 1},
    ],
)
def test_ungueltige_angaben(client: TestClient, angaben: dict[str, object]) -> None:
    akte_id = neue_akte(client)
    antwort = titel(client, akte_id, **angaben)
    assert antwort.status_code == 422, antwort.text
    titel_id = neuer_titel(client, akte_id)
    geaendert = client.put(f"{V}/akten/{akte_id}/titel/{titel_id}", json={**BESCHEID, **angaben})
    assert geaendert.status_code == 422, geaendert.text


@pytest.mark.parametrize("leer", [None, "", "   "])
def test_stelle_und_aktenzeichen_sind_optional(client: TestClient, leer: str | None) -> None:
    """Fehlen sie, bleibt das Feld leer, und die Akte zeigt „fehlt“ (E-65); Leerraum ist leer."""
    akte_id = neue_akte(client)
    antwort = titel(client, akte_id, stelle=leer, aktenzeichen=leer)
    assert antwort.status_code == 201, antwort.text
    (gespeichert,) = detail(client, akte_id)["titel"]
    assert (gespeichert["stelle"], gespeichert["aktenzeichen"]) == (None, None)


def test_meldung_nennt_keinen_wert(client: TestClient) -> None:
    akte_id = neue_akte(client)
    antwort = titel(client, akte_id, stelle="Amtsgericht\nGeheimstadt")
    assert antwort.status_code == 422
    assert "Geheimstadt" not in antwort.text


def test_unbekannte_akte_und_fremder_titel(client: TestClient) -> None:
    akte_id = neue_akte(client)
    andere = neue_akte(client)
    titel_id = neuer_titel(client, akte_id)
    unbekannt = "00000000-0000-0000-0000-000000000001"
    assert titel(client, unbekannt).status_code == 404
    assert client.put(f"{V}/akten/{andere}/titel/{titel_id}", json=BESCHEID).status_code == 404
    assert client.delete(f"{V}/akten/{andere}/titel/{titel_id}").status_code == 404
    assert client.delete(f"{V}/akten/{akte_id}/titel/{unbekannt}").status_code == 404


def test_titel_loeschen(umgebung: Umgebung, client: TestClient) -> None:
    akte_id = neue_akte(client)
    titel_id = neuer_titel(client, akte_id)
    pfad = f"{V}/akten/{akte_id}/titel/{titel_id}"
    assert client.delete(pfad).status_code == 204
    assert detail(client, akte_id)["titel"] == []
    assert client.delete(pfad).status_code == 404
    aktionen = [aktion for aktion, _ in audit(umgebung, "titel", akte_id)]
    assert aktionen == ["anlegen", "loeschen"]


def test_irrtuemlich_geschlossene_akte_nimmt_titel_an(client: TestClient) -> None:
    """Wie ein Aktenzeichen: E-46 sperrt nur Ereignisse, Zahlungen und Bestandteile."""
    akte_id = neue_akte(client)
    zahlung = client.post(
        f"{V}/akten/{akte_id}/zahlungen", json={"datum": "2025-03-01", "betrag": "10.00"}
    )
    assert zahlung.status_code == 201, zahlung.text
    assert client.post(f"{V}/akten/{akte_id}/irrtuemlich").status_code == 204
    titel_id = neuer_titel(client, akte_id)
    assert client.put(f"{V}/akten/{akte_id}/titel/{titel_id}", json=BESCHEID).status_code == 204
    assert client.delete(f"{V}/akten/{akte_id}/titel/{titel_id}").status_code == 204


def test_lesende_aendern_keine_titel(umgebung: Umgebung) -> None:
    client = umgebung.client
    zu_zweit(client, "haushalt_getrennt")
    akte_id = neue_akte(client)
    titel_id = neuer_titel(client, akte_id)
    assert gib_frei(client, akte_id, "lesen").status_code == 204
    als(client, GAST)
    assert [t["id"] for t in detail(client, akte_id)["titel"]] == [titel_id]
    assert titel(client, akte_id).status_code == 403
    assert client.put(f"{V}/akten/{akte_id}/titel/{titel_id}", json=BESCHEID).status_code == 403
    assert client.delete(f"{V}/akten/{akte_id}/titel/{titel_id}").status_code == 403


def test_ohne_freigabe_unsichtbar(umgebung: Umgebung) -> None:
    client = umgebung.client
    zu_zweit(client, "haushalt_getrennt")
    akte_id = neue_akte(client)
    titel_id = neuer_titel(client, akte_id)
    als(client, GAST)
    assert titel(client, akte_id).status_code == 404
    assert client.delete(f"{V}/akten/{akte_id}/titel/{titel_id}").status_code == 404


def test_geloeschte_akte_nimmt_ihre_titel_mit(client: TestClient) -> None:
    akte_id = neue_akte(client)
    titel_id = neuer_titel(client, akte_id)
    assert (
        ereignis(client, akte_id, "zustellung_vollstreckungsbescheid", titel_id).status_code == 201
    )
    assert client.delete(f"{V}/akten/{akte_id}").status_code == 204


# --- Verweis eines Ereignisses (E-59) -----------------------------------------------------------


@pytest.mark.parametrize("typ", sorted(t.value for t in TITEL_EREIGNISSE))
def test_ereignis_verweist_auf_seinen_titel(client: TestClient, typ: str) -> None:
    akte_id = neue_akte(client)
    titel_id = neuer_titel(client, akte_id)
    antwort = ereignis(client, akte_id, typ, titel_id)
    assert antwort.status_code == 201, antwort.text
    [erfasst] = [
        e for e in detail(client, akte_id)["ereignisse"] if e["id"] == antwort.json()["id"]
    ]
    assert erfasst["titel_id"] == titel_id


def test_ereignis_ohne_titel(client: TestClient) -> None:
    """Der Verweis ist optional; bestehende Ereignisse nennen keinen Titel."""
    akte_id = neue_akte(client)
    antwort = ereignis(client, akte_id, "rechtskraft", None)
    assert antwort.status_code == 201, antwort.text
    assert [e["titel_id"] for e in detail(client, akte_id)["ereignisse"]] == [None]


@pytest.mark.parametrize(
    "typ", sorted({"anerkenntnis", "titel_erhalten", "zustellung_mahnbescheid"})
)
def test_verweis_nur_bei_titelereignissen(client: TestClient, typ: str) -> None:
    assert Ereignistyp(typ) not in TITEL_EREIGNISSE
    akte_id = neue_akte(client)
    antwort = ereignis(client, akte_id, typ, neuer_titel(client, akte_id))
    assert antwort.status_code == 422, antwort.text


def test_verweis_auf_titel_einer_anderen_akte(client: TestClient) -> None:
    akte_id = neue_akte(client)
    fremd = neuer_titel(client, neue_akte(client))
    assert ereignis(client, akte_id, "rechtskraft", fremd).status_code == 404
    unbekannt = "00000000-0000-0000-0000-000000000001"
    assert ereignis(client, akte_id, "rechtskraft", unbekannt).status_code == 404


def test_titel_mit_verweis_wird_nicht_geloescht(client: TestClient) -> None:
    """Erst wenn das Ereignis gelöscht ist, lässt sich der Titel löschen."""
    akte_id = neue_akte(client)
    titel_id = neuer_titel(client, akte_id)
    ereignis_id = ereignis(client, akte_id, "rechtskraft", titel_id).json()["id"]
    pfad = f"{V}/akten/{akte_id}/titel/{titel_id}"
    antwort = client.delete(pfad)
    assert antwort.status_code == 409
    assert antwort.json()["detail"] == (
        "Auf den Titel verweisen noch Ereignisse. Entferne zuerst den Verweis."
    )
    assert client.delete(f"{V}/akten/{akte_id}/ereignisse/{ereignis_id}").status_code == 204
    assert client.delete(pfad).status_code == 204


# --- Behaupteter Titel (Kap. 5.5, P-28) ---------------------------------------------------------


def akte_mit_behauptetem_bescheid(client: TestClient) -> tuple[str, str]:
    """Hauptforderung fällig am 10.05.2021, Vollstreckungsbescheid zugestellt am 02.05.2022."""
    akte_id = neue_akte(client)
    antwort = client.post(
        f"{V}/akten/{akte_id}/bestandteile",
        json={
            "kennung": "hauptforderung",
            "art": "hauptforderung",
            "betrag": "1000.00",
            "entstanden_am": "2021-05-10",
            "faellig_am": "2021-05-10",
        },
    )
    assert antwort.status_code == 201, antwort.text
    titel_id = neuer_titel(client, akte_id, nachweis="behauptet", erlassen_am="2022-04-20")
    antwort = client.post(
        f"{V}/akten/{akte_id}/ereignisse",
        json={
            "typ": "zustellung_vollstreckungsbescheid",
            "datum": "2022-05-02",
            "titel_id": titel_id,
        },
    )
    assert antwort.status_code == 201, antwort.text
    return akte_id, titel_id


def test_behaupteter_titel_verjaehrung_in_zwei_varianten(client: TestClient) -> None:
    """Mit dem Titel endet die Verjährung am 17.05.2052, ohne ihn am 31.12.2024."""
    akte_id, _ = akte_mit_behauptetem_bescheid(client)
    akte = detail(client, akte_id, "2025-01-01")
    assert [(v["gegenstand"], v["ende"]) for v in akte["verjaehrung"]] == [
        ("hauptforderung", "2052-05-17")
    ]
    ohne = akte["verjaehrung_ohne_behauptete_titel"]
    assert [(v["gegenstand"], v["fall"], v["ende"]) for v in ohne] == [
        ("hauptforderung", "nicht_tituliert", "2024-12-31")
    ]


@pytest.mark.parametrize(
    ("stichtag", "ohne_ampel", "ohne_tage"),
    [
        ("2024-12-01", "gelb", 30),
        ("2024-11-30", "gruen", 31),
        ("2024-12-30", "gelb", 1),
        ("2024-12-31", "rot", 0),
        ("2025-01-02", "rot", -2),
    ],
)
def test_ampel_je_variante_zum_stichtag(
    client: TestClient, stichtag: str, ohne_ampel: str, ohne_tage: int
) -> None:
    """Jede Variante hat ihre eigene Ampel nach denselben Regeln wie das Fristen-Widget.

    Warnstufe der Verjährung 30 Tage vorher, Art Information (Kap. 5.4); gelb bis zum letzten
    Tag, an ihm und danach rot (Kap. 10). ``tage_bis`` ist nach dem Ende negativ.
    """
    akte_id, _ = akte_mit_behauptetem_bescheid(client)
    akte = detail(client, akte_id, stichtag)
    [mit] = akte["verjaehrung"]
    [ohne] = akte["verjaehrung_ohne_behauptete_titel"]
    assert (mit["ampel"], ohne["ampel"]) == ("gruen", ohne_ampel)
    assert ohne["tage_bis"] == ohne_tage
    assert ohne["warnstufen"] == ["2024-12-01"]


def test_restschuld_und_status_rechnen_mit_dem_behaupteten_titel(client: TestClient) -> None:
    akte_id, titel_id = akte_mit_behauptetem_bescheid(client)
    behauptet = detail(client, akte_id, "2025-01-01")
    antwort = client.put(
        f"{V}/akten/{akte_id}/titel/{titel_id}",
        json={**BESCHEID, "erlassen_am": "2022-04-20", "nachweis": "liegt_vor"},
    )
    assert antwort.status_code == 204, antwort.text
    liegt_vor = detail(client, akte_id, "2025-01-01")
    assert liegt_vor["verjaehrung_ohne_behauptete_titel"] is None
    for feld in ("berechnung", "status", "fristen", "verjaehrung"):
        assert behauptet[feld] == liegt_vor[feld], feld


def test_ohne_behaupteten_titel_keine_zweite_variante(client: TestClient) -> None:
    akte_id = neue_akte(client)
    neuer_titel(client, akte_id, nachweis="behauptet")
    assert detail(client, akte_id)["verjaehrung_ohne_behauptete_titel"] is None


def test_warnungen_der_zweiten_variante_sind_gekennzeichnet(client: TestClient) -> None:
    """Ohne Fälligkeit rechnet nur die Variante ohne den Titel keine Verjährung."""
    akte_id = neue_akte(client)
    antwort = client.post(
        f"{V}/akten/{akte_id}/bestandteile",
        json={"kennung": "hauptforderung", "art": "hauptforderung", "betrag": "1000.00"},
    )
    assert antwort.status_code == 201, antwort.text
    titel_id = neuer_titel(client, akte_id, nachweis="behauptet")
    antwort = client.post(
        f"{V}/akten/{akte_id}/ereignisse",
        json={"typ": "errichtung_titel", "datum": "2022-06-15", "titel_id": titel_id},
    )
    assert antwort.status_code == 201, antwort.text
    hinweise = detail(client, akte_id, "2025-01-01")["hinweise"]
    meldung = "hauptforderung: Fälligkeit fehlt; keine Verjährung berechnet."
    assert f"Ohne den behaupteten Titel: {meldung}" in hinweise
    assert meldung not in hinweise
