# SPDX-License-Identifier: AGPL-3.0-or-later
"""Routen für den eigenen Zugang: Passwort ändern, Wiederherstellungsschlüssel (E-42).

Alle Routen brauchen eine Sitzung (die Anwendung bindet den Router mit der Anmeldung ein).
Änderungen verlangen das Passwort erneut; Fehlversuche zählen wie bei der Anmeldung.
"""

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
)
from app.kern.web.abhaengigkeiten import AngemeldetAbh, PasswortHasherAbh, Sitzung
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
) -> SitzungAusgabe:
    """Neues Passwort; der DEK wird nur neu umschlossen. Alle Sitzungen enden, diese Anfrage
    bekommt eine neue (Fachkonzept 11.1)."""
    zeitpunkt = jetzt()
    benutzer = pruefe_passwort(
        session,
        benutzer_id=anmeldung.benutzer_id,
        passwort=eingabe.passwort,
        hasher=hasher,
        zeitpunkt=zeitpunkt,
    )
    if benutzer is None:
        raise _falsches_passwort(session)
    try:
        aendere_passwort(
            session,
            benutzer=benutzer,
            neues_passwort=eingabe.neues_passwort,
            dek=anmeldung.dek,
            hasher=hasher,
            zeitpunkt=zeitpunkt,
        )
    except PasswortUngueltigError as fehler:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, str(fehler)) from fehler
    return melde_an_mit_zugang(session, antwort, benutzer, Zugang(dek=anmeldung.dek))


@router.post("/wiederherstellungsschluessel", status_code=status.HTTP_201_CREATED)
def erzeuge_wiederherstellungsschluessel(
    eingabe: PasswortEingabe,
    anmeldung: AngemeldetAbh,
    session: Sitzung,
    hasher: PasswortHasherAbh,
) -> WiederherstellungsschluesselAusgabe:
    """Neuer Wiederherstellungsschlüssel; der alte gilt sofort nicht mehr (E-42)."""
    zeitpunkt = jetzt()
    benutzer = pruefe_passwort(
        session,
        benutzer_id=anmeldung.benutzer_id,
        passwort=eingabe.passwort,
        hasher=hasher,
        zeitpunkt=zeitpunkt,
    )
    if benutzer is None:
        raise _falsches_passwort(session)
    schluessel = erneuere_wiederherstellungsschluessel(
        session, benutzer_id=benutzer.id, dek=anmeldung.dek, hasher=hasher, zeitpunkt=zeitpunkt
    )
    return WiederherstellungsschluesselAusgabe(wiederherstellungsschluessel=schluessel)


@router.post("/wiederherstellungsschluessel/bestaetigung", status_code=status.HTTP_204_NO_CONTENT)
def bestaetige_sicherung(
    eingabe: WiederherstellungsschluesselEingabe, anmeldung: AngemeldetAbh, session: Sitzung
) -> None:
    """Der Benutzer bestätigt die Sicherung, indem er den Schlüssel erneut eingibt."""
    if not bestaetige_wiederherstellung(
        session,
        benutzer_id=anmeldung.benutzer_id,
        eingabe=eingabe.wiederherstellungsschluessel,
        zeitpunkt=jetzt(),
    ):
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, FALSCHER_SCHLUESSEL)
