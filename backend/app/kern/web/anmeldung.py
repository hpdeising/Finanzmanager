# SPDX-License-Identifier: AGPL-3.0-or-later
"""Routen für Sitzung, Anmeldung und Abmeldung (Fachkonzept 11.1).

``GET /api/sitzung`` sagt der Oberfläche, ob der Haushalt eingerichtet und ob jemand angemeldet
ist, und gibt dann das CSRF-Token der Sitzung zurück. Die Anmeldung setzt das Cookie der
Sitzung; ein Fehlschlag antwortet immer gleich (Fachkonzept 11.1, Sperre nach Fehlversuchen).
"""

from typing import Final

from fastapi import APIRouter, HTTPException, Request, Response, status
from pydantic import BaseModel, ConfigDict

from app.kern.sicherheit import (
    SPERRDAUER,
    SPERRE_NACH,
    Benutzer,
    beende_sitzung,
    jetzt,
    melde_an,
    pruefe_sitzung,
    starte_sitzung,
)
from app.kern.web.abhaengigkeiten import (
    SITZUNG_COOKIE,
    AngemeldetAbh,
    PasswortHasherAbh,
    Sitzung,
    installierter_haushalt,
    loesche_sitzungscookie,
    setze_sitzungscookie,
)

FEHLSCHLAG: Final = (
    "Anmeldung fehlgeschlagen. Anmeldename oder Passwort stimmen nicht, oder die Anmeldung ist "
    f"nach {SPERRE_NACH} Fehlversuchen für {int(SPERRDAUER.total_seconds() // 60)} Minuten "
    "gesperrt."
)

router = APIRouter(prefix="/api", tags=["anmeldung"])


class AnmeldungEingabe(BaseModel):
    model_config = ConfigDict(extra="forbid")

    anmeldename: str
    passwort: str


class SitzungAusgabe(BaseModel):
    """Stand für die Oberfläche; ``csrf_token`` gehört in den Header jeder Änderung."""

    eingerichtet: bool
    angemeldet: bool
    anmeldename: str | None = None
    csrf_token: str | None = None


@router.get("/sitzung")
def lies_sitzung(request: Request, session: Sitzung) -> SitzungAusgabe:
    eingerichtet = installierter_haushalt(session) is not None
    token = request.cookies.get(SITZUNG_COOKIE, "")
    sitzung_ = pruefe_sitzung(session, token=token, zeitpunkt=jetzt()) if token else None
    if sitzung_ is None:
        return SitzungAusgabe(eingerichtet=eingerichtet, angemeldet=False)
    benutzer = session.get_one(Benutzer, sitzung_.benutzer_id)
    return SitzungAusgabe(
        eingerichtet=eingerichtet,
        angemeldet=True,
        anmeldename=benutzer.anmeldename,
        csrf_token=sitzung_.csrf_token,
    )


@router.post("/anmeldung")
def melde_benutzer_an(
    eingabe: AnmeldungEingabe, antwort: Response, session: Sitzung, hasher: PasswortHasherAbh
) -> SitzungAusgabe:
    zeitpunkt = jetzt()
    benutzer = melde_an(
        session,
        anmeldename=eingabe.anmeldename,
        passwort=eingabe.passwort,
        hasher=hasher,
        zeitpunkt=zeitpunkt,
    )
    if benutzer is None:
        session.commit()  # Fehlversuche und Sperre bleiben erhalten
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, FEHLSCHLAG)
    neu = starte_sitzung(session, benutzer_id=benutzer.id, zeitpunkt=zeitpunkt)
    setze_sitzungscookie(antwort, neu)
    return SitzungAusgabe(
        eingerichtet=True,
        angemeldet=True,
        anmeldename=benutzer.anmeldename,
        csrf_token=neu.csrf_token,
    )


@router.post("/abmeldung", status_code=status.HTTP_204_NO_CONTENT)
def melde_benutzer_ab(anmeldung: AngemeldetAbh, antwort: Response, session: Sitzung) -> None:
    beende_sitzung(session, token=anmeldung.token)
    loesche_sitzungscookie(antwort)
