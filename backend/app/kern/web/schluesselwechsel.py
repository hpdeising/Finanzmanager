# SPDX-License-Identifier: AGPL-3.0-or-later
"""Routen zum Entfernen eines Benutzers und zum Schlüsselwechsel (Fachkonzept 11.1, E-52).

- ``POST /api/benutzer/{id}/entfernung``: Ein Verwalter entfernt einen Benutzer. Der Zugang ist
  sofort gesperrt, der Schlüsselwechsel beginnt. Die anfragende Sitzung behält ihren Zugang
  mit dem neuen Schlüssel; alle anderen Sitzungen des Haushalts enden.
- ``GET /api/schluesselwechsel``: Stand des Wechsels für jeden angemeldeten Benutzer: offene
  Dokumente und offene Zeilen mit verschlüsselten Texten (E-62).
- ``POST /api/schluesselwechsel/abschnitt``: einen Abschnitt neu verschlüsseln. Die Oberfläche
  ruft das wiederholt, bis der Wechsel endet; nach einem Abbruch setzt die nächste Anmeldung
  fort. Jeder verbleibende Benutzer darf das, weil jeder den neuen DEK hat.

Antworten nennen nur Zahlen und IDs, keine Inhalte.
"""

import uuid
from typing import Final

from fastapi import APIRouter, HTTPException, status
from pydantic import BaseModel

from app.kern.schluesselwechsel import (
    AblageNichtBereitError,
    BenutzerUnbekanntError,
    EntfernenNichtErlaubtError,
    SchluesselPasstNichtError,
    SchluesselwechselLaeuftError,
    Stand,
    entferne_benutzer,
    setze_fort,
    stand,
)
from app.kern.sicherheit import Benutzer, jetzt
from app.kern.web.abhaengigkeiten import AngemeldetAbh, OptionaleAblage, Sitzung

router = APIRouter(tags=["schluesselwechsel"])

KEINE_ABLAGE: Final = (
    "Der Speicherort der Dokumente ist nicht eingerichtet oder enthält keine Dokumente. Der "
    "Schlüsselwechsel wartet, bis er wieder erreichbar ist; geändert wurde nichts."
)


class SchluesselwechselAusgabe(BaseModel):
    laeuft: bool
    offene_dokumente: int
    offene_texte: int
    """Zeilen mit verschlüsselten Texten, die noch neu zu verschlüsseln sind (E-62)."""
    sicherungsauftrag: uuid.UUID | None = None
    """Auftrag an den Sicherungsdienst, wenn diese Anfrage den Wechsel beendet hat (E-52)."""


def _ausgabe(stand_: Stand) -> SchluesselwechselAusgabe:
    return SchluesselwechselAusgabe(
        laeuft=stand_.laeuft,
        offene_dokumente=stand_.offene_dokumente,
        offene_texte=stand_.offene_texte,
        sicherungsauftrag=stand_.sicherungsauftrag,
    )


@router.post("/api/benutzer/{benutzer_id}/entfernung")
def entferne(
    benutzer_id: uuid.UUID, anmeldung: AngemeldetAbh, session: Sitzung
) -> SchluesselwechselAusgabe:
    """Benutzer entfernen; immer mit Schlüsselwechsel (E-52). Nur für Verwalter."""
    try:
        ergebnis = entferne_benutzer(
            session,
            handelnder=session.get_one(Benutzer, anmeldung.benutzer_id),
            benutzer_id=benutzer_id,
            dek=anmeldung.dek,
            token=anmeldung.token,
            zeitpunkt=jetzt(),
        )
    except EntfernenNichtErlaubtError as fehler:
        raise HTTPException(status.HTTP_403_FORBIDDEN, str(fehler)) from None
    except BenutzerUnbekanntError:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Benutzer nicht gefunden.") from None
    except (SchluesselwechselLaeuftError, SchluesselPasstNichtError) as fehler:
        raise HTTPException(status.HTTP_409_CONFLICT, str(fehler)) from None
    return _ausgabe(ergebnis)


@router.get("/api/schluesselwechsel")
def lies_stand(anmeldung: AngemeldetAbh, session: Sitzung) -> SchluesselwechselAusgabe:
    """Läuft ein Schlüsselwechsel, und wie viele Dokumente sind noch offen?"""
    return _ausgabe(stand(session, anmeldung.haushalt_id))


@router.post("/api/schluesselwechsel/abschnitt")
def setze_wechsel_fort(
    anmeldung: AngemeldetAbh, session: Sitzung, ablage: OptionaleAblage
) -> SchluesselwechselAusgabe:
    """Einen Abschnitt neu verschlüsseln; endet der Wechsel, entsteht ein Sicherungsauftrag."""
    try:
        ergebnis = setze_fort(
            session, ablage, haushalt_id=anmeldung.haushalt_id, dek=anmeldung.dek, zeitpunkt=jetzt()
        )
    except SchluesselPasstNichtError as fehler:
        raise HTTPException(status.HTTP_409_CONFLICT, str(fehler)) from None
    except AblageNichtBereitError:
        raise HTTPException(status.HTTP_503_SERVICE_UNAVAILABLE, KEINE_ABLAGE) from None
    return _ausgabe(ergebnis)
