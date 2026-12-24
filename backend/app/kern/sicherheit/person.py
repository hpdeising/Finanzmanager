# SPDX-License-Identifier: AGPL-3.0-or-later
"""Wer eine Anfrage stellt, mit der Betriebsart seines Haushalts (Fachkonzept 11.1, E-53).

Der Kern kennt nur Benutzer, Haushalt und Betriebsart. Was ein Benutzer an einer Akte darf,
entscheidet das Modul, dem die Akte gehört (E-54); es bekommt dafür diese Angaben.
"""

import uuid
from dataclasses import dataclass, replace

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.kern.haushalt import Betriebsart, Haushalt
from app.kern.sicherheit.modelle import Benutzer


@dataclass(frozen=True, slots=True)
class Person:
    """Ein angemeldeter Benutzer mit Haushalt, Betriebsart und Rolle Verwalter."""

    benutzer_id: uuid.UUID
    haushalt_id: uuid.UUID
    betriebsart: Betriebsart
    verwalter: bool
    sprachmodell: bool = False
    """Ein Sprachmodell handelt für die Person, über MCP oder im Chat (E-64, E-66). Eine Akte,
    die ihr nicht gehört, sieht es nur mit Erlaubnis des Eigentümers; das prüft das Modul."""

    @property
    def getrennt(self) -> bool:
        """``haushalt_getrennt``: jeder sieht nur, was ihm gehört oder freigegeben ist."""
        return self.betriebsart == "haushalt_getrennt"

    def sieht_angelegtes(self, angelegt_von: uuid.UUID, *, angelegt_von_aktiv: bool) -> bool:
        """Ob die Person etwas sieht, das ``angelegt_von`` angelegt hat, ohne Akte dazwischen;
        so etwa Importläufe (Kap. 11.1, Rechte).

        Eigenes immer. Fremdes nur außerhalb von ``haushalt_getrennt`` und nur, solange der
        Benutzer, der es angelegt hat, aktiv ist: Was eine entfernte Person angelegt hat, wird
        behandelt wie ihre Akten, in jeder Betriebsart (Entscheidung vom 14.12.2026, E-54).
        """
        if angelegt_von == self.benutzer_id:
            return True
        return not self.getrennt and angelegt_von_aktiv


def aktive_benutzer(session: Session, haushalt_id: uuid.UUID) -> set[uuid.UUID]:
    """IDs der Benutzer des Haushalts, die nicht entfernt sind (E-52)."""
    return set(
        session.scalars(
            select(Benutzer.id).where(
                Benutzer.haushalt_id == haushalt_id, Benutzer.deaktiviert_am.is_(None)
            )
        )
    )


def person(session: Session, benutzer_id: uuid.UUID) -> Person:
    """Person zu einem Benutzer; der Aufrufer hat die Anmeldung schon geprüft."""
    benutzer, betriebsart = session.execute(
        select(Benutzer, Haushalt.betriebsart)
        .join(Haushalt, Haushalt.id == Benutzer.haushalt_id)
        .where(Benutzer.id == benutzer_id)
    ).one()
    return Person(
        benutzer_id=benutzer.id,
        haushalt_id=benutzer.haushalt_id,
        betriebsart=betriebsart,
        verwalter=benutzer.verwalter,
    )


def sprachmodell_der_person(session: Session, benutzer_id: uuid.UUID) -> Person:
    """Person, für die ein Sprachmodell handelt: ohne Rechte eines Verwalters, auch wenn sie
    Verwalter ist (Kap. 11.1; E-64, E-66)."""
    return replace(person(session, benutzer_id), verwalter=False, sprachmodell=True)
