# SPDX-License-Identifier: AGPL-3.0-or-later
"""Routen für Einladungen (Fachkonzept 11.1, E-51, E-53).

- ``/api/einladungen``: Ein angemeldeter Verwalter lädt ein, sieht die offenen Einladungen und
  zieht sie zurück. Der Code steht nur in der Antwort, die ihn erzeugt hat.
- ``/api/einladung/annahme``: ohne Sitzung erreichbar. Mit dem Code legt die Person Anmeldename
  und Passwort fest und ist danach angemeldet, mit ihrem Wiederherstellungsschlüssel wie nach
  der Einrichtung (E-42). In derselben Transaktion entsteht ein Auftrag für eine Sicherung.

Ein falscher oder abgelaufener Code antwortet immer gleich. Der Code erscheint in keiner
späteren Antwort und in keinem Protokoll.
"""

import uuid
from datetime import datetime
from typing import Final

from fastapi import APIRouter, HTTPException, Response, status
from pydantic import BaseModel, ConfigDict

from app.kern.sicherheit import (
    BenutzerUngueltigError,
    BetriebsartUngueltigError,
    Einladung,
    EinladungNichtErlaubtError,
    EinladungUngueltigError,
    GewaehlteBetriebsart,
    PasswortUngueltigError,
    jetzt,
    lade_ein,
    nimm_an,
    offene_einladungen,
    ziehe_zurueck,
)
from app.kern.sicherheit.modelle import Benutzer
from app.kern.sicherung import lege_auftrag_an
from app.kern.web.abhaengigkeiten import AngemeldetAbh, PasswortHasherAbh, Sitzung
from app.kern.web.anmeldung import SitzungAusgabe, melde_an_mit_zugang

CODE_FALSCH: Final = "Der Einladungscode stimmt nicht oder ist abgelaufen."

geschuetzt = APIRouter(prefix="/api/einladungen", tags=["einladung"])
oeffentlich = APIRouter(prefix="/api/einladung", tags=["einladung"])


class EinladungEingabe(BaseModel):
    """``betriebsart`` genau bei der Einladung der zweiten Person (Haushalt ``einzel``)."""

    model_config = ConfigDict(extra="forbid")

    betriebsart: GewaehlteBetriebsart | None = None


class EinladungAusgabe(BaseModel):
    id: uuid.UUID
    eingeladen_von: uuid.UUID
    betriebsart: GewaehlteBetriebsart | None
    gueltig_bis: datetime
    angelegt_am: datetime


class NeueEinladungAusgabe(EinladungAusgabe):
    einladungscode: str
    """Steht nur in dieser Antwort; der Server kennt ihn danach nicht mehr."""


class AnnahmeEingabe(BaseModel):
    model_config = ConfigDict(extra="forbid")

    einladungscode: str
    anmeldename: str
    passwort: str


def _ausgabe(einladung: Einladung) -> EinladungAusgabe:
    return EinladungAusgabe.model_validate(einladung, from_attributes=True)


def _verwalter(session: Sitzung, anmeldung: AngemeldetAbh) -> Benutzer:
    return session.get_one(Benutzer, anmeldung.benutzer_id)


_NUR_VERWALTER: Final = "Nur ein Verwalter lädt ein und zieht Einladungen zurück."


@geschuetzt.post("", status_code=status.HTTP_201_CREATED)
def lade_person_ein(
    eingabe: EinladungEingabe,
    anmeldung: AngemeldetAbh,
    session: Sitzung,
    hasher: PasswortHasherAbh,
) -> NeueEinladungAusgabe:
    """Neue Einladung mit Code; er gilt einmal und 24 Stunden (E-51)."""
    try:
        einladung, code = lade_ein(
            session,
            verwalter=_verwalter(session, anmeldung),
            dek=anmeldung.dek,
            betriebsart=eingabe.betriebsart,
            hasher=hasher,
            zeitpunkt=jetzt(),
        )
    except EinladungNichtErlaubtError:
        raise HTTPException(status.HTTP_403_FORBIDDEN, _NUR_VERWALTER) from None
    except BetriebsartUngueltigError as fehler:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, str(fehler)) from None
    return NeueEinladungAusgabe(**_ausgabe(einladung).model_dump(), einladungscode=code)


@geschuetzt.get("")
def liste_einladungen(anmeldung: AngemeldetAbh, session: Sitzung) -> list[EinladungAusgabe]:
    """Offene Einladungen des Haushalts, ohne Codes; nur für Verwalter."""
    verwalter = _verwalter(session, anmeldung)
    if not verwalter.verwalter:
        raise HTTPException(status.HTTP_403_FORBIDDEN, _NUR_VERWALTER)
    return [_ausgabe(e) for e in offene_einladungen(session, anmeldung.haushalt_id, jetzt())]


@geschuetzt.delete("/{einladung_id}", status_code=status.HTTP_204_NO_CONTENT)
def ziehe_einladung_zurueck(
    einladung_id: uuid.UUID, anmeldung: AngemeldetAbh, session: Sitzung
) -> None:
    """Einladung zurückziehen; ihr Code öffnet danach nichts mehr."""
    try:
        geloescht = ziehe_zurueck(
            session,
            verwalter=_verwalter(session, anmeldung),
            einladung_id=einladung_id,
            zeitpunkt=jetzt(),
        )
    except EinladungNichtErlaubtError:
        raise HTTPException(status.HTTP_403_FORBIDDEN, _NUR_VERWALTER) from None
    if not geloescht:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Die Einladung gibt es nicht (mehr).")


@oeffentlich.post("/annahme", status_code=status.HTTP_201_CREATED)
def nimm_einladung_an(
    eingabe: AnnahmeEingabe, antwort: Response, session: Sitzung, hasher: PasswortHasherAbh
) -> SitzungAusgabe:
    """Einladung annehmen und anmelden; die Antwort enthält den Wiederherstellungsschlüssel
    genau einmal (E-42, E-51)."""
    try:
        benutzer, zugang = nimm_an(
            session,
            code=eingabe.einladungscode,
            anmeldename=eingabe.anmeldename,
            passwort=eingabe.passwort,
            hasher=hasher,
            zeitpunkt=jetzt(),
        )
    except EinladungUngueltigError:
        raise HTTPException(status.HTTP_403_FORBIDDEN, CODE_FALSCH) from None
    except (BenutzerUngueltigError, PasswortUngueltigError) as fehler:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, str(fehler)) from None
    auftrag = lege_auftrag_an(
        session, haushalt_id=benutzer.haushalt_id, anlass="einladung_angenommen"
    )
    return melde_an_mit_zugang(session, antwort, benutzer, zugang, sicherungsauftrag=auftrag)
