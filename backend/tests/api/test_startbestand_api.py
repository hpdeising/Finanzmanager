# SPDX-License-Identifier: AGPL-3.0-or-later
"""Startbestand aus einem Konto mit Töpfen (Fachkonzept Kap. 5.6 Nr. 1 und 11; E-72, E-78): Das
Konto zählt mit seinem ganzen Kontostand, seine Teile sind einzeln wählbar und zählen nie doppelt.
Alle Namen, Beträge und Wechselkurse sind erfunden.
"""

from collections.abc import Iterator
from decimal import Decimal
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import Engine, select

from app.kern.zeit import heute
from app.module.liquiditaet.db import Liquiditaetseinstellung
from tests.anmeldung import richte_ein
from tests.api.test_fremdwaehrung_api import geladen, guthaben, trage_ein
from tests.api.test_konten_api import K, konto, kontoangaben, neuer_umsatz, neues_konto
from tests.api.test_konten_api import offene_umgebung as offene_umgebung
from tests.api.test_rechte_api import GAST, als, zu_zweit
from tests.api.test_schluesselwechsel_api import Umgebung
from tests.api.test_unterkonten_api import topf_anlegen
from tests.api.test_vorschau_api import lies, stelle_ein

__all__ = ["geladen"]

ERSPARTES = "Erspartes, mit allen Töpfen"
URLAUB, RAD = "Erspartes: Urlaub", "Erspartes: Rad"
REST = "Erspartes: Noch nicht zugeordnet"


@pytest.fixture
def umgebung(app_engine: Engine, tmp_path: Path) -> Iterator[Umgebung]:
    with offene_umgebung(app_engine, tmp_path) as offen:
        yield offen


@pytest.fixture
def client(umgebung: Umgebung) -> TestClient:
    richte_ein(umgebung.client)
    return umgebung.client


def erspartes(client: TestClient, stand: str = "100.00", **werte: object) -> str:
    """Konto mit diesem Stand, darin 300 im Topf „Urlaub“ und 200 im Topf „Rad“, laut Umsätzen."""
    konto_id = neues_konto(
        client, **{"name": "Erspartes", "art": "sparen", "bekannter_stand": stand, **werte}
    )
    for name, betrag in (("Urlaub", "300.00"), ("Rad", "200.00")):
        topf = topf_anlegen(client, konto_id, name, waehrung=werte.get("waehrung", "EUR"))
        neuer_umsatz(client, topf, betrag, buchungstag="2024-12-01")
    return konto_id


def gib_an(client: TestClient, konto_id: str, **staende: str) -> None:
    toepfe = {k["name"]: k["id"] for k in client.get(f"{K}/bankkonten").json() if k["topf"]}
    angaben = [{"topf_id": toepfe[name], "stand": stand} for name, stand in staende.items()]
    antwort = client.put(f"{K}/bankkonten/{konto_id}/verteilung", json={"toepfe": angaben})
    assert antwort.status_code == 204, antwort.text


def bestaende(client: TestClient) -> dict[str, Any]:
    return {b["bezeichnung"]: b for b in lies(client, "einstellung")["geldbestaende"]}


def betraege(client: TestClient) -> dict[str, tuple[str | None, bool]]:
    return {name: (b["betrag"], b["unklar"]) for name, b in bestaende(client).items()}


def waehle(client: TestClient, *namen: str) -> None:
    alle = bestaende(client)
    antwort = stelle_ein(client, geldbestaende=[alle[name]["kennung"] for name in namen])
    assert antwort.status_code == 204, antwort.text


def gewaehlt(client: TestClient) -> list[str]:
    return [name for name, b in bestaende(client).items() if b["gewaehlt"]]


def start(client: TestClient) -> tuple[str, list[str] | None]:
    """Startbestand und wovor die Vorschau warnt."""
    v = lies(client, "vorschau")
    unklar = v["startbestand_unklar"]
    assert v["fehlende_bestaende"] == 0
    return v["startbestand"], None if unklar is None else unklar["namen"]


@pytest.mark.parametrize(
    ("auswahl", "erwartet"),
    [
        ([ERSPARTES], ("100.00", None)),
        ([ERSPARTES, URLAUB, RAD], ("100.00", None)),
        ([ERSPARTES, RAD], ("100.00", None)),
        ([URLAUB], ("300.00", [URLAUB])),
        ([URLAUB, RAD], ("500.00", [RAD, URLAUB])),
    ],
    ids=["nur Konto", "Konto und alle Töpfe", "Konto und ein Topf", "ein Topf", "alle Töpfe"],
)
def test_konto_zaehlt_ganz_und_seine_teile_nie_doppelt(
    client: TestClient, auswahl: list[str], erwartet: tuple[str, list[str] | None]
) -> None:
    erspartes(client)
    waehle(client, *auswahl)
    assert start(client) == erwartet
    # Gespeichert wird das Konto ohne seine Teile.
    assert gewaehlt(client) == ([ERSPARTES] if ERSPARTES in auswahl else sorted(auswahl))
    # Die Vermögenslage hängt nicht an der Auswahl; dort zählt jeder Betrag einmal.
    assert guthaben(client)[0] == "100.00"


@pytest.mark.parametrize("angegeben", [False, True], ids=["ohne Angaben", "mit Angaben"])
@pytest.mark.parametrize(
    ("stand", "rest"), [("100.00", "-400.00"), ("500.00", "0.00"), ("620.00", "120.00")]
)
def test_teile_eines_kontos(client: TestClient, stand: str, rest: str, angegeben: bool) -> None:
    konto_id = erspartes(client, stand)
    if angegeben:
        gib_an(client, konto_id, Urlaub="300.00", Rad="200.00")
    assert konto(client, konto_id)["stand"] == rest
    unklar = rest.startswith("-") and not angegeben
    erwartet = {
        ERSPARTES: (stand, False),
        URLAUB: ("300.00", unklar),
        RAD: ("200.00", unklar),
    }
    if rest == "120.00":  # Null oder weniger wird nicht angeboten.
        erwartet[REST] = (rest, False)
    assert betraege(client) == erwartet
    ganzes = bestaende(client)[ERSPARTES]["kennung"]
    # Die Teile stehen gleich nach ihrem Konto.
    [erstes, *teile] = bestaende(client).values()
    assert (erstes["teil_von"], {t["teil_von"] for t in teile}) == (None, {ganzes})


def test_nicht_zugeordnet_bleibt_gewaehlt_auch_wenn_es_negativ_wird(client: TestClient) -> None:
    konto_id = erspartes(client, "620.00")
    waehle(client, REST, URLAUB)
    assert start(client) == ("420.00", None)
    neuer_umsatz(client, konto_id, "-270.00", buchungstag="2025-01-15")
    assert betraege(client)[REST] == ("-150.00", True)
    assert start(client) == ("150.00", [REST, URLAUB])
    # Alle Teile zusammen sind das ganze Konto; wie viel wo liegt, ist dann gleichgültig.
    waehle(client, REST, URLAUB, RAD)
    assert start(client) == ("350.00", None)
    kennung = bestaende(client)[REST]["kennung"]
    waehle(client, URLAUB)
    assert REST not in bestaende(client)
    # Neu wählen lässt es sich so nicht.
    assert stelle_ein(client, geldbestaende=[kennung]).status_code == 422


def test_nach_angaben_fuer_alle_toepfe_ist_auch_der_rest_nicht_unklar(client: TestClient) -> None:
    konto_id = erspartes(client, "620.00")
    waehle(client, REST, URLAUB)
    neuer_umsatz(client, konto_id, "-270.00", buchungstag="2025-01-15")
    gib_an(client, konto_id, Urlaub="300.00")
    assert start(client) == ("150.00", [REST])
    gib_an(client, konto_id, Rad="200.00")
    assert start(client) == ("150.00", None)


def test_gespeicherte_teile_eines_gewaehlten_kontos_zaehlen_nicht(
    umgebung: Umgebung, client: TestClient
) -> None:
    """Auch wenn sie in der Datenbank stehen, etwa aus einer anderen Fassung."""
    erspartes(client)
    waehle(client, ERSPARTES)
    alle = [b["kennung"] for b in bestaende(client).values()]
    with umgebung.fabrik() as session:
        session.scalars(select(Liquiditaetseinstellung)).one().geldbestaende = alle
        session.commit()
    assert start(client) == ("100.00", None)


def test_fremde_waehrung_mit_und_ohne_kurs(client: TestClient, geladen: None) -> None:
    """2 Dollar sind ein Euro. Die Summe passt zu den einzeln gerundeten Teilen."""
    dollar = erspartes(client, "620.01", waehrung="USD", iban=None)
    ganzes = "Erspartes (USD), mit allen Töpfen"
    assert betraege(client) == {
        ganzes: ("310.01", False),
        f"{URLAUB} (USD)": ("150.00", False),
        f"{RAD} (USD)": ("100.00", False),
        f"{REST} (USD)": ("60.01", False),
    }
    waehle(client, ganzes)
    assert start(client) == ("310.01", None)
    assert guthaben(client)[0] == "310.01"
    # In der Kontenliste steht dazu derselbe Betrag und nicht nur der Rest.
    k = konto(client, dollar)
    assert (k["umrechnung"]["betrag"], k["umrechnung_mit_toepfen"]["betrag"]) == ("60.01", "310.01")

    dinar = erspartes(client, "620.000", waehrung="KWD", iban=None, name="Reserve")
    ohne = "Reserve (KWD), mit allen Töpfen"
    assert betraege(client)[ohne] == (None, False)
    assert konto(client, dinar)["umrechnung_mit_toepfen"] is None
    kennungen = [bestaende(client)[n]["kennung"] for n in (ganzes, ohne)]
    abgelehnt = stelle_ein(client, geldbestaende=kennungen)
    assert (abgelehnt.status_code, "Wechselkurs" in abgelehnt.json()["detail"]) == (422, True)
    trage_ein(client, "KWD", "2025-01-01", "0.5")
    assert stelle_ein(client, geldbestaende=kennungen).status_code == 204
    assert start(client) == ("1550.01", None)
    [eigener] = client.get("/api/wechselkurse").json()["eigene"]
    client.delete(f"/api/wechselkurse/eigene/{eigener['id']}")
    # Fällt der Kurs weg, zählt das Konto nicht mit, und zwar als eines.
    v = lies(client, "vorschau")
    assert (v["startbestand"], v["bestaende_ohne_kurs"]) == ("310.01", 1)


def _schliesse(client: TestClient, konto_id: str, **werte: object) -> None:
    antwort = client.put(
        f"{K}/bankkonten/{konto_id}",
        json=kontoangaben(**{"geschlossen_am": heute().isoformat(), **werte}),
    )
    assert antwort.status_code == 204, antwort.text


def test_geschlossener_topf(client: TestClient) -> None:
    konto_id = neues_konto(client, name="Erspartes", art="sparen")
    leer = topf_anlegen(client, konto_id, "Urlaub")
    waehle(client, ERSPARTES)
    topf = {"name": "Urlaub", "art": "sparen", "hauptkonto_id": konto_id, "topf": True}
    ohne = dict.fromkeys(("iban", "bank", "bekannter_stand", "bekannt_am"))
    _schliesse(client, leer, **topf, **ohne)
    # Ohne offenen Topf ist es wieder ein Konto wie jedes andere.
    assert betraege(client) == {"Erspartes": ("1000.00", False)}
    assert start(client) == ("1000.00", None)


def test_geld_in_einem_geschlossenen_topf_zaehlt_mit_dem_konto(client: TestClient) -> None:
    """Mit dem Konto schließen seine Töpfe; öffnet es wieder, bleiben sie zu."""
    konto_id = erspartes(client, "620.00")
    angaben = {"name": "Erspartes", "art": "sparen", "bekannter_stand": "620.00"}
    _schliesse(client, konto_id, **angaben)
    assert bestaende(client) == {}
    _schliesse(client, konto_id, **angaben, geschlossen_am=None)
    assert betraege(client) == {"Erspartes": ("620.00", False)}
    assert konto(client, konto_id)["stand"] == "120.00"


def test_topf_entsteht_nach_der_auswahl(client: TestClient) -> None:
    konto_id = neues_konto(client, name="Erspartes", art="sparen")
    waehle(client, "Erspartes")
    assert start(client) == ("1000.00", None)
    topf_anlegen(client, konto_id, "Urlaub")
    gib_an(client, konto_id, Urlaub="300.00")
    assert gewaehlt(client) == [ERSPARTES]
    assert start(client) == ("1000.00", None)


def test_zwei_personen_waehlen_fuer_sich(umgebung: Umgebung) -> None:
    client = umgebung.client
    zu_zweit(client, "haushalt_gemeinsam")
    erspartes(client, sichtbar=True)
    neues_konto(client, name="Geheim", iban=None)
    waehle(client, URLAUB)
    als(client, GAST)
    assert list(bestaende(client)) == [ERSPARTES, *(n for n in bestaende(client) if ": " in n)]
    assert (gewaehlt(client), start(client)) == ([], ("0.00", None))
    waehle(client, ERSPARTES)
    assert start(client) == ("100.00", None)
    assert Decimal(guthaben(client)[0]) == 100
