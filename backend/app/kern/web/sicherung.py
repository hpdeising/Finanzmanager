# SPDX-License-Identifier: AGPL-3.0-or-later
"""Stand der Sicherung und der Aufträge an den Sicherungsdienst (Fachkonzept 11.1, E-44).

Den Stand eines Auftrags fragt die Oberfläche ab, nachdem eine Änderung am Zugang einen Auftrag
angelegt hat, und zeigt dann das Ergebnis: den Namen der neuen Sicherung oder den Hinweis auf
``./sichern.sh``.

Den Stand der Sicherung zeigt das Widget „Sicherung“ des Kerns im Dashboard; bleibt sie aus,
warnt die Oberfläche zusätzlich über allen Seiten (``stand.py``). Die Anwendung liest ihn nur
(E-19). Die Anwendung bindet den Router mit der Anmeldung ein.
"""

import uuid
from datetime import datetime
from typing import Final

from fastapi import APIRouter, HTTPException, status
from pydantic import BaseModel

from app.kern.dashboard import REGISTER, Bereich, Widget
from app.kern.sicherheit.anmeldung import jetzt
from app.kern.sicherung import lies_auftrag
from app.kern.sicherung.modelle import Ergebnis, Status
from app.kern.sicherung.stand import Warnung, lies_sicherungsstand, warnung
from app.kern.web.abhaengigkeiten import HaushaltId, Sitzung

STAND: Final = "/api/sicherungsstand"

router = APIRouter(prefix="/api", tags=["sicherung"])

# Ganz unten: Bleibt die Sicherung aus, warnt das Banner über der ganzen Seite (Kap. 11.1).
REGISTER.melde_an(
    Widget("kern.sicherung", "Sicherung", STAND, reihenfolge=0, bereich=Bereich.SYSTEM)
)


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


class SicherungsstandAusgabe(BaseModel):
    """Zeitpunkte in UTC; ``warnung`` ist ``None``, solange die Sicherung aktuell ist."""

    letzte_sicherung: datetime | None
    letzter_versuch: datetime | None
    ergebnis: Ergebnis | None
    warnung: Warnung | None


@router.get("/sicherungsstand")
def lies_stand(haushalt_id: HaushaltId, session: Sitzung) -> SicherungsstandAusgabe:
    stand = lies_sicherungsstand(session, haushalt_id=haushalt_id)
    return SicherungsstandAusgabe(
        letzte_sicherung=stand.erfolg_am if stand else None,
        letzter_versuch=stand.versuch_am if stand else None,
        ergebnis=stand.ergebnis if stand else None,
        warnung=warnung(stand, jetzt()),
    )
