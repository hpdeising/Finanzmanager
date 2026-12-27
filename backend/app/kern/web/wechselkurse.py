# SPDX-License-Identifier: AGPL-3.0-or-later
"""Zustimmung zu den Wechselkursen der EZB und eigene Kurse (Fachkonzept Kap. 5.9, 11.1; E-77).

Jede Person sieht und ändert nur ihre eigenen Angaben. Geladen wird hier nichts; das tun die
Module, die Kurse brauchen. Die Anwendung bindet den Router mit der Anmeldung ein.
"""

import uuid
from datetime import date
from typing import Final

from fastapi import APIRouter, HTTPException, Response, status
from pydantic import BaseModel, ConfigDict, Field

from app.kern import wechselkurse
from app.kern.sicherheit import jetzt
from app.kern.web.abhaengigkeiten import AngemeldetAbh, Sitzung
from app.kern.web.typen import Dezimaltext
from app.kern.zeit import heute

PFAD: Final = "/api/wechselkurse"

router = APIRouter(prefix=PFAD, tags=["wechselkurse"])


class EigenerKursAusgabe(BaseModel):
    id: uuid.UUID
    waehrung: str
    tag: date
    kurs: Dezimaltext = Field(description="Einheiten der Währung je Euro.")


class WechselkurseAusgabe(BaseModel):
    adresse: str = Field(description="Woher die Referenzkurse kommen.")
    zugestimmt: bool = Field(description="Ob das Programm für dich dort laden darf.")
    bis: date | None = Field(description="Letzter geladener Tag; fehlt vor dem ersten Laden.")
    eigene: list[EigenerKursAusgabe]


class EigenerKursEingabe(BaseModel):
    model_config = ConfigDict(extra="forbid")

    waehrung: str = Field(max_length=10)
    tag: date
    kurs: Dezimaltext = Field(description="Einheiten der Währung je Euro.")


def _stand(session: Sitzung, benutzer_id: uuid.UUID, antwort: Response) -> WechselkurseAusgabe:
    antwort.headers["Cache-Control"] = "no-store"
    stand = session.get(wechselkurse.WechselkursStandZeile, 1)
    return WechselkurseAusgabe(
        adresse=wechselkurse.ADRESSE,
        zugestimmt=wechselkurse.hat_zugestimmt(session, benutzer_id),
        bis=None if stand is None else stand.bis,
        eigene=[
            EigenerKursAusgabe(id=k.id, waehrung=k.waehrung, tag=k.tag, kurs=k.kurs)
            for k in wechselkurse.eigene_kurse(session, benutzer_id)
        ],
    )


@router.get("")
def lies_wechselkurse(
    session: Sitzung, anmeldung: AngemeldetAbh, antwort: Response
) -> WechselkurseAusgabe:
    """Eigene Zustimmung, eigene Kurse und wie weit die Kurse der EZB reichen."""
    return _stand(session, anmeldung.benutzer_id, antwort)


@router.put("/zustimmung")
def stimme_wechselkursen_zu(
    session: Sitzung, anmeldung: AngemeldetAbh, antwort: Response
) -> WechselkurseAusgabe:
    """Dem Laden bei der EZB zustimmen, nach dem Hinweis, was sie erfährt; gilt für alle Module."""
    wechselkurse.stimme_zu(session, anmeldung.benutzer_id, jetzt())
    return _stand(session, anmeldung.benutzer_id, antwort)


@router.delete("/zustimmung")
def nimm_zustimmung_zurueck(
    session: Sitzung, anmeldung: AngemeldetAbh, antwort: Response
) -> WechselkurseAusgabe:
    """Ab sofort nichts mehr bei der EZB laden; vorhandene Kurse gelten weiter."""
    wechselkurse.nimm_zurueck(session, anmeldung.benutzer_id)
    return _stand(session, anmeldung.benutzer_id, antwort)


@router.post("/eigene", status_code=status.HTTP_201_CREATED)
def trage_kurs_ein(
    eingabe: EigenerKursEingabe, session: Sitzung, anmeldung: AngemeldetAbh, antwort: Response
) -> WechselkurseAusgabe:
    """Eigener Kurs für einen Tag ohne Kurs der EZB; ein Kurs vom selben Tag wird ersetzt."""
    try:
        wechselkurse.trage_kurs_ein(
            session,
            benutzer_id=anmeldung.benutzer_id,
            waehrung=eingabe.waehrung,
            tag=eingabe.tag,
            kurs=eingabe.kurs,
            heute=heute(),
        )
    except wechselkurse.EigenerKursError as fehler:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, str(fehler)) from None
    return _stand(session, anmeldung.benutzer_id, antwort)


@router.delete("/eigene/{kurs_id}")
def loesche_kurs(
    kurs_id: uuid.UUID, session: Sitzung, anmeldung: AngemeldetAbh, antwort: Response
) -> WechselkurseAusgabe:
    if not wechselkurse.loesche_kurs(session, anmeldung.benutzer_id, kurs_id):
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Diesen Kurs gibt es nicht.")
    return _stand(session, anmeldung.benutzer_id, antwort)
