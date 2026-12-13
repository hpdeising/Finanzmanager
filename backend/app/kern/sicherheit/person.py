# SPDX-License-Identifier: AGPL-3.0-or-later
"""Wer eine Anfrage stellt, mit der Betriebsart seines Haushalts (Fachkonzept 11.1, E-53).

Der Kern kennt nur Benutzer, Haushalt und Betriebsart. Was ein Benutzer an einer Akte darf,
entscheidet das Modul, dem die Akte gehört (E-54); es bekommt dafür diese Angaben.
"""

import uuid
from dataclasses import dataclass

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

    @property
    def getrennt(self) -> bool:
        """``haushalt_getrennt``: jeder sieht nur, was ihm gehört oder freigegeben ist."""
        return self.betriebsart == "haushalt_getrennt"

    def sieht_angelegtes(self, angelegt_von: uuid.UUID) -> bool:
        """Ob die Person etwas sieht, das ``angelegt_von`` angelegt hat, ohne Akte dazwischen.

        In ``haushalt_getrennt`` nur Eigenes, sonst alles im Haushalt; so etwa Importe
        (Kap. 11.1, Rechte).
        """
        return not self.getrennt or angelegt_von == self.benutzer_id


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
