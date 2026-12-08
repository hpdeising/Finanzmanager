# SPDX-License-Identifier: AGPL-3.0-or-later
"""Aufträge an den Sicherungsdienst anlegen und lesen (Fachkonzept 11.1, E-44).

Ändert sich, womit sich eine Sicherung öffnen lässt, legt die Anwendung in derselben
Transaktion einen Auftrag an. Scheitert die Änderung, gibt es auch keinen Auftrag; gelingt
sie, meldet die Datenbank ihn mit dem Commit dem Dienst ``sicherung`` (Migration 0014).

Die Laufzeitrolle darf nur ``haushalt_id`` und ``anlass`` setzen. Status, Zeitpunkte und
Ergebnis setzt allein der Dienst (``dienst.py``).
"""

import uuid
from dataclasses import dataclass
from datetime import datetime
from typing import cast

from sqlalchemy import insert, select
from sqlalchemy.orm import Session

from app.kern.sicherung.modelle import Anlass, Sicherungsauftrag, Status


@dataclass(frozen=True, slots=True)
class Auftragsstand:
    id: uuid.UUID
    anlass: Anlass
    status: Status
    angelegt_am: datetime
    beendet_am: datetime | None
    datei: str | None
    fehler: str | None


def lege_auftrag_an(session: Session, *, haushalt_id: uuid.UUID, anlass: Anlass) -> uuid.UUID:
    """Neuer Auftrag im Status ``offen``; gemeldet wird er erst mit dem Commit."""
    return session.execute(
        insert(Sicherungsauftrag)
        .values(haushalt_id=haushalt_id, anlass=anlass)
        .returning(Sicherungsauftrag.id)
    ).scalar_one()


def lies_auftrag(
    session: Session, *, haushalt_id: uuid.UUID, auftrag_id: uuid.UUID
) -> Auftragsstand | None:
    """Stand eines Auftrags dieses Haushalts; ``None``, wenn es ihn hier nicht gibt."""
    auftrag = session.scalars(
        select(Sicherungsauftrag).where(
            Sicherungsauftrag.id == auftrag_id, Sicherungsauftrag.haushalt_id == haushalt_id
        )
    ).one_or_none()
    if auftrag is None:
        return None
    return Auftragsstand(
        id=auftrag.id,
        anlass=cast("Anlass", auftrag.anlass),
        status=cast("Status", auftrag.status),
        angelegt_am=auftrag.angelegt_am,
        beendet_am=auftrag.beendet_am,
        datei=auftrag.datei,
        fehler=auftrag.fehler,
    )
