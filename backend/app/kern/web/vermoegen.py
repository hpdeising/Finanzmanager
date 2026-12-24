# SPDX-License-Identifier: AGPL-3.0-or-later
"""Widget „Vermögen und Schulden“ (Fachkonzept Kap. 10, E-72).

Eine Zeile je Modul, das sich bei der Vermögenslage angemeldet hat und für die Person etwas
meldet. Eine Summe gibt es nicht: Sie sähe vollständig aus, auch wenn etwas fehlt. Die Anwendung
bindet den Router mit der Anmeldung ein.
"""

from datetime import date
from typing import Final

from fastapi import APIRouter, Response
from pydantic import BaseModel, Field

from app.kern.austausch import vermoegenslage
from app.kern.dashboard import REGISTER, Bereich, Widget
from app.kern.web.abhaengigkeiten import BlickAbh
from app.kern.web.typen import Betragstext
from app.kern.zeit import heute

PFAD: Final = "/api/vermoegen"

router = APIRouter(prefix="/api", tags=["dashboard"])

REGISTER.melde_an(
    Widget("kern.vermoegen", "Vermögen und Schulden", PFAD, reihenfolge=0, bereich=Bereich.LAGE)
)


class LagezeileAusgabe(BaseModel):
    kennung: str
    name: str
    betrag: Betragstext = Field(description="Wert zum Stichtag; Schulden sind negativ.")
    hinweis: str | None = Field(description="Was im Betrag fehlt, etwa Wertpapiere ohne Kurs.")


class VermoegenAusgabe(BaseModel):
    stichtag: date
    zeilen: list[LagezeileAusgabe]


@router.get("/vermoegen")
def lies_vermoegen(blick: BlickAbh, antwort: Response) -> VermoegenAusgabe:
    """Werte aller Module zum heutigen Tag, soweit die Person sie sehen darf (Kap. 11.1)."""
    antwort.headers["Cache-Control"] = "no-store"
    tag = heute()
    return VermoegenAusgabe(
        stichtag=tag,
        zeilen=[
            LagezeileAusgabe(
                kennung=z.kennung, name=z.name, betrag=z.lage.betrag, hinweis=z.lage.hinweis
            )
            for z in vermoegenslage(blick, tag)
        ],
    )
