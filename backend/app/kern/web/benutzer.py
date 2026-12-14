# SPDX-License-Identifier: AGPL-3.0-or-later
"""Liste der aktiven Benutzer des Haushalts (Fachkonzept 11.1, Rechte; E-53, E-54).

Jeder angemeldete Benutzer sieht sie: Wer eine Akte freigibt oder überträgt, wählt hier die
Person. Deaktivierte Benutzer fehlen. Die Liste nennt nur Anmeldename und Rolle.

Dem Verwalter sagt sie außerdem, wen eine Wiederherstellung nach seinem Entfernen
zurückgebracht hat; die Oberfläche fordert ihn auf, die Person erneut zu entfernen
(Kap. 11.1, Benutzer nach einer Wiederherstellung; E-56). Anderen sagt sie das nicht, weil sie
die Benutzerverwaltung im Audit-Log nicht sehen (E-55).
"""

import uuid

from fastapi import APIRouter
from pydantic import BaseModel
from sqlalchemy import select

from app.kern.sicherheit import Benutzer
from app.kern.sicherung import zurueckgekehrte
from app.kern.web.abhaengigkeiten import PersonAbh, Sitzung

router = APIRouter(prefix="/api/benutzer", tags=["benutzer"])


class BenutzerAusgabe(BaseModel):
    id: uuid.UUID
    anmeldename: str
    verwalter: bool
    ich: bool
    zurueckgekehrt: bool
    """Nur für den Verwalter: Eine Wiederherstellung hat die Person nach ihrem Entfernen
    zurückgebracht; sie ist noch nicht erneut entfernt."""


@router.get("")
def liste_benutzer(session: Sitzung, person: PersonAbh) -> list[BenutzerAusgabe]:
    """Aktive Benutzer des Haushalts nach Anmeldename."""
    zeilen = session.scalars(
        select(Benutzer)
        .where(Benutzer.haushalt_id == person.haushalt_id, Benutzer.deaktiviert_am.is_(None))
        .order_by(Benutzer.anmeldename, Benutzer.id)
    )
    zurueck: set[uuid.UUID] = (
        zurueckgekehrte(session, person.haushalt_id) if person.verwalter else set()
    )
    return [
        BenutzerAusgabe(
            id=b.id,
            anmeldename=b.anmeldename,
            verwalter=b.verwalter,
            ich=b.id == person.benutzer_id,
            zurueckgekehrt=b.id in zurueck,
        )
        for b in zeilen
    ]
