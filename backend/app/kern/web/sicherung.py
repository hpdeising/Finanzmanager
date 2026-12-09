# SPDX-License-Identifier: AGPL-3.0-or-later
"""Stand eines Auftrags an den Sicherungsdienst (Fachkonzept 11.1, E-44).

Die Oberfläche fragt ihn ab, nachdem eine Änderung am Zugang einen Auftrag angelegt hat, und
zeigt dann das Ergebnis: den Namen der neuen Sicherung oder den Hinweis auf ``./sichern.sh``.
Die Anwendung bindet den Router mit der Anmeldung ein.
"""

import uuid

from fastapi import APIRouter, HTTPException, status
from pydantic import BaseModel

from app.kern.sicherung import lies_auftrag
from app.kern.sicherung.modelle import Status
from app.kern.web.abhaengigkeiten import HaushaltId, Sitzung

router = APIRouter(prefix="/api", tags=["sicherung"])


class SicherungsauftragAusgabe(BaseModel):
    """``datei`` ist nur der Dateiname der Sicherung; ``fehler`` nennt keine Inhalte."""

    id: uuid.UUID
    status: Status
    datei: str | None
    fehler: str | None


@router.get("/sicherungsauftraege/{auftrag_id}")
def lies_sicherungsauftrag(
    auftrag_id: uuid.UUID, haushalt_id: HaushaltId, session: Sitzung
) -> SicherungsauftragAusgabe:
    stand = lies_auftrag(session, haushalt_id=haushalt_id, auftrag_id=auftrag_id)
    if stand is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Diesen Sicherungsauftrag gibt es nicht.")
    return SicherungsauftragAusgabe(
        id=stand.id, status=stand.status, datei=stand.datei, fehler=stand.fehler
    )
