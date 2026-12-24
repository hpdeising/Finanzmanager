# SPDX-License-Identifier: AGPL-3.0-or-later
"""Routen für die eigene Einrichtung des Chats in der Akte (Fachkonzept 11.1, E-66; M9d).

Jede Person richtet den Chat nur für sich ein; einen Weg für andere gibt es nicht, auch nicht für
Verwalter. Einschalten und jeder neue Anbieter, Schlüssel oder jede neue Adresse verlangen das
Passwort erneut; Fehlversuche zählen wie bei der Anmeldung. Der API-Schlüssel steht in keiner
Antwort, auch nicht gekürzt.

Modellliste und „Verbindung prüfen“ bauen je eine Verbindung zur eingestellten Adresse auf, nur
auf diese Handlung hin und ohne Aktendaten. Beide geben ihre Datenbankverbindung vorher zurück.
"""

import logging
import time
from collections.abc import AsyncGenerator
from contextlib import aclosing, asynccontextmanager
from datetime import datetime
from typing import Annotated, Final

from fastapi import APIRouter, Depends, HTTPException, Request, status
from pydantic import BaseModel, ConfigDict, Field

from app.kern.sicherheit import ChatEinrichtung, jetzt, pruefe_passwort
from app.kern.sicherheit.schluesselbund import schluesselbund_des_benutzers
from app.kern.sicherheit.zugang import entferne_chat_einrichtung
from app.kern.sprachmodell import (
    ADAPTER,
    ADRESSEN,
    Anbieter,
    AnbieterError,
    Ausgang,
    Fehlerart,
    Grenzen,
    Leitung,
    Modell,
    PersonText,
    Ziel,
)
from app.kern.sprachmodell.einrichtung import (
    EinrichtungUngueltigError,
    SchluesselNichtLesbarError,
    richte_ein,
    waehle_modell,
    ziel_der_person,
)
from app.kern.stammdaten import Denkaufwand
from app.kern.web.abhaengigkeiten import AngemeldetAbh, GeraetAbh, PasswortHasherAbh, Sitzung
from app.kern.web.zugang import falsches_passwort

_logger = logging.getLogger(__name__)

NICHT_EINGERICHTET: Final = "Der Chat ist nicht eingerichtet."
KEIN_MODELL: Final = "Bitte zuerst ein Modell wählen."
NICHT_LESBAR: Final = (
    "Der gespeicherte API-Schlüssel ist nicht lesbar. Entferne die Einrichtung und lege sie neu an."
)
# Fester Text von „Verbindung prüfen“; er enthält keine Daten aus dem Programm.
PRUEFANWEISUNG: Final = "Das ist eine Prüfung der Verbindung."
PRUEFSATZ: Final = "Antworte nur mit dem Wort „bereit“."
# Kürzer als die Wartezeit von nginx (120 s), damit die Person die Meldung noch bekommt.
KURZ: Final = Grenzen(ohne_daten=90, gesamt=100)

router = APIRouter(prefix="/api/zugang/chat", tags=["zugang"])


class AnbieterAusgabe(BaseModel):
    """Ein Anbieter mit fester Adresse, für den Hinweis vor dem Einschalten."""

    anbieter: Anbieter
    adresse: str


class ChatEinrichtungAusgabe(BaseModel):
    """Stand der eigenen Einrichtung. Vom Schlüssel nur, ob einer gespeichert ist."""

    eingerichtet: bool
    anbieter: Anbieter | None = None
    adresse: str | None = None
    schluessel_gespeichert: bool = False
    modell: str | None = None
    denkaufwand: str | None = None
    seit: datetime | None = None
    feste_adressen: list[AnbieterAusgabe]


class ChatEinrichtungEingabe(BaseModel):
    model_config = ConfigDict(extra="forbid")

    passwort: str
    anbieter: Anbieter
    adresse: str | None = None
    schluessel: str | None = None


Name = Annotated[str, Field(min_length=1, max_length=200, pattern=r"^\S+$")]
Stufe = Annotated[str, Field(min_length=1, max_length=50, pattern=r"^\S+$")]


class ModellwahlEingabe(BaseModel):
    """Modell und Denkaufwand; ``denkaufwand`` leer heißt „Standard des Anbieters“."""

    model_config = ConfigDict(extra="forbid")

    modell: Name
    denkaufwand: Stufe | None = None
    antwort_hoechstens: Annotated[int, Field(ge=1, le=10_000_000)] | None = None


class ModellAusgabe(BaseModel):
    """Ein Modell aus der Liste des Anbieters.

    ``stufen`` leer: Das Modell hat keinen einstellbaren Denkaufwand; ``null``: unbekannt, die
    Oberfläche bietet eine freie Eingabe an. ``standard``: was ohne Angabe gilt, falls bekannt.
    """

    kennung: str
    name: str
    stufen: list[str] | None = None
    standard: str | None = None
    antwort_hoechstens: int | None = None


def _ausgabe(zeile: ChatEinrichtung | None) -> ChatEinrichtungAusgabe:
    feste = [AnbieterAusgabe(anbieter=a, adresse=adresse) for a, adresse in ADRESSEN.items()]
    if zeile is None:
        return ChatEinrichtungAusgabe(eingerichtet=False, feste_adressen=feste)
    return ChatEinrichtungAusgabe.model_validate(
        {
            "eingerichtet": True,
            "anbieter": zeile.anbieter,
            "adresse": zeile.adresse,
            "schluessel_gespeichert": zeile.schluessel is not None,
            "modell": zeile.modell,
            "denkaufwand": zeile.denkaufwand,
            "seit": zeile.angelegt_am,
            "feste_adressen": feste,
        }
    )


@router.get("")
def stand(anmeldung: AngemeldetAbh, session: Sitzung) -> ChatEinrichtungAusgabe:
    """Eigene Einrichtung; ohne Verbindung nach außen."""
    return _ausgabe(session.get(ChatEinrichtung, anmeldung.benutzer_id))


@router.put("")
def schalte_ein(
    eingabe: ChatEinrichtungEingabe,
    anmeldung: AngemeldetAbh,
    session: Sitzung,
    hasher: PasswortHasherAbh,
    geraet: GeraetAbh,
) -> ChatEinrichtungAusgabe:
    """Chat für sich selbst einschalten oder Anbieter, Adresse und Schlüssel ersetzen."""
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
        raise falsches_passwort(session)
    try:
        zeile = richte_ein(
            session,
            benutzer_id=benutzer.id,
            bund=schluesselbund_des_benutzers(session, benutzer.id, anmeldung.dek),
            anbieter=eingabe.anbieter,
            adresse=eingabe.adresse,
            schluessel=eingabe.schluessel,
            zeitpunkt=zeitpunkt,
        )
    except EinrichtungUngueltigError as fehler:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, str(fehler)) from None
    return _ausgabe(zeile)


@router.put("/modell")
def waehle(
    eingabe: ModellwahlEingabe, anmeldung: AngemeldetAbh, session: Sitzung
) -> ChatEinrichtungAusgabe:
    """Modell und Denkaufwand wählen; ohne Passwort, weil keine neue Adresse dazukommt."""
    zeile = session.get(ChatEinrichtung, anmeldung.benutzer_id)
    if zeile is None:
        raise HTTPException(status.HTTP_409_CONFLICT, NICHT_EINGERICHTET)
    waehle_modell(
        session,
        zeile,
        modell=eingabe.modell,
        denkaufwand=eingabe.denkaufwand,
        antwort_hoechstens=eingabe.antwort_hoechstens,
        zeitpunkt=jetzt(),
    )
    return _ausgabe(zeile)


@router.delete("", status_code=status.HTTP_204_NO_CONTENT)
def entferne(anmeldung: AngemeldetAbh, session: Sitzung) -> None:
    """Schlüssel und Einstellungen löschen; der Verlauf bleibt. Ohne Einrichtung dieselbe
    Antwort."""
    entferne_chat_einrichtung(session, anmeldung.benutzer_id)


def eigenes_ziel(anmeldung: AngemeldetAbh, session: Sitzung) -> Ziel:
    """Ziel aus der eigenen Einrichtung; gibt die Datenbankverbindung zurück, bevor die Anfrage
    beim Anbieter wartet."""
    bund = schluesselbund_des_benutzers(session, anmeldung.benutzer_id, anmeldung.dek)
    try:
        ziel = ziel_der_person(session, anmeldung.benutzer_id, bund)
    except SchluesselNichtLesbarError:
        raise HTTPException(status.HTTP_409_CONFLICT, NICHT_LESBAR) from None
    if ziel is None:
        raise HTTPException(status.HTTP_409_CONFLICT, NICHT_EINGERICHTET)
    session.commit()
    return ziel


ZielAbh = Annotated[Ziel, Depends(eigenes_ziel)]


def ausgang(request: Request) -> Ausgang:
    return request.app.state.ausgang


AusgangAbh = Annotated[Ausgang, Depends(ausgang)]


def denkaufwand(request: Request) -> Denkaufwand:
    return request.app.state.denkaufwand


DenkaufwandAbh = Annotated[Denkaufwand, Depends(denkaufwand)]


@asynccontextmanager
async def _kurze_leitung(ausgang_: Ausgang, ziel: Ziel) -> AsyncGenerator[Leitung]:
    """Verbindung für eine Handlung; ein Fehler wird zur Antwort 502 (gesperrte Adresse: 422).

    Das Protokoll nennt nur Anbieterart, Dauer und Ergebnis (Fachkonzept 11.1).
    """
    beginn = time.monotonic_ns()
    ergebnis = "abgebrochen"
    try:
        async with ausgang_.verbinde(KURZ) as leitung:
            yield leitung
        ergebnis = "ok"
    except AnbieterError as fehler:
        ergebnis = fehler.art.value
        code = (
            status.HTTP_422_UNPROCESSABLE_CONTENT
            if fehler.art is Fehlerart.ADRESSE
            else status.HTTP_502_BAD_GATEWAY
        )
        raise HTTPException(code, str(fehler)) from None
    finally:
        dauer = (time.monotonic_ns() - beginn) // 1_000_000
        _logger.info(
            "Sprachmodell: Anbieter %s, Dauer %d ms, Ergebnis %s", ziel.anbieter, dauer, ergebnis
        )


def _modell_ausgabe(modell: Modell, anbieter: Anbieter, bekannt: Denkaufwand) -> ModellAusgabe:
    """Stufen aus der Schnittstelle, sonst aus den Stammdaten, sonst unbekannt (E-66)."""
    stufen, standard = modell.stufen, None
    if stufen is None and (eintrag := bekannt.stufen(anbieter, modell.kennung)) is not None:
        stufen, standard = eintrag.stufen, eintrag.standard
    return ModellAusgabe(
        kennung=modell.kennung,
        name=modell.name,
        stufen=None if stufen is None else list(stufen),
        standard=standard,
        antwort_hoechstens=modell.antwort_hoechstens,
    )


@router.post("/modelle")
async def modelle(
    ziel: ZielAbh, ausgang_: AusgangAbh, bekannt: DenkaufwandAbh
) -> list[ModellAusgabe]:
    """Modelle aus der Liste des Anbieters, mit den Stufen des Denkaufwands."""
    async with _kurze_leitung(ausgang_, ziel) as leitung:
        gefunden = await ADAPTER[ziel.anbieter].modelle(leitung, ziel)
    return [_modell_ausgabe(m, ziel.anbieter, bekannt) for m in gefunden]


@router.post("/pruefung", status_code=status.HTTP_204_NO_CONTENT)
async def pruefe_verbindung(ziel: ZielAbh, ausgang_: AusgangAbh) -> None:
    """Fester Satz ohne Aktendaten an das gewählte Modell; die Antwort wird verworfen."""
    if not ziel.modell:
        raise HTTPException(status.HTTP_409_CONFLICT, KEIN_MODELL)
    async with _kurze_leitung(ausgang_, ziel) as leitung:
        antwort = ADAPTER[ziel.anbieter].antworte(
            leitung, ziel, anweisung=PRUEFANWEISUNG, beitraege=[PersonText(PRUEFSATZ)]
        )
        async with aclosing(antwort) as strom:
            async for _ in strom:
                pass
