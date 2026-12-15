# SPDX-License-Identifier: AGPL-3.0-or-later
"""Liste der aktiven Benutzer des Haushalts (Fachkonzept 11.1, Rechte; E-53, E-54).

Jeder angemeldete Benutzer sieht sie: Wer eine Akte freigibt oder überträgt, wählt hier die
Person. Deaktivierte Benutzer fehlen. Die Liste nennt nur Anmeldename und Rolle.

Dem Verwalter sagt sie außerdem, wen eine Wiederherstellung nach seinem Entfernen
zurückgebracht hat; die Oberfläche fordert ihn auf, die Person erneut zu entfernen
(Kap. 11.1, Benutzer nach einer Wiederherstellung; E-56). Anderen sagt sie das nicht, weil sie
die Benutzerverwaltung im Audit-Log nicht sehen (E-55). Statt zu entfernen, kann der Verwalter
die Person bewusst behalten (``POST /api/benutzer/{id}/behalten``, Entscheidung vom 15.12.2026).
"""

import uuid
from typing import Final

from fastapi import APIRouter, HTTPException, Response, status
from pydantic import BaseModel
from sqlalchemy import select

from app.kern.sicherheit import Benutzer, jetzt
from app.kern.sicherung import (
    BehaltenNichtErlaubtError,
    NichtZurueckgekehrtError,
    PersonUnbekanntError,
    behalte,
    zurueckgekehrte,
)
from app.kern.web.abhaengigkeiten import PersonAbh, Sitzung

router = APIRouter(prefix="/api/benutzer", tags=["benutzer"])

NUR_VERWALTER: Final = "Nur ein Verwalter kann eine Person behalten."
NICHT_ZURUECKGEKEHRT: Final = "Diese Person hat keine Wiederherstellung zurückgebracht."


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


@router.post("/{benutzer_id}/behalten", status_code=status.HTTP_204_NO_CONTENT)
def behalte_person(benutzer_id: uuid.UUID, session: Sitzung, person: PersonAbh) -> Response:
    """Eine Person, die eine Wiederherstellung zurückgebracht hat, bewusst behalten (E-56,
    Entscheidung vom 15.12.2026). Nur für Verwalter (sonst 403) und nur für eine zurückgekehrte
    Person (sonst 409)."""
    try:
        behalte(
            session,
            handelnder=session.get_one(Benutzer, person.benutzer_id),
            benutzer_id=benutzer_id,
            zeitpunkt=jetzt(),
        )
    except BehaltenNichtErlaubtError:
        raise HTTPException(status.HTTP_403_FORBIDDEN, NUR_VERWALTER) from None
    except PersonUnbekanntError:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Benutzer nicht gefunden.") from None
    except NichtZurueckgekehrtError:
        raise HTTPException(status.HTTP_409_CONFLICT, NICHT_ZURUECKGEKEHRT) from None
    return Response(status_code=status.HTTP_204_NO_CONTENT)
