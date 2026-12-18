# SPDX-License-Identifier: AGPL-3.0-or-later
"""Prüfung der Abschnitte vor dem ersten Schreiben (Kap. 8, E-63).

Unbekannte Felder, unbekannte Werte und Werte ohne Ziel lehnen das Paket mit einem Bericht ab;
dann wird nichts geschrieben. Beträge stehen als Text mit Punkt und höchstens zwei
Nachkommastellen, Zinssätze als Text in Prozent, Daten als ``JJJJ-MM-TT``. Ereignisse prüft das
Programm je Typ genau wie die Schnittstelle, mit denselben Modellen und Meldungen. Alle Werte
sind erfunden.
"""

from collections.abc import Callable
from typing import Any

import pytest
from sqlalchemy import Engine

from app.kern.dokumente import Ablage
from app.module.verbindlichkeiten.api import umwandlung
from app.module.verbindlichkeiten.api.schemas import EreignisEingabe
from app.module.verbindlichkeiten.domain import EingabeUngueltigError
from tests.kern.uebernahme.testmodul import Person, stand
from tests.module.uebernahme.pakete import beispiel_json, beispielpaket, lauf

Aenderung = Callable[[dict[str, Any]], None]


def akte(paket: dict[str, Any]) -> dict[str, Any]:
    return paket["akten"][0]


def setze(pfad: str, wert: object) -> Aenderung:
    """Wert an einer Stelle wie ``akten.0.zahlungen.0.betrag`` setzen."""

    def aendere(paket: dict[str, Any]) -> None:
        *weg, letzter = pfad.split(".")
        ziel: Any = paket
        for teil in weg:
            ziel = ziel[int(teil)] if teil.isdigit() else ziel[teil]
        ziel[int(letzter) if letzter.isdigit() else letzter] = wert

    return aendere


def haenge_an(pfad: str, wert: object) -> Aenderung:
    def aendere(paket: dict[str, Any]) -> None:
        ziel: Any = paket
        for teil in pfad.split("."):
            ziel = ziel[int(teil)] if teil.isdigit() else ziel[teil]
        ziel.append(wert)

    return aendere


FAELLE: dict[str, tuple[Aenderung, str, str]] = {
    "betrag mit drei Nachkommastellen": (
        setze("akten.0.zahlungen.0.betrag", "200.001"),
        "/akten/0/zahlungen/0/betrag",
        "Beträge stehen als Text mit Punkt",
    ),
    "betrag mit Komma": (
        setze("akten.0.zahlungen.0.betrag", "200,00"),
        "/akten/0/zahlungen/0/betrag",
        "Beträge stehen als Text mit Punkt",
    ),
    "betrag als Zahl": (
        setze("akten.0.zahlungen.0.betrag", 200.0),
        "/akten/0/zahlungen/0/betrag",
        "Beträge stehen als Text mit Punkt",
    ),
    "zinssatz als Zahl": (
        setze(
            "akten.0.bestandteile.0.zinsregeln.0", {"typ": "fest", "satz": 5, "ab": "2021-02-11"}
        ),
        "/akten/0/bestandteile/0/zinsregeln/0/satz",
        "Prozentwerte stehen als Text mit Punkt",
    ),
    "datum deutsch": (
        setze("akten.0.zahlungen.0.datum", "01.04.2022"),
        "/akten/0/zahlungen/0/datum",
        "",
    ),
    "datum mit Uhrzeit": (
        setze("akten.0.zahlungen.0.datum", "2022-04-01T00:00:00"),
        "/akten/0/zahlungen/0/datum",
        "",
    ),
    "unbekanntes Feld": (
        setze("akten.0.farbe", "blau"),
        "/akten/0/farbe",
        "Extra inputs are not permitted",
    ),
    "unbekannter Ereignistyp": (
        haenge_an("akten.0.ereignisse", {"typ": "mondfinsternis", "datum": "2022-01-01"}),
        "/akten/0/ereignisse/5/typ",
        "",
    ),
    "zahlung als Ereignis": (
        haenge_an("akten.0.ereignisse", {"typ": "zahlung", "datum": "2022-01-01"}),
        "/akten/0/ereignisse/5",
        "Zahlungen stehen unter zahlungen",
    ),
    "schriftverkehr als Ereignis": (
        haenge_an("akten.0.ereignisse", {"typ": "schriftverkehr", "datum": "2022-01-01"}),
        "/akten/0/ereignisse/5",
        "Schriftverkehr steht unter schriftverkehr",
    ),
    "irrtümliche Akte": (
        haenge_an("akten.0.ereignisse", {"typ": "akte_irrtuemlich", "datum": "2022-01-01"}),
        "/akten/0/ereignisse/5",
        "nicht übernommen",
    ),
    "titel ohne Ziel": (
        setze("akten.0.ereignisse.1.titel", "T9"),
        "/akten/0",
        "Ein Ereignis nennt keinen Titel dieser Akte.",
    ),
    "beleg ohne Ziel": (
        setze("akten.0.schriftverkehr.0.belege", ["D9"]),
        "/akten/0",
        "Ein Beleg nennt kein Dokument dieser Akte",
    ),
    "bestätigt ohne Begründung": (
        setze(
            "akten.0.vergleichswert",
            {"stichtag": "2022-07-31", "restschuld": "1.00", "abweichung_bestaetigt": True},
        ),
        "/akten/0/vergleichswert",
        "Eine bestätigte Abweichung braucht eine Begründung.",
    ),
    "begründung ohne Bestätigung": (
        setze(
            "akten.0.vergleichswert",
            {"stichtag": "2022-07-31", "restschuld": "1.00", "begruendung": "Erfunden."},
        ),
        "/akten/0/vergleichswert",
        "Eine Begründung gibt es nur zu einer bestätigten Abweichung.",
    ),
    "doppelte Kennung": (
        lambda p: akte(p)["bestandteile"].append(dict(akte(p)["bestandteile"][0])),
        "/akten/0",
        "Zwei Bestandteile der Akte haben dieselbe Kennung.",
    ),
    "ohne Bestandteil": (
        setze("akten.0.bestandteile", []),
        "/akten/0/bestandteile",
        "",
    ),
}


@pytest.mark.parametrize("name", list(FAELLE))
def test_paket_wird_abgelehnt(
    app: Engine, owner: Engine, person: Person, ablage: Ablage, name: str
) -> None:
    aendere, stelle, text = FAELLE[name]
    paket = beispiel_json()
    aendere(paket)
    vorher = stand(owner)
    bericht = lauf(app, person, ablage, beispielpaket(paket))
    assert bericht.abgelehnt, bericht.zeilen()
    assert stand(owner) == vorher
    treffer = [b for b in bericht.abgelehnt if b.stelle == stelle and text in b.grund]
    assert treffer, [str(b) for b in bericht.abgelehnt]


EREIGNISSE: list[dict[str, object]] = [
    {"typ": "vergleich_vereinbart", "datum": "2022-05-20"},
    {"typ": "vergleich_angeboten", "datum": "2022-05-02", "betrag": "300.00"},
    {"typ": "forderung_bestritten", "datum": "2022-05-02"},
    {"typ": "erlass", "datum": "2022-07-01"},
]


@pytest.mark.parametrize("ereignis", EREIGNISSE, ids=lambda e: str(e["typ"]))
def test_ereignis_wird_geprueft_wie_in_der_schnittstelle(
    app: Engine, person: Person, ablage: Ablage, ereignis: dict[str, object]
) -> None:
    with pytest.raises(EingabeUngueltigError) as api:
        umwandlung.ereignis(
            EreignisEingabe.model_validate(ereignis), vertreter_id=None, titel_id=None
        )
    paket = beispiel_json()
    akte(paket)["ereignisse"] = [ereignis]
    bericht = lauf(app, person, ablage, beispielpaket(paket), echt=False)
    assert [str(b) for b in bericht.abgelehnt] == [
        f"/akten/0/ereignisse/0: Value error, {api.value}"
    ]
