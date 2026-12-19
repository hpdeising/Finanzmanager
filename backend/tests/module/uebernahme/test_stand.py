# SPDX-License-Identifier: AGPL-3.0-or-later
"""Akte mit Stand im Übernahmepaket (Fachkonzept Kap. 8, E-65).

Alle Daten werden 1:1 übernommen; fehlende Angaben sind keine Bedingung. Die Akte trägt das
Zeichen „Stand übernommen“, eine erledigte Forderung kommt geschlossen mit ihrem Stand. Alle
Namen und Beträge sind erfunden.
"""

import json
from decimal import Decimal
from typing import Any

import pytest
from pydantic import ValidationError
from sqlalchemy import Engine, select
from sqlalchemy.orm import Session

from app.kern.dokumente import Ablage
from app.kern.stammdaten import lade_basiszinsreihe
from app.kern.zeit import heute
from app.module.verbindlichkeiten.akten import lade_akte
from app.module.verbindlichkeiten.berechnung import berechne
from app.module.verbindlichkeiten.db import Herkunft
from app.module.verbindlichkeiten.domain import Ereignistyp
from app.module.verbindlichkeiten.status import Merkmal, Status, status_berechnen
from app.module.verbindlichkeiten.uebernahme.modelle import AktePaket, EreignisPaket
from tests.kern.uebernahme.testmodul import Person, archiv, paket_json
from tests.module.uebernahme.pakete import GLAEUBIGER, lauf, zahlen

E = Ereignistyp


def akte_mit_stand(herkunft: str = "forderung_1", **weiteres: object) -> dict[str, Any]:
    """Hauptforderung mit dem Stand, Nebenforderung als Summe, Titel ohne Stelle; keine Daten,
    keine Zinsregel."""
    return {
        "herkunft": herkunft,
        "glaeubiger": GLAEUBIGER["herkunft"],
        "mit_stand": True,
        "parameter": {},
        "bestandteile": [
            {"kennung": "hauptforderung", "art": "hauptforderung", "betrag": "812.40"},
            {
                "kennung": "nebenforderung",
                "art": "nebenforderung_unaufgeteilt",
                "betrag": "137.60",
            },
        ],
        "titel": [{"schluessel": "T1", "art": "vollstreckungsbescheid", "nachweis": "liegt_vor"}],
        "vergleichswert": {"stichtag": "2026-11-30", "restschuld": "950.00"},
        **weiteres,
    }


def paket(*akten: dict[str, Any]) -> bytes:
    return archiv(paket_json(glaeubiger=[GLAEUBIGER], akten=list(akten)))


def akte_id(app: Engine, person: Person, herkunft: str) -> Any:
    with Session(app) as session:
        return session.scalars(
            select(Herkunft.ziel).where(
                Herkunft.haushalt_id == person.haushalt_id,
                Herkunft.art == "akte",
                Herkunft.schluessel == herkunft,
            )
        ).one()


def test_akte_mit_stand_wird_uebernommen(app: Engine, person: Person, ablage: Ablage) -> None:
    bericht = lauf(app, person, ablage, paket(akte_mit_stand()))
    assert zahlen(bericht)["akten"] == (1, 1, 0, 0), bericht.zeilen()
    with Session(app) as session:
        inhalt = lade_akte(
            session,
            haushalt_id=person.haushalt_id,
            akte_id=akte_id(app, person, "forderung_1"),
        )
    stand = [e for e in inhalt.ereignisse if e.typ is E.STAND_UEBERNOMMEN]
    assert [e.datum for e in stand] == [heute()]
    (titel,) = inhalt.titel
    assert (titel.stelle, titel.aktenzeichen) == (None, None)
    assert {b.entstanden_am for b in inhalt.bestandteile} == {None}
    # Ohne Zinsregel bleibt die Restschuld an jedem späteren Stichtag der Stand.
    stichtag = heute().replace(year=heute().year + 3)
    ergebnis = berechne(
        inhalt.parameter, inhalt.bestandteile, inhalt.zahlungen, stichtag, lade_basiszinsreihe()
    )
    assert ergebnis.gesamt == Decimal("950.00")
    s = status_berechnen(inhalt.ereignisse, stichtag, ergebnis)
    assert (s.status, Merkmal.STAND_UEBERNOMMEN in s.merkmale) == (Status.OFFEN, True)


def test_erledigte_forderung_kommt_geschlossen(app: Engine, person: Person, ablage: Ablage) -> None:
    roh = paket(akte_mit_stand("forderung_2", erledigt_am="2026-10-01"))
    bericht = lauf(app, person, ablage, roh)
    assert zahlen(bericht)["akten"] == (1, 1, 0, 0), bericht.zeilen()
    with Session(app) as session:
        inhalt = lade_akte(
            session,
            haushalt_id=person.haushalt_id,
            akte_id=akte_id(app, person, "forderung_2"),
        )
    stichtag = heute()
    ergebnis = berechne(
        inhalt.parameter, inhalt.bestandteile, inhalt.zahlungen, stichtag, lade_basiszinsreihe()
    )
    s = status_berechnen(inhalt.ereignisse, stichtag, ergebnis)
    assert s.status is Status.GESCHLOSSEN
    assert s.aufgaben == ()


def test_erledigt_am_nur_mit_stand() -> None:
    daten = akte_mit_stand(erledigt_am="2026-10-01")
    daten["mit_stand"] = False
    with pytest.raises(ValidationError, match="mit_stand"):
        AktePaket.model_validate_json(json.dumps(daten))


@pytest.mark.parametrize(
    "typ",
    [
        "stand_uebernommen",
        "als_vollstaendig_markiert",
        "erledigt_uebernommen",
        "nebenforderung_aufgeteilt",
    ],
)
def test_ereignisse_der_uebernahme_nicht_unter_ereignisse(typ: str) -> None:
    with pytest.raises(ValidationError):
        EreignisPaket.model_validate_json(json.dumps({"typ": typ, "datum": "2026-10-01"}))
