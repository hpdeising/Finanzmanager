# SPDX-License-Identifier: AGPL-3.0-or-later
"""Routen für den eigenen Zugang: Passwort ändern, Wiederherstellungsschlüssel (E-42, E-44),
Zugang eines Sprachmodells (M9c, E-64).

Alle Routen brauchen eine Sitzung (die Anwendung bindet den Router mit der Anmeldung ein).
Änderungen verlangen das Passwort erneut; Fehlversuche zählen wie bei der Anmeldung. Den Zugang
eines Sprachmodells schaltet jede Person nur für sich frei; einen Weg für andere gibt es nicht.
"""

import uuid
from datetime import datetime
from typing import Final

from fastapi import APIRouter, HTTPException, Response, status
from pydantic import BaseModel, ConfigDict

from app.kern.sicherheit import (
    PasswortUngueltigError,
    Zugang,
    aendere_passwort,
    bestaetige_wiederherstellung,
    erneuere_wiederherstellungsschluessel,
    jetzt,
    pruefe_passwort,
    wiederherstellung_bestaetigt,
)
from app.kern.sicherheit.sprachmodell import freigeschaltet_seit, schalte_frei, widerrufe
from app.kern.sicherung import lege_auftrag_an
from app.kern.web.abhaengigkeiten import AngemeldetAbh, GeraetAbh, PasswortHasherAbh, Sitzung
from app.kern.web.anmeldung import SitzungAusgabe, melde_an_mit_zugang

FALSCHES_PASSWORT: Final = (
    "Das Passwort stimmt nicht, oder die Anmeldung ist nach zu vielen Fehlversuchen gesperrt."
)
FALSCHER_SCHLUESSEL: Final = "Der eingegebene Wiederherstellungsschlüssel stimmt nicht."

router = APIRouter(prefix="/api/zugang", tags=["zugang"])


class PasswortAenderungEingabe(BaseModel):
    model_config = ConfigDict(extra="forbid")

    passwort: str
    neues_passwort: str


class PasswortEingabe(BaseModel):
    model_config = ConfigDict(extra="forbid")

    passwort: str


class WiederherstellungsschluesselEingabe(BaseModel):
    model_config = ConfigDict(extra="forbid")

    wiederherstellungsschluessel: str


class WiederherstellungsschluesselAusgabe(BaseModel):
    """Der neue Schlüssel; der Server gibt ihn nur dieses eine Mal heraus."""

    wiederherstellungsschluessel: str


class BestaetigungAusgabe(BaseModel):
    """Auftrag an den Sicherungsdienst, falls die Bestätigung einen ausgelöst hat (E-44)."""

    sicherungsauftrag: uuid.UUID | None = None


class SprachmodellAusgabe(BaseModel):
    """Stand des Zugangs eines Sprachmodells; ``seit`` leer, wenn er aus ist."""

    freigeschaltet: bool
    seit: datetime | None = None


class ZugangstokenAusgabe(BaseModel):
    """Das neue Zugangstoken; der Server gibt es nur dieses eine Mal heraus."""

    zugangstoken: str
    seit: datetime


def _falsches_passwort(session: Sitzung) -> HTTPException:
    session.commit()  # Fehlversuche und Sperre bleiben erhalten
    return HTTPException(status.HTTP_403_FORBIDDEN, FALSCHES_PASSWORT)


@router.post("/passwort")
def aendere_eigenes_passwort(
    eingabe: PasswortAenderungEingabe,
    anmeldung: AngemeldetAbh,
    antwort: Response,
    session: Sitzung,
    hasher: PasswortHasherAbh,
    geraet: GeraetAbh,
) -> SitzungAusgabe:
    """Neues Passwort; der Schlüssel wird nur neu umschlossen. Alle Sitzungen enden, diese Anfrage
    bekommt eine neue (Fachkonzept 11.1). Ältere Sicherungen öffnet nur das alte Passwort;
    deshalb entsteht in derselben Transaktion ein Auftrag für eine neue Sicherung (E-44)."""
    zeitpunkt = jetzt()
    benutzer = pruefe_passwort(
        session,
        benutzer_id=anmeldung.benutzer_id,
        passwort=eingabe.passwort,
        hasher=hasher,
        zeitpunkt=zeitpunkt,
        geraet=geraet,
    )
    if benutzer is None:
        raise _falsches_passwort(session)
    try:
        aendere_passwort(
            session,
            benutzer=benutzer,
            passwort=eingabe.passwort,
            neues_passwort=eingabe.neues_passwort,
            hasher=hasher,
            zeitpunkt=zeitpunkt,
        )
    except PasswortUngueltigError as fehler:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, str(fehler)) from fehler
    auftrag = lege_auftrag_an(
        session, haushalt_id=anmeldung.haushalt_id, anlass="passwort_geaendert"
    )
    return melde_an_mit_zugang(
        session,
        antwort,
        benutzer,
        Zugang(dek=anmeldung.dek, schluesselversion=anmeldung.schluesselversion),
        sicherungsauftrag=auftrag,
    )


@router.post("/wiederherstellungsschluessel", status_code=status.HTTP_201_CREATED)
def erzeuge_wiederherstellungsschluessel(
    eingabe: PasswortEingabe,
    anmeldung: AngemeldetAbh,
    session: Sitzung,
    hasher: PasswortHasherAbh,
    geraet: GeraetAbh,
) -> WiederherstellungsschluesselAusgabe:
    """Neuer Wiederherstellungsschlüssel; der alte gilt sofort nicht mehr (E-42)."""
    zeitpunkt = jetzt()
    benutzer = pruefe_passwort(
        session,
        benutzer_id=anmeldung.benutzer_id,
        passwort=eingabe.passwort,
        hasher=hasher,
        zeitpunkt=zeitpunkt,
        geraet=geraet,
    )
    if benutzer is None:
        raise _falsches_passwort(session)
    schluessel = erneuere_wiederherstellungsschluessel(
        session,
        benutzer_id=benutzer.id,
        passwort=eingabe.passwort,
        hasher=hasher,
        zeitpunkt=zeitpunkt,
    )
    return WiederherstellungsschluesselAusgabe(wiederherstellungsschluessel=schluessel)


@router.post("/wiederherstellungsschluessel/bestaetigung")
def bestaetige_sicherung(
    eingabe: WiederherstellungsschluesselEingabe, anmeldung: AngemeldetAbh, session: Sitzung
) -> BestaetigungAusgabe:
    """Der Benutzer bestätigt die Sicherung, indem er den Schlüssel erneut eingibt.

    Ist der Schlüssel neu bestätigt, entsteht in derselben Transaktion ein Auftrag für eine
    neue Sicherung (E-44); auch beim ersten Schlüssel nach der Einrichtung. Wer einen schon
    bestätigten Schlüssel noch einmal eingibt, löst nichts aus.
    """
    schon_bestaetigt = wiederherstellung_bestaetigt(session, anmeldung.benutzer_id)
    if not bestaetige_wiederherstellung(
        session,
        benutzer_id=anmeldung.benutzer_id,
        eingabe=eingabe.wiederherstellungsschluessel,
        zeitpunkt=jetzt(),
    ):
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, FALSCHER_SCHLUESSEL)
    if schon_bestaetigt:
        return BestaetigungAusgabe()
    auftrag = lege_auftrag_an(
        session,
        haushalt_id=anmeldung.haushalt_id,
        anlass="wiederherstellungsschluessel_bestaetigt",
    )
    return BestaetigungAusgabe(sicherungsauftrag=auftrag)


@router.get("/sprachmodell")
def stand_sprachmodell(anmeldung: AngemeldetAbh, session: Sitzung) -> SprachmodellAusgabe:
    """Ob der eigene Zugang eines Sprachmodells besteht und seit wann (Fachkonzept 11.1)."""
    seit = freigeschaltet_seit(session, anmeldung.benutzer_id)
    return SprachmodellAusgabe(freigeschaltet=seit is not None, seit=seit)


@router.post("/sprachmodell", status_code=status.HTTP_201_CREATED)
def schalte_sprachmodell_frei(
    eingabe: PasswortEingabe,
    anmeldung: AngemeldetAbh,
    session: Sitzung,
    hasher: PasswortHasherAbh,
    geraet: GeraetAbh,
) -> ZugangstokenAusgabe:
    """Eigenen Zugang eines Sprachmodells freischalten; ein bestehender wird ersetzt, sein Token
    gilt sofort nicht mehr (Fachkonzept 11.1, technische Festlegungen im Rahmen von E-64).

    Das Passwort öffnet den privaten Schlüssel, den das neue Token zusätzlich umschließt.
    """
    zeitpunkt = jetzt()
    benutzer = pruefe_passwort(
        session,
        benutzer_id=anmeldung.benutzer_id,
        passwort=eingabe.passwort,
        hasher=hasher,
        zeitpunkt=zeitpunkt,
        geraet=geraet,
    )
    if benutzer is None:
        raise _falsches_passwort(session)
    freigeschaltet = schalte_frei(
        session, benutzer=benutzer, passwort=eingabe.passwort, zeitpunkt=zeitpunkt
    )
    return ZugangstokenAusgabe(zugangstoken=freigeschaltet.zugangstoken, seit=freigeschaltet.seit)


@router.delete("/sprachmodell", status_code=status.HTTP_204_NO_CONTENT)
def widerrufe_sprachmodell(anmeldung: AngemeldetAbh, session: Sitzung) -> None:
    """Eigenen Zugang eines Sprachmodells widerrufen: Umschlag und Hash des Tokens werden
    gelöscht. Ohne Zugang ändert sich nichts; die Antwort ist dieselbe."""
    widerrufe(session, anmeldung.benutzer_id)
