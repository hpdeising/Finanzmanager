# SPDX-License-Identifier: AGPL-3.0-or-later
"""Liste der aktiven Benutzer des Haushalts (Fachkonzept 11.1, Rechte; E-53, E-54).

Jeder angemeldete Benutzer sieht sie: Wer eine Akte freigibt oder überträgt, wählt hier die
Person. Deaktivierte Benutzer fehlen. Die Liste nennt nur Anmeldename und Rolle.
"""

import uuid

from fastapi import APIRouter
from pydantic import BaseModel
from sqlalchemy import select

from app.kern.sicherheit import Benutzer
from app.kern.web.abhaengigkeiten import PersonAbh, Sitzung

router = APIRouter(prefix="/api/benutzer", tags=["benutzer"])


class BenutzerAusgabe(BaseModel):
    id: uuid.UUID
    anmeldename: str
    verwalter: bool
    ich: bool


@router.get("")
def liste_benutzer(session: Sitzung, person: PersonAbh) -> list[BenutzerAusgabe]:
    """Aktive Benutzer des Haushalts nach Anmeldename."""
    zeilen = session.scalars(
        select(Benutzer)
        .where(Benutzer.haushalt_id == person.haushalt_id, Benutzer.deaktiviert_am.is_(None))
        .order_by(Benutzer.anmeldename, Benutzer.id)
    )
    return [
        BenutzerAusgabe(
            id=b.id,
            anmeldename=b.anmeldename,
            verwalter=b.verwalter,
            ich=b.id == person.benutzer_id,
        )
        for b in zeilen
    ]
