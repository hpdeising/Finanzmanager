# SPDX-License-Identifier: AGPL-3.0-or-later
"""Routen des Kerns: Angaben zur laufenden Version und Einrichtung des Haushalts.

Die Angaben zur Version enthalten den Link auf den Quellcode der laufenden Version
(AGPL-3.0 § 13). Die Oberfläche zeigt ihn an; er wird nicht entfernt (CLAUDE.md, Lizenzen).

``router`` ist ohne Anmeldung erreichbar (Version, Lizenzen, Einrichtung); ``geschuetzt``
bindet die Anwendung mit der Anmeldung ein (Fachkonzept 11.1).
"""

import os
from importlib.metadata import PackageNotFoundError, version
from typing import Annotated, Final, Literal

from fastapi import APIRouter, Depends, HTTPException, Response, status
from pydantic import BaseModel, ConfigDict

from app.kern.dashboard import REGISTER
from app.kern.haushalt import Betriebsart, Haushalt, lege_haushalt_an
from app.kern.sicherheit import (
    BenutzerUngueltigError,
    PasswortUngueltigError,
    jetzt,
    lege_benutzer_an,
    starte_sitzung,
)
from app.kern.stammdaten import LAENDER
from app.kern.web.abhaengigkeiten import (
    PasswortHasherAbh,
    Sitzung,
    haushalt,
    installierter_haushalt,
    setze_sitzungscookie,
)
from app.kern.web.anmeldung import SitzungAusgabe
from app.kern.web.lizenzen import lizenzhinweise

QUELLCODE_VARIABLE: Final = "FINANZMANAGER_QUELLCODE_URL"
QUELLCODE_STANDARD: Final = "https://github.com/hpdeising/Finanzmanager"
LIZENZ: Final = "AGPL-3.0-or-later"

router = APIRouter(prefix="/api", tags=["kern"])
geschuetzt = APIRouter(prefix="/api", tags=["kern"])


class Info(BaseModel):
    version: str
    lizenz: Literal["AGPL-3.0-or-later"]
    quellcode: str


class Lizenz(BaseModel):
    name: str
    version: str
    lizenz: str
    text: str


class WidgetAusgabe(BaseModel):
    kennung: str
    titel: str
    pfad: str


class HaushaltEingabe(BaseModel):
    """Einrichtung: Bundesland und erster Benutzer (Fachkonzept 11.2, Schritt 5).

    In M8 gibt es einen Benutzer je Haushalt; die Betriebsart ist fest ``einzel``
    (Entscheidung vom 08.12.2026).
    """

    model_config = ConfigDict(extra="forbid")

    bundesland: str
    anmeldename: str
    passwort: str


class HaushaltAusgabe(BaseModel):
    betriebsart: Betriebsart
    bundesland: str | None


def laufende_version() -> str:
    try:
        return version("finanzmanager")
    except PackageNotFoundError:
        return "unbekannt"


@router.get("/info")
def info() -> Info:
    """Version, Lizenz und Link auf den Quellcode der laufenden Version (AGPL-3.0 § 13)."""
    return Info(
        version=laufende_version(),
        lizenz=LIZENZ,
        quellcode=os.environ.get(QUELLCODE_VARIABLE) or QUELLCODE_STANDARD,
    )


@router.get("/lizenzen")
def lizenzen() -> list[Lizenz]:
    """Python-Pakete des Servers mit Lizenz und Lizenztext (Fachkonzept 11.3)."""
    return [
        Lizenz(name=h.name, version=h.version, lizenz=h.lizenz, text=h.text)
        for h in lizenzhinweise()
    ]


@geschuetzt.get("/dashboard")
def dashboard() -> list[WidgetAusgabe]:
    """Angemeldete Widgets in ihrer Reihenfolge (Fachkonzept Kap. 10)."""
    return [
        WidgetAusgabe(kennung=w.kennung, titel=w.titel, pfad=w.pfad) for w in REGISTER.widgets()
    ]


@geschuetzt.get("/haushalt")
def lies_haushalt(eingerichtet: Annotated[Haushalt, Depends(haushalt)]) -> HaushaltAusgabe:
    return HaushaltAusgabe(betriebsart=eingerichtet.betriebsart, bundesland=eingerichtet.bundesland)


@router.post("/haushalt", status_code=status.HTTP_201_CREATED)
def richte_haushalt_ein(
    eingabe: HaushaltEingabe, antwort: Response, session: Sitzung, hasher: PasswortHasherAbh
) -> SitzungAusgabe:
    """Haushalt mit erstem Benutzer einrichten und diesen anmelden; es gibt genau einen
    Haushalt je Installation (Fachkonzept 3, 11.2)."""
    if installierter_haushalt(session) is not None:
        raise HTTPException(status.HTTP_409_CONFLICT, "Der Haushalt ist schon eingerichtet.")
    if eingabe.bundesland not in LAENDER:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, "Unbekanntes Bundesland.")
    haushalt = lege_haushalt_an(session, betriebsart="einzel", bundesland=eingabe.bundesland)
    try:
        benutzer = lege_benutzer_an(
            session,
            haushalt_id=haushalt.id,
            anmeldename=eingabe.anmeldename,
            passwort=eingabe.passwort,
            hasher=hasher,
        )
    except (BenutzerUngueltigError, PasswortUngueltigError) as fehler:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, str(fehler)) from fehler
    neu = starte_sitzung(session, benutzer_id=benutzer.id, zeitpunkt=jetzt())
    setze_sitzungscookie(antwort, neu)
    return SitzungAusgabe(
        eingerichtet=True,
        angemeldet=True,
        anmeldename=benutzer.anmeldename,
        csrf_token=neu.csrf_token,
    )
