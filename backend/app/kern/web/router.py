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
from pydantic import BaseModel, ConfigDict, Field

from app.kern.dashboard import REGISTER, Bereich
from app.kern.haushalt import Betriebsart, Haushalt, lege_haushalt_an
from app.kern.sicherheit import (
    EINMALCODE_VARIABLE,
    Benutzer,
    BenutzerUngueltigError,
    BetriebsartWechselNichtErlaubtError,
    BetriebsartWechselUnzulaessigError,
    EinmalcodeFehltError,
    GewaehlteBetriebsart,
    PasswortUngueltigError,
    einmalcode_stimmt,
    jetzt,
    lege_benutzer_an,
    lege_schluessel_an,
    wechsle_betriebsart,
)
from app.kern.stammdaten import LAENDER
from app.kern.web.abhaengigkeiten import (
    AngemeldetAbh,
    BlickAbh,
    PasswortHasherAbh,
    Sitzung,
    haushalt,
    installierter_haushalt,
)
from app.kern.web.anmeldung import SitzungAusgabe, melde_an_mit_zugang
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
    bereich: Bereich = Field(description="Platz in der Übersicht (Fachkonzept Kap. 10).")
    modulname: str | None = Field(
        description="Überschrift der Gruppe des Moduls; nur im Bereich modul."
    )


class HaushaltEingabe(BaseModel):
    """Einrichtung: Bundesland und erster Benutzer (Fachkonzept 11.2, Schritt 7), dazu der
    Einmalcode, den das Skript der Installation im Terminal anzeigt (Kap. 11.1).

    Eine Betriebsart nimmt die Einrichtung nicht an: Der Haushalt beginnt mit ``einzel``, und
    die Betriebsart wählt der Verwalter erst beim Einladen der zweiten Person (E-53).
    """

    model_config = ConfigDict(extra="forbid")

    bundesland: str
    anmeldename: str
    passwort: str
    einmalcode: str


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
def dashboard(blick: BlickAbh) -> list[WidgetAusgabe]:
    """Widgets, die für die Person erscheinen, nach Bereich und Reihenfolge (Kap. 10)."""
    return [
        WidgetAusgabe(
            kennung=w.kennung,
            titel=w.titel,
            pfad=w.pfad,
            bereich=w.bereich,
            modulname=w.modulname,
        )
        for w in REGISTER.widgets()
        if w.erscheint is None or w.erscheint(blick)
    ]


@geschuetzt.get("/haushalt")
def lies_haushalt(eingerichtet: Annotated[Haushalt, Depends(haushalt)]) -> HaushaltAusgabe:
    return HaushaltAusgabe(betriebsart=eingerichtet.betriebsart, bundesland=eingerichtet.bundesland)


class BetriebsartEingabe(BaseModel):
    model_config = ConfigDict(extra="forbid")

    betriebsart: GewaehlteBetriebsart


@geschuetzt.put("/haushalt/betriebsart")
def wechsle_betriebsart_des_haushalts(
    eingabe: BetriebsartEingabe, anmeldung: AngemeldetAbh, session: Sitzung
) -> HaushaltAusgabe:
    """Betriebsart wechseln; nur ein Verwalter und nur von ``haushalt_gemeinsam`` nach
    ``haushalt_getrennt`` (Kap. 11.1, E-53, P-22). Ist sie schon gesetzt, ändert sich nichts."""
    try:
        geaendert = wechsle_betriebsart(
            session,
            handelnder=session.get_one(Benutzer, anmeldung.benutzer_id),
            ziel=eingabe.betriebsart,
        )
    except BetriebsartWechselNichtErlaubtError as fehler:
        raise HTTPException(status.HTTP_403_FORBIDDEN, str(fehler)) from None
    except BetriebsartWechselUnzulaessigError as fehler:
        raise HTTPException(status.HTTP_409_CONFLICT, str(fehler)) from None
    return HaushaltAusgabe(betriebsart=geaendert.betriebsart, bundesland=geaendert.bundesland)


@router.post("/haushalt", status_code=status.HTTP_201_CREATED)
def richte_haushalt_ein(
    eingabe: HaushaltEingabe, antwort: Response, session: Sitzung, hasher: PasswortHasherAbh
) -> SitzungAusgabe:
    """Haushalt mit erstem Benutzer einrichten und diesen anmelden; es gibt genau einen
    Haushalt je Installation (Fachkonzept 3, 11.2). Dabei entstehen der DEK und der
    Wiederherstellungsschlüssel, den die Antwort genau einmal enthält (Kap. 11.2, Schritt 6).

    Die Einrichtung verlangt den Einmalcode aus ``FINANZMANAGER_EINMALCODE`` (Kap. 11.1). Er
    verfällt mit ihr: Danach antwortet die Route immer mit 409, auch mit dem richtigen Code."""
    if installierter_haushalt(session) is not None:
        raise HTTPException(status.HTTP_409_CONFLICT, "Der Haushalt ist schon eingerichtet.")
    try:
        stimmt = einmalcode_stimmt(eingabe.einmalcode, os.environ.get(EINMALCODE_VARIABLE))
    except EinmalcodeFehltError:
        raise HTTPException(
            status.HTTP_503_SERVICE_UNAVAILABLE,
            "Die Einrichtung ist gesperrt: Für diese Installation ist kein Einmalcode "
            "festgelegt. Bitte install.sh (im Testbetrieb ausprobieren.sh) erneut starten; "
            "es legt den Code an und zeigt ihn an.",
        ) from None
    if not stimmt:
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Der Einmalcode stimmt nicht.")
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
    zugang = lege_schluessel_an(
        session, benutzer=benutzer, passwort=eingabe.passwort, hasher=hasher, zeitpunkt=jetzt()
    )
    return melde_an_mit_zugang(session, antwort, benutzer, zugang)
