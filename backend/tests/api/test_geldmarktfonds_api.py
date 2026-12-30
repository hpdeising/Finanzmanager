# SPDX-License-Identifier: AGPL-3.0-or-later
"""Geldmarktfonds als Konto über die Schnittstelle (Fachkonzept Kap. 5.11, 8, 11.1, 12; E-84). Alle
Beträge und die ISIN sind erfunden.
"""

import logging
from collections.abc import Iterator
from datetime import timedelta
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import Engine, func, select

from app.kern.zeit import heute
from app.module.konten.db import Fondszeile
from tests.anmeldung import ANMELDENAME, richte_ein
from tests.api.test_gegenseiten_api import beantworte, neu, uebersicht, vorschlag
from tests.api.test_kategorien_api import kategorien, monat
from tests.api.test_konten_api import K, konten, konto, neues_konto, offene_umgebung, umsaetze
from tests.api.test_rechte_api import GAST, als, zu_zweit
from tests.api.test_schluesselwechsel_api import Umgebung
from tests.api.test_unterkonten_api import anfrage, bank, lies_ein, namens, vorschau
from tests.module.konten.geldmarktdatei import ANDERE_ISIN, ISIN, Fondsbau, beispiel
from tests.module.konten.revolutdatei import Auszugsbau

FONDS = "Revolut Geldmarktfonds"


@pytest.fixture
def umgebung(app_engine: Engine, tmp_path: Path) -> Iterator[Umgebung]:
    with offene_umgebung(app_engine, tmp_path) as offen:
        yield offen


@pytest.fixture
def client(umgebung: Umgebung) -> TestClient:
    richte_ein(umgebung.client)
    return umgebung.client


def betraege(client: TestClient, **filter_: Any) -> list[str]:
    """Der älteste zuerst, ohne stornierte."""
    return [
        u["betrag"]
        for u in reversed(umsaetze(client, **filter_)["umsaetze"])
        if u["stand"] == "gebucht"
    ]


def gemerkt(umgebung: Umgebung) -> int:
    with umgebung.fabrik() as session:
        return session.scalar(select(func.count()).select_from(Fondszeile)) or 0


def import_von(client: TestClient, konto_id: str) -> str:
    return client.get(f"{K}/bankkonten/{konto_id}/importe").json()[0]["id"]


def storniere_import(client: TestClient, konto_id: str) -> None:
    antwort = client.post(f"{K}/importe/{import_von(client, konto_id)}/storno")
    assert antwort.status_code == 204, antwort.text


# --- Erster Auszug ------------------------------------------------------------------------------


@pytest.mark.parametrize("waehrung", ["EUR", "USD"])
def test_beispiel(client: TestClient, waehrung: str) -> None:
    plan = vorschau(client, beispiel(waehrung).daten())
    assert plan["format"] == "revolut_geldmarkt"
    [k] = plan["konten"]
    name = FONDS if waehrung == "EUR" else f"{FONDS} USD"
    assert (k["name"], k["art"], k["waehrung"], k["wahl"]) == (
        name,
        "geldmarktfonds",
        waehrung,
        "neu",
    )
    assert (k["plan"]["neu"], k["plan"]["anfang_fehlt"], k["plan"]["frage"]) == (6, False, None)
    # Die Vorschau zählt den Kauf, der die Wiederanlage ist.
    assert {(u["grund"], u["zeilen"]) for u in plan["uebergangen"]} == {("wiederanlage", 1)}
    lies_ein(client, beispiel(waehrung).daten())
    ist = namens(client, name)
    assert (ist["art"], ist["stand"], ist["bank"]) == ("geldmarktfonds", "60.05", "Revolut")
    assert betraege(client) == ["100.00", "0.02", "0.03", "0.02", "-40.00", "-0.02"]


def test_zinsen_und_umschichtungen(client: TestClient) -> None:
    """Zugang und Abgang sind keine Einnahme oder Ausgabe; der Zins des Tages ist eine."""
    lies_ein(client, beispiel().daten())
    zeilen = list(reversed(umsaetze(client)["umsaetze"]))
    assert [z["zuordnung"] and z["zuordnung"]["art"] for z in zeilen] == [
        "umschichtung",
        *[None] * 3,
        *["umschichtung"] * 2,
    ]
    zins = zeilen[1]
    assert (zins["betrag"], zins["gebuehr"], zins["vor_gebuehr"]) == ("0.02", "0.0012", "0.0212")
    [teil] = zins["kategorien"]
    assert teil["kategorie_id"] == kategorien(client)["Zinsen und Erträge"]["id"]
    uebersicht_ = monat(client, "2025-03-31")
    assert (uebersicht_["einnahmen"], uebersicht_["ausgaben"]) == ("0.07", "0.00")


def test_tag_mit_mehr_gebuehr_als_zins(client: TestClient) -> None:
    lies_ein(client, Fondsbau().kauf("10.00").zins("0.0010", "0.0110").daten())
    zeile = next(u for u in umsaetze(client)["umsaetze"] if u["betrag"] == "-0.01")
    [teil] = zeile["kategorien"]
    assert teil["kategorie_id"] == kategorien(client)["Gebühren und Steuern"]["id"]


def test_umbenannte_kategorie_bekommt_nichts(client: TestClient) -> None:
    neues_konto(client)
    zinsen = kategorien(client)["Zinsen und Erträge"]["id"]
    antwort = client.put(
        f"{K}/kategorien/{zinsen}", json={"name": "Anderes", "ausgeblendet": False}
    )
    assert antwort.status_code < 300, antwort.text
    lies_ein(client, Fondsbau().kauf("10.00").zins("0.0212").daten())
    zins = next(u for u in umsaetze(client)["umsaetze"] if u["betrag"] == "0.02")
    assert (zins["kategorien"], zins["zuordnung"]) == ([], None)


def test_csv_und_excel_sind_dieselbe_datei(client: TestClient) -> None:
    lies_ein(client, beispiel("USD").daten())
    vorher = konten(client)
    plan = vorschau(client, beispiel("USD").excel())["konten"][0]["plan"]
    assert (plan["neu"], plan["bekannt"]) == (0, 6)
    lies_ein(client, beispiel("USD").excel())
    assert konten(client) == vorher


def test_zaehlt_im_vermoegen_bei_den_konten(client: TestClient) -> None:
    lies_ein(client, beispiel().daten())
    antwort = client.get("/api/vermoegen")
    assert antwort.status_code == 200, antwort.text
    assert "60.05" in antwort.text


# --- Wiederanlage über das Dateiende ------------------------------------------------------------


def geteilt(*, ausgezahlt: bool) -> Fondsbau:
    bau = Fondsbau().kauf("100.00").tag_spaeter().zins("0.0512").reinvestiert("0.05")
    bau.tag_spaeter(3)
    return bau.ausgezahlt("0.05") if ausgezahlt else bau.kauf("0.05")


@pytest.mark.parametrize(("ausgezahlt", "stand"), [(False, "100.05"), (True, "100.00")])
def test_offene_wiederanlage_am_dateiende(
    umgebung: Umgebung, client: TestClient, ausgezahlt: bool, stand: str
) -> None:
    bau = geteilt(ausgezahlt=ausgezahlt)
    lies_ein(client, bau.daten(slice(0, 4)))
    assert gemerkt(umgebung) == 1
    lies_ein(client, bau.daten(slice(4, None)))
    assert namens(client, FONDS)["stand"] == stand
    assert betraege(client) == ["100.00", "0.05", *(["-0.05"] if ausgezahlt else [])]
    assert gemerkt(umgebung) == (1 if ausgezahlt else 2)


@pytest.mark.parametrize("ausgezahlt", [False, True])
def test_spaeterer_auszug_zuerst(client: TestClient, ausgezahlt: bool) -> None:
    """Der Kauf gilt zuerst als Zugang; der ältere Auszug zeigt, dass er die Wiederanlage war."""
    bau = geteilt(ausgezahlt=ausgezahlt)
    lies_ein(client, bau.daten(slice(4, None)))
    assert betraege(client) == ["-0.05" if ausgezahlt else "0.05"]
    plan = vorschau(client, bau.daten(slice(0, 4)))["konten"][0]["plan"]
    assert plan["wiederanlagen_storniert"] == (0 if ausgezahlt else 1)
    lies_ein(client, bau.daten(slice(0, 4)))
    assert namens(client, FONDS)["stand"] == ("100.00" if ausgezahlt else "100.05")
    # Danach ändert keine der beiden Dateien noch etwas.
    vorher = konten(client)
    for teil in (slice(0, 4), slice(4, None)):
        lies_ein(client, bau.daten(teil))
    assert konten(client) == vorher


def test_auszug_nur_mit_wiederanlage(umgebung: Umgebung, client: TestClient) -> None:
    """Aus der Datei wird kein Umsatz; sie ist trotzdem einlesbar."""
    bau = geteilt(ausgezahlt=False)
    lies_ein(client, bau.daten(slice(0, 3)))
    ergebnis = lies_ein(client, bau.daten(slice(3, 4)))
    assert (ergebnis["neu"], ergebnis["konten"][0]["import_id"]) == (0, None)
    assert gemerkt(umgebung) == 1
    lies_ein(client, bau.daten(slice(4, None)))
    assert namens(client, FONDS)["stand"] == "100.05"


def test_zwei_gleich_hohe_kaeufe(client: TestClient) -> None:
    """Nur einer ist die Wiederanlage, der andere ein Zugang."""
    bau = Fondsbau().kauf("100.00").tag_spaeter().zins("0.0512").reinvestiert("0.05")
    lies_ein(client, bau.kauf("0.05").kauf("0.05").daten())
    assert betraege(client) == ["100.00", "0.05", "0.05"]
    assert namens(client, FONDS)["stand"] == "100.10"


# --- Stand --------------------------------------------------------------------------------------


def test_datei_ohne_anfang_fragt_nach_dem_stand(client: TestClient) -> None:
    bau = Fondsbau().verkauf("40.00").tag_spaeter().zins("0.0212")
    plan = vorschau(client, bau.daten())["konten"][0]["plan"]
    assert plan["anfang_fehlt"] is True
    angabe = {"nummer": 1, "bekannter_stand": {"tag": "2025-03-31", "betrag": "60.02"}}
    plan = vorschau(client, bau.daten(), angabe)["konten"][0]["plan"]
    assert (plan["anfang_fehlt"], plan["nachher"]["stand_heute"]) == (False, "60.02")
    assert plan["uebernimmt_stand"] is True
    lies_ein(client, bau.daten(), angabe)
    ist = namens(client, FONDS)
    assert (ist["stand"], ist["bekannter_stand"], ist["bekannt_am"]) == (
        "60.02",
        "60.02",
        "2025-03-31",
    )
    # Mit einem bekannten Stand fragt der nächste Auszug nicht mehr.
    weiter = Fondsbau(tag="2025-04-02").verkauf("50.00")
    plan = vorschau(client, weiter.daten())["konten"][0]["plan"]
    assert (plan["anfang_fehlt"], plan["nachher"]["stand_heute"]) == (False, "10.02")


def stimmt(betrag: str) -> dict[str, Any]:
    """Der berechnete Stand gilt ab heute als bekannter."""
    return {"nummer": 1, "bekannter_stand": {"tag": heute().isoformat(), "betrag": betrag}}


def fondsplan(client: TestClient, daten: bytes, *angaben: dict[str, Any]) -> Any:
    [k] = vorschau(client, daten, *angaben)["konten"]
    return k["plan"]


def seit_kurzem() -> Fondsbau:
    """Kauf vor zehn Tagen, Zins vor neun."""
    bau = Fondsbau(tag=(heute() - timedelta(days=10)).isoformat())
    return bau.kauf("100.00").tag_spaeter().zins("0.0212")


def test_berechneter_stand_stimmt(client: TestClient) -> None:
    daten = beispiel().daten()
    assert fondsplan(client, daten)["stand_weicht_ab"] is False
    lies_ein(client, daten, stimmt("60.05"))
    ist = namens(client, FONDS)
    assert (ist["stand"], ist["bekannter_stand"], ist["bekannt_am"], ist["stand_fehlt"]) == (
        "60.05",
        "60.05",
        heute().isoformat(),
        False,
    )
    assert ist["anfangsbestand"] == "0.00"


def test_ohne_antwort_bleibt_der_stand_unbekannt(client: TestClient) -> None:
    lies_ein(client, beispiel().daten())
    assert namens(client, FONDS)["bekannter_stand"] is None
    # Derselbe Auszug noch einmal, jetzt mit Antwort: Neue Umsätze braucht es dafür nicht.
    ergebnis = lies_ein(client, beispiel().daten(), stimmt("60.05"))
    assert (ergebnis["neu"], namens(client, FONDS)["bekannter_stand"]) == (0, "60.05")


@pytest.mark.parametrize("ueberlappt", [False, True])
def test_auszug_nach_stimmt_fragt_nicht_erneut(client: TestClient, ueberlappt: bool) -> None:
    """Was am bestätigten Tag noch kam, war nicht enthalten: Ohne es geht die Rechnung auf."""
    bau = seit_kurzem()
    lies_ein(client, bau.daten(), stimmt("100.02"))
    vorher = len(bau.zeilen)
    bau.am(f"{heute()} 00:00:01").zins("0.0312")
    daten = bau.daten(slice(1 if ueberlappt else vorher, None))
    plan = fondsplan(client, daten)
    assert (plan["frage"], plan["stand_weicht_ab"]) == (None, False)
    assert plan["nachher"]["stand_heute"] == "100.05"
    lies_ein(client, daten)
    ist = namens(client, FONDS)
    assert (ist["stand"], ist["bekannter_stand"], ist["anfangsbestand"]) == (
        "100.05",
        "100.02",
        "0.00",
    )


def test_fehlender_umsatz_vor_dem_bekannten_stand_faellt_auf(client: TestClient) -> None:
    """Die Bank nennt nachträglich einen Zins aus der Zeit, für die der Stand bestätigt ist."""
    bau = seit_kurzem()
    lies_ein(client, bau.daten(), stimmt("100.02"))
    daten = bau.tag_spaeter().zins("0.0312").daten()
    plan = fondsplan(client, daten)
    assert (plan["stand_weicht_ab"], plan["nachher"]["stand_heute"]) == (True, "100.02")
    # Mit dem Stand aus der App geht es wieder auf.
    assert fondsplan(client, daten, stimmt("100.05"))["stand_weicht_ab"] is False
    lies_ein(client, daten, stimmt("100.05"))
    assert namens(client, FONDS)["anfangsbestand"] == "0.00"
    assert fondsplan(client, daten)["stand_weicht_ab"] is False


def test_abweichung_wird_nur_einmal_gemeldet(client: TestClient) -> None:
    bau = seit_kurzem()
    lies_ein(client, bau.daten(), stimmt("100.02"))
    lies_ein(client, bau.tag_spaeter().zins("0.0312").daten())
    daten = bau.am(f"{heute()} 00:00:01").kauf("5.00").daten()
    assert (
        fondsplan(client, daten, {"nummer": 1, "im_stand_enthalten": False})["stand_weicht_ab"]
        is False
    )


def test_genannter_stand_mit_umsaetzen_die_der_datei_noch_fehlen(client: TestClient) -> None:
    """Die App war schon weiter als die Datei. Der nächste Auszug bringt den Rest, auch vom Tag
    des Stands, und fragt nichts."""
    bau = seit_kurzem()
    lies_ein(client, bau.daten(), stimmt("100.08"))
    assert namens(client, FONDS)["anfangsbestand"] == "0.06"
    bau.tag_spaeter().zins("0.0312").am(f"{heute()} 00:00:01").zins("0.0312")
    plan = fondsplan(client, bau.daten())
    assert (plan["frage"], plan["stand_weicht_ab"]) == (None, False)
    assert plan["nachher"]["anfangsbestand"] == "0.00"
    lies_ein(client, bau.daten())
    assert namens(client, FONDS)["stand"] == "100.08"


def test_tagesfrage_bleibt_wenn_die_rechnung_nicht_aufgeht(client: TestClient) -> None:
    """Fehlt der Anfang, weiß nur die Person, was am Tag des Stands schon enthalten war."""
    bau = Fondsbau(tag=(heute() - timedelta(days=5)).isoformat()).verkauf("40.00")
    lies_ein(client, bau.daten(), stimmt("60.00"))
    daten = bau.am(f"{heute()} 00:00:01").kauf("5.00").daten()
    plan = fondsplan(client, daten)
    assert (plan["frage"]["antwort"], plan["stand_weicht_ab"]) == ("offen", False)


def test_aelterer_auszug_nach_bekanntem_stand(client: TestClient) -> None:
    """Er verschiebt nur den Beginn; der bekannte Stand passt weiter."""
    bau = beispiel()
    lies_ein(client, bau.daten(slice(7, None)), stimmt("60.05"))
    daten = bau.daten(slice(0, 7))
    assert fondsplan(client, daten)["stand_weicht_ab"] is False
    lies_ein(client, daten)
    ist = namens(client, FONDS)
    assert (ist["stand"], ist["anfangsbestand"]) == ("60.05", "0.00")


def test_storno_nach_stimmt(client: TestClient) -> None:
    """Der bekannte Stand bleibt fester Punkt, auch ohne Umsätze (E-76)."""
    lies_ein(client, beispiel().daten(), stimmt("60.05"))
    storniere_import(client, namens(client, FONDS)["id"])
    assert namens(client, FONDS)["stand"] == "60.05"
    [k] = vorschau(client, beispiel().daten(), nochmal=True)["konten"]
    assert (k["plan"]["frage"], k["plan"]["stand_weicht_ab"]) == (None, False)
    lies_ein(client, beispiel().daten(), nochmal=True)
    ist = namens(client, FONDS)
    assert (ist["stand"], ist["anfangsbestand"]) == ("60.05", "0.00")


def test_bekannter_stand_unter_den_umsaetzen_weicht_ab(client: TestClient) -> None:
    """Der Anfangsbestand wäre negativ; das kann ein Fonds nicht sein."""
    vorhanden = neues_konto(
        client,
        art="geldmarktfonds",
        name="Geldmarkt",
        bank="Revolut",
        iban=None,
        bekannter_stand="50.00",
        bekannt_am=heute().isoformat(),
    )
    [k] = vorschau(client, beispiel().daten())["konten"]
    assert (k["konto_id"], k["plan"]["stand_weicht_ab"]) == (vorhanden, True)


def test_mehrere_vorhandene_fondskonten_zur_auswahl(client: TestClient) -> None:
    """Eines allein schlägt das Programm vor; bei zweien fragt es nach (E-78)."""
    angaben: dict[str, Any] = {
        **{"art": "geldmarktfonds", "bank": "Revolut", "iban": None},
        **{"bekannter_stand": None, "bekannt_am": None},
    }
    erstes = neues_konto(client, name="Geldmarkt", **angaben)
    [k] = vorschau(client, beispiel().daten())["konten"]
    assert (k["weg"], k["konto_id"], k["gleiche_bank"]) == ("vorschlag", erstes, [])
    zweites = neues_konto(client, name="Geldmarkt zwei", **angaben)
    [k] = vorschau(client, beispiel().daten())["konten"]
    assert (k["weg"], k["gleiche_bank"]) == ("neu", [erstes, zweites])


def test_datei_ohne_anfang_geht_auch_ohne_angabe(client: TestClient) -> None:
    """Dann gilt E-76: Der Anfang ist null, und das Programm sagt, dass er nicht bekannt ist."""
    lies_ein(client, Fondsbau().verkauf("40.00").daten())
    ist = namens(client, FONDS)
    assert (ist["stand"], ist["bekannter_stand"]) == ("-40.00", None)


def test_aufgeloester_fonds(client: TestClient) -> None:
    bau = Fondsbau().kauf("100.00").tag_spaeter().zins("0.0512").tag_spaeter()
    lies_ein(client, bau.verkauf("100.00").ausgezahlt("0.05").daten())
    ist = namens(client, FONDS)
    assert ist["stand"] == "0.00"
    angaben = {
        **{s: ist[s] for s in ("art", "name", "bank", "iban", "waehrung", "hauptkonto_id")},
        "geschlossen_am": heute().isoformat(),
    }
    antwort = client.put(f"{K}/bankkonten/{ist['id']}", json=angaben)
    assert antwort.status_code == 204, antwort.text


@pytest.mark.parametrize(
    ("stand", "meldung"),
    [
        ({"tag": "2999-01-01", "betrag": "1.00"}, "Zukunft"),
        ({"tag": "2025-03-31", "betrag": "1.005"}, "Nachkommastellen"),
    ],
)
def test_unpassender_stand(client: TestClient, stand: dict[str, str], meldung: str) -> None:
    antwort = client.post(
        f"{K}/auszuege/vorschau",
        json=anfrage(beispiel().daten(), {"nummer": 1, "bekannter_stand": stand}),
    )
    assert antwort.status_code == 422, antwort.text
    assert meldung in antwort.text


def test_stand_nur_beim_geldmarktfonds(client: TestClient) -> None:
    angabe = {"nummer": 1, "bekannter_stand": {"tag": "2025-03-31", "betrag": "1.00"}}
    antwort = client.post(
        f"{K}/auszuege/vorschau",
        json=anfrage(Auszugsbau(Giro="5.00").zeile("-1.00").daten(), angabe),
    )
    assert antwort.status_code == 422


def test_ohne_toepfe(client: TestClient) -> None:
    lies_ein(client, beispiel().daten())
    fonds = namens(client, FONDS)["id"]
    topf = {"art": "sparen", "name": "Topf", "topf": True, "hauptkonto_id": fonds}
    antwort = client.post(f"{K}/bankkonten", json=topf)
    assert antwort.status_code == 409, antwort.text
    sparen = neues_konto(client, art="sparen", name="Tagesgeld", iban=None)
    antwort = client.post(f"{K}/bankkonten", json=topf | {"hauptkonto_id": sparen})
    assert antwort.status_code == 201, antwort.text
    antwort = client.put(
        f"{K}/bankkonten/{sparen}", json={"art": "geldmarktfonds", "name": "Tagesgeld"}
    )
    assert antwort.status_code == 409, antwort.text


# --- Weitere Auszüge ----------------------------------------------------------------------------


def test_ueberlappende_auszuege(client: TestClient) -> None:
    bau = beispiel()
    lies_ein(client, bau.daten(slice(0, 6)))
    plan = vorschau(client, bau.daten(slice(2, None)))["konten"][0]
    assert (plan["weg"], plan["wahl"]) == ("bekannt", "vorhanden")
    lies_ein(client, bau.daten(slice(2, None)))
    assert namens(client, FONDS)["stand"] == "60.05"


def test_storno_und_erneutes_einlesen(umgebung: Umgebung, client: TestClient) -> None:
    lies_ein(client, beispiel().daten())
    fonds = namens(client, FONDS)["id"]
    assert gemerkt(umgebung) == 2
    storniere_import(client, fonds)
    assert (konto(client, fonds)["stand"], gemerkt(umgebung)) == ("0.00", 0)
    plan = vorschau(client, beispiel().daten())["konten"][0]["plan"]
    assert (plan["neu"], plan["storniert"]) == (0, 6)
    lies_ein(client, beispiel().daten(), nochmal=True)
    assert (konto(client, fonds)["stand"], gemerkt(umgebung)) == ("60.05", 2)


def test_zwei_fonds_sind_zwei_konten(client: TestClient) -> None:
    lies_ein(client, beispiel().daten())
    [k] = vorschau(client, Fondsbau(isin=ANDERE_ISIN).kauf("5.00").daten())["konten"]
    assert k["wahl"] == "neu"
    lies_ein(client, Fondsbau(isin=ANDERE_ISIN).kauf("5.00").daten())
    assert sorted(k["stand"] for k in konten(client)) == ["5.00", "60.05"]


def test_unlesbare_zeilen_brauchen_eine_bestaetigung(client: TestClient) -> None:
    bau = Fondsbau().kauf("10.00")
    bau.roh(f"BUY EUR Class R {ISIN}", "5,00", "1.01", "5")
    plan = vorschau(client, bau.daten())
    assert [f["nummer"] for f in plan["fehler"]] == [2]
    antwort = client.post(f"{K}/auszuege", json=anfrage(bau.daten()))
    assert antwort.status_code == 422
    lies_ein(client, bau.daten(), trotz_luecken=True)
    assert namens(client, FONDS)["stand"] == "10.00"


# --- Schon angelegtes Konto ---------------------------------------------------------------------


def test_vorhandenes_konto_geldmarkt_wird_vorgeschlagen(client: TestClient) -> None:
    andere = neues_konto(client, art="sparen", name="Tagesgeld", iban=None, waehrung="USD")
    vorhanden = neues_konto(
        client,
        art="sparen",
        name="Revolut Geldmarkt USD",
        iban=None,
        waehrung="USD",
        bekannter_stand=None,
        bekannt_am=None,
    )
    [k] = vorschau(client, beispiel("USD").daten())["konten"]
    assert (k["weg"], k["wahl"], k["konto_id"]) == ("vorschlag", "vorhanden", vorhanden)
    assert k["art"] == "geldmarktfonds"
    lies_ein(client, beispiel("USD").daten())
    assert konto(client, vorhanden)["art"] == "geldmarktfonds"
    assert konto(client, vorhanden)["name"] == "Revolut Geldmarkt USD"
    assert konto(client, andere)["art"] == "sparen"
    [k] = vorschau(client, beispiel("USD").daten())["konten"]
    assert (k["weg"], k["konto_id"]) == ("bekannt", vorhanden)


def test_fonds_passt_nicht_in_jedes_konto(client: TestClient) -> None:
    giro = neues_konto(client)
    dollar = neues_konto(client, art="sparen", name="Dollar", iban=None, waehrung="USD")
    [k] = vorschau(client, beispiel().daten(), konto_id=giro)["konten"]
    assert k["wahl"] == "neu"
    for konto_id in (giro, dollar):
        antwort = client.post(
            f"{K}/auszuege/vorschau",
            json=anfrage(
                beispiel().daten(), {"nummer": 1, "wahl": "vorhanden", "konto_id": konto_id}
            ),
        )
        assert antwort.status_code == 422, antwort.text


def test_unterkonto_des_giros_derselben_bank(client: TestClient) -> None:
    lies_ein(client, Auszugsbau(Giro="500.00").zeile("-1.00").daten())
    giro = namens(client, "Revolut Giro")["id"]
    [k] = vorschau(client, beispiel().daten())["konten"]
    assert k["unter_id"] == giro
    lies_ein(client, beispiel().daten())
    assert namens(client, FONDS)["hauptkonto_id"] == giro


# --- Gegenseite ---------------------------------------------------------------------------------


@pytest.mark.parametrize("text", ["To Flexible Geldmarktfonds", "Von Flexible Geldmarktfonds"])
def test_fester_text_nennt_den_fonds(client: TestClient, text: str) -> None:
    lies_ein(client, Auszugsbau(Giro="500.00").zeile("-50.00", text).daten())
    v = vorschlag(client, FONDS)
    assert (v["art"], v["waehrung"]) == ("geldmarktfonds", "EUR")
    beantworte(client, neu(v))
    fonds = namens(client, FONDS)
    assert (fonds["art"], fonds["stand"]) == ("geldmarktfonds", "0.00")
    [k] = vorschau(client, beispiel().daten())["konten"]
    assert (k["weg"], k["konto_id"]) == ("vorschlag", fonds["id"])


@pytest.mark.parametrize("fonds_zuerst", [True, False])
@pytest.mark.parametrize("text", ["To Flexible Geldmarktfonds", "Nach EUR Geldmarktinvest"])
def test_vorhandener_fonds_steht_am_vorschlag(
    client: TestClient, text: str, fonds_zuerst: bool
) -> None:
    dateien = [beispiel().daten(), Auszugsbau(Giro="500.00").zeile("-50.00", text).daten()]
    for daten in dateien if fonds_zuerst else reversed(dateien):
        lies_ein(client, daten)
    fonds = namens(client, FONDS)["id"]
    [v] = uebersicht(client)["vorschlaege"]
    assert v["passende_konten"] == [fonds]
    beantworte(client, {"kennung": v["kennung"], "antwort": "konto", "konto_id": fonds})
    assert len(konten(client)) == 2


def test_zwei_fonds_derselben_waehrung_stehen_beide_da(client: TestClient) -> None:
    lies_ein(client, beispiel().daten())
    lies_ein(client, Fondsbau(isin=ANDERE_ISIN).kauf("5.00").daten())
    fonds = sorted(k["id"] for k in konten(client))
    giro = Auszugsbau(Giro="500.00").zeile("-50.00", "To Flexible Geldmarktfonds")
    [v] = vorschau(client, giro.daten())["gegenseiten"]
    assert sorted(v["passende_konten"]) == fonds


def test_umtausch_nennt_giro_und_fonds(client: TestClient) -> None:
    lies_ein(client, beispiel("USD").daten())
    fonds = namens(client, f"{FONDS} USD")["id"]
    lies_ein(client, Auszugsbau(Giro="500.00").zeile("-50.00", "Umgetauscht in USD").daten())
    [v] = uebersicht(client)["vorschlaege"]
    assert v["passende_konten"] == [fonds]
    beantworte(client, {"kennung": v["kennung"], "antwort": "konto", "konto_id": fonds})
    giro = namens(client, "Revolut Giro")["id"]
    [zeile] = umsaetze(client, konto_id=giro)["umsaetze"]
    assert (zeile["zuordnung"]["art"], zeile["zuordnung"]["gegenkonto_id"]) == (
        "umschichtung",
        fonds,
    )


def test_keine_einzelnen_paare(client: TestClient) -> None:
    """Auch gleich hohe Bewegungen am selben Tag verbindet das Programm nicht."""
    giro = Auszugsbau(Giro="500.00").zeile("-100.00", "To Flexible Geldmarktfonds")
    lies_ein(client, giro.daten())
    beantworte(client, neu(vorschlag(client, FONDS)))
    zeile = umsaetze(client)["umsaetze"][0]
    fonds = Fondsbau(tag=zeile["buchungstag"]).kauf("100.00")
    plan = vorschau(client, fonds.daten())
    assert (plan["umbuchungen"], plan["umtausche"], plan["gegenseiten"]) == (0, 0, [])
    lies_ein(client, fonds.daten())
    assert {u["zuordnung"]["art"] for u in umsaetze(client)["umsaetze"]} == {"umschichtung"}
    antwort = client.get(f"{K}/vorschlaege")
    assert antwort.status_code == 200, antwort.text
    assert antwort.json() == []


# --- Entwicklung und Umsatzliste ----------------------------------------------------------------


def entwicklung(client: TestClient, konto_id: str, zeitraum: str = "gesamt") -> Any:
    antwort = client.post(f"{K}/bankkonten/{konto_id}/entwicklung", json={"zeitraum": zeitraum})
    assert antwort.status_code == 200, antwort.text
    return antwort.json()


def test_entwicklung(client: TestClient) -> None:
    lies_ein(client, beispiel().daten())
    fonds = namens(client, FONDS)["id"]
    assert entwicklung(client, fonds) == {
        "von": "2025-03-03",
        "bis": heute().isoformat(),
        "waehrung": "EUR",
        "bestand": "0.00",
        "eingezahlt": "100.00",
        "ausgezahlt": "40.02",
        "zinsen": "0.0736",
        "gebuehren": "0.0036",
        "stand": "60.05",
        "wechselkurs": None,
        "kurs_fehlt_am": None,
    }
    dieses_jahr = entwicklung(client, fonds, "dieses_jahr")
    assert dieses_jahr["von"] == f"{heute().year}-01-01"
    assert (dieses_jahr["bestand"], dieses_jahr["eingezahlt"]) == ("60.05", "0.00")


def test_entwicklung_ohne_wechselkurs(client: TestClient) -> None:
    lies_ein(client, beispiel("USD").daten())
    e = entwicklung(client, namens(client, f"{FONDS} USD")["id"])
    assert (e["wechselkurs"], e["kurs_fehlt_am"]) == (None, "2025-03-03")


def test_entwicklung_mit_eigenem_kurs(client: TestClient) -> None:
    """Ohne Kurse der EZB zählt der eigene (Kap. 5.9): 60,05 zu 1,25 sind 48,04 €."""
    lies_ein(client, beispiel("USD").daten())
    for tag, kurs in (("2025-03-01", "1.00"), (heute().isoformat(), "1.25")):
        antwort = client.post(
            "/api/wechselkurse/eigene", json={"waehrung": "USD", "tag": tag, "kurs": kurs}
        )
        assert antwort.status_code < 300, antwort.text
    e = entwicklung(client, namens(client, f"{FONDS} USD")["id"])
    assert (e["wechselkurs"], e["kurs_fehlt_am"]) == ("-12.01", None)


def test_entwicklung_nur_beim_geldmarktfonds(client: TestClient) -> None:
    antwort = client.post(
        f"{K}/bankkonten/{neues_konto(client)}/entwicklung", json={"zeitraum": "gesamt"}
    )
    assert antwort.status_code == 409, antwort.text


def test_zinsen_eines_monats_sind_ein_eintrag(client: TestClient) -> None:
    bau = Fondsbau(tag="2025-03-30").kauf("100.00")
    for _ in range(4):
        bau.tag_spaeter().zins("0.0212")
    lies_ein(client, bau.verkauf("1.00").daten())
    liste = umsaetze(client)
    assert (liste["anzahl"], liste["eintraege"]) == (6, 4)
    [april] = liste["zinsmonate"]
    assert (april["betrag"], april["gebuehren"]) == ("0.06", "0.0036")
    tage = {u["id"]: u["buchungstag"] for u in liste["umsaetze"]}
    assert [tage[i] for i in april["umsatz_ids"]] == ["2025-04-03", "2025-04-02", "2025-04-01"]
    assert len(tage) == 6


def test_seiten_zerreissen_keinen_monat(client: TestClient) -> None:
    bau = Fondsbau(tag="2024-01-01")
    for _ in range(240):
        bau.kauf("5.00").zins("0.0212").tag_spaeter()
    lies_ein(client, bau.daten())
    seiten = [umsaetze(client, seite=n) for n in (1, 2, 3)]
    assert {s["eintraege"] for s in seiten} == {248}
    ids = [u["id"] for s in seiten for u in s["umsaetze"]]
    assert len(ids) == len(set(ids)) == 480
    assert sum(len(s["zinsmonate"]) for s in seiten) == 8
    for s in seiten:
        auf_der_seite = {u["id"] for u in s["umsaetze"]}
        assert all(auf_der_seite.issuperset(z["umsatz_ids"]) for z in s["zinsmonate"])


def test_keine_regelzahlung_aus_zinsen(client: TestClient) -> None:
    bau = Fondsbau(tag=(heute() - timedelta(days=200)).isoformat()).kauf("100.00")
    for _ in range(6):
        bau.tag_spaeter(30).zins("5.0012")
    lies_ein(client, bau.daten())
    antwort = client.get("/api/liquiditaet/posten/vorschlaege")
    assert antwort.status_code == 200, antwort.text
    assert "Zinsen" not in antwort.text


# --- Rechte und Logs ----------------------------------------------------------------------------


def test_zweite_person(umgebung: Umgebung) -> None:
    """Jede Person hat ihren eigenen Fonds, auch mit derselben ISIN."""
    client = umgebung.client
    zu_zweit(client, "haushalt_gemeinsam")
    lies_ein(client, geteilt(ausgezahlt=False).daten(slice(0, 4)))
    erikas = namens(client, FONDS)["id"]
    als(client, GAST)
    [k] = vorschau(client, geteilt(ausgezahlt=False).daten(slice(4, None)))["konten"]
    assert (k["wahl"], k["plan"]["neu"]) == ("neu", 1)
    antwort = client.post(
        f"{K}/auszuege/vorschau",
        json=anfrage(beispiel().daten(), {"nummer": 1, "wahl": "vorhanden", "konto_id": erikas}),
    )
    assert antwort.status_code in (403, 404)
    lies_ein(client, geteilt(ausgezahlt=False).daten(slice(4, None)))
    pfad = f"{K}/bankkonten/{erikas}/entwicklung"
    assert client.post(pfad, json={"zeitraum": "gesamt"}).status_code == 404
    als(client, ANMELDENAME)
    assert konto(client, erikas)["stand"] == "100.05"


def test_stimmt_und_hinweis_nur_fuer_die_eigene_person(umgebung: Umgebung) -> None:
    client = umgebung.client
    zu_zweit(client, "haushalt_gemeinsam")
    lies_ein(client, beispiel().daten(), stimmt("60.05"))
    als(client, GAST)
    giro = Auszugsbau(Giro="500.00").zeile("-50.00", "To Flexible Geldmarktfonds").daten()
    [v] = vorschau(client, giro)["gegenseiten"]
    assert v["passende_konten"] == []
    lies_ein(client, beispiel().daten())
    eigene = [k for k in konten(client) if k["name"] == FONDS and k["bekannter_stand"] is None]
    assert len(eigene) == 1
    [v] = vorschau(client, giro)["gegenseiten"]
    assert v["passende_konten"] == [eigene[0]["id"]]


def test_logs_ohne_inhalt(client: TestClient, caplog: pytest.LogCaptureFixture) -> None:
    with caplog.at_level(logging.DEBUG):
        lies_ein(client, beispiel().daten())
    assert ISIN not in caplog.text
    assert "60.05" not in caplog.text


def test_heutiger_stand_ist_der_letzte(client: TestClient) -> None:
    lies_ein(
        client, Fondsbau(tag=heute().isoformat()).am(f"{heute()} 00:00:00").kauf("7.00").daten()
    )
    assert bank(namens(client, FONDS)) == "7.00"
