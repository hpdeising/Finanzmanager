# SPDX-License-Identifier: AGPL-3.0-or-later
"""Werkzeug ``haushalt`` des Kerns (Fachkonzept 11.1, E-64; M9c).

Betriebsart und Bundesland des Haushalts, dazu die eigene Person. Wie ``GET /api/haushalt``
und der Anmeldename aus ``GET /api/sitzung``; keine Daten der Benutzerverwaltung, keine
anderen Personen, keine Rolle Verwalter: Der Zugang hat keine Rechte eines Verwalters.
"""

from collections.abc import Mapping, Sequence
from typing import Any

from pydantic import BaseModel, ConfigDict
from sqlalchemy.orm import Session

from app.kern.haushalt import Haushalt
from app.kern.mcp.register import REGISTER, Aufruf, Ergebnis, Gelesen, Werkzeug
from app.kern.sicherheit.modelle import Benutzer
from app.kern.sicherheit.person import Person

STUFE: str = "lesen"
"""Stufe des Zugangs eines Sprachmodells, auch wo die Person bearbeiten darf (E-54)."""


class KeineEingabe(BaseModel):
    model_config = ConfigDict(extra="forbid")


def lies_haushalt(session: Session, aufruf: Aufruf, _eingabe: KeineEingabe) -> Ergebnis:
    haushalt = session.get_one(Haushalt, aufruf.person.haushalt_id)
    benutzer = session.get_one(Benutzer, aufruf.person.benutzer_id)
    return Ergebnis(
        daten={
            "betriebsart": haushalt.betriebsart,
            "bundesland": haushalt.bundesland,
            "person": {"anmeldename": benutzer.anmeldename},
            "zugang": {"stufe": STUFE},
        },
        gelesen=(Gelesen("haushalt", haushalt.id), Gelesen("benutzer", benutzer.id)),
    )


def _beispiele(_session: Session, _person: Person) -> Sequence[Mapping[str, Any]]:
    return ({},)


HAUSHALT = Werkzeug(
    name="haushalt",
    beschreibung=(
        "Betriebsart und Bundesland des Haushalts, der eigene Anmeldename und die Stufe dieses"
        " Zugangs (nur lesen)."
    ),
    eingabe=KeineEingabe,
    ausfuehren=lies_haushalt,
    beispiele=_beispiele,
)

REGISTER.melde_an(HAUSHALT)
