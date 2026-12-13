# SPDX-License-Identifier: AGPL-3.0-or-later
"""Freigaben und Übertragung einer Akte (Fachkonzept 11.1, Rechte; E-54).

Nur der Eigentümer gibt frei, ändert die Stufe einer Freigabe, entzieht sie und überträgt die
Akte. Freigegeben und übertragen wird nur an aktive Benutzer des Haushalts, nie an den
Eigentümer selbst. Beim Übertragen wählt der bisherige Eigentümer seine eigene Stufe danach:
keine, lesen oder bearbeiten. Alle Funktionen committen nicht.
"""

import uuid
from dataclasses import dataclass
from typing import Literal

from sqlalchemy import delete, select, update
from sqlalchemy.orm import Session

from app.kern.sicherheit import Benutzer, Person
from app.module.verbindlichkeiten.akten.rechte import pruefe_recht
from app.module.verbindlichkeiten.db import Akte, AkteFreigabe

Freigabestufe = Literal["lesen", "bearbeiten"]
EigeneStufe = Literal["keine", "lesen", "bearbeiten"]


class FreigabeUngueltigError(ValueError):
    """Ziel einer Freigabe oder Übertragung ist kein anderer aktiver Benutzer des Haushalts."""


@dataclass(frozen=True, slots=True)
class Freigabe:
    benutzer_id: uuid.UUID
    anmeldename: str
    stufe: Freigabestufe


def freigaben(session: Session, *, person: Person, akte_id: uuid.UUID) -> list[Freigabe]:
    """Freigaben der Akte, nach Anmeldename; nur für den Eigentümer.

    Raises:
        AkteUnbekanntError, KeinRechtError: aus ``pruefe_recht``.
    """
    pruefe_recht(session, person, akte_id, "eigentuemer")
    zeilen = session.execute(
        select(AkteFreigabe.benutzer_id, Benutzer.anmeldename, AkteFreigabe.stufe)
        .join(Benutzer, Benutzer.id == AkteFreigabe.benutzer_id)
        .where(AkteFreigabe.akte_id == akte_id)
        .order_by(Benutzer.anmeldename, Benutzer.id)
    ).all()
    return [
        Freigabe(benutzer_id, name, "bearbeiten" if s == "bearbeiten" else "lesen")
        for benutzer_id, name, s in zeilen
    ]


def _pruefe_ziel(session: Session, person: Person, benutzer_id: uuid.UUID) -> None:
    if benutzer_id == person.benutzer_id:
        msg = "Freigeben und übertragen geht nur an andere Benutzer."
        raise FreigabeUngueltigError(msg)
    ziel = session.get(Benutzer, benutzer_id)
    if ziel is None or ziel.haushalt_id != person.haushalt_id or ziel.deaktiviert_am is not None:
        msg = "Diesen Benutzer gibt es im Haushalt nicht."
        raise FreigabeUngueltigError(msg)


def gib_frei(
    session: Session,
    *,
    person: Person,
    akte_id: uuid.UUID,
    benutzer_id: uuid.UUID,
    stufe: Freigabestufe,
) -> None:
    """Akte freigeben oder die Stufe einer bestehenden Freigabe ändern.

    Raises:
        AkteUnbekanntError, KeinRechtError: aus ``pruefe_recht``.
        FreigabeUngueltigError: wenn das Ziel kein anderer aktiver Benutzer des Haushalts ist.
    """
    pruefe_recht(session, person, akte_id, "eigentuemer")
    _pruefe_ziel(session, person, benutzer_id)
    vorhanden = session.get(AkteFreigabe, (akte_id, benutzer_id))
    if vorhanden is None:
        session.add(AkteFreigabe(akte_id=akte_id, benutzer_id=benutzer_id, stufe=stufe))
    elif vorhanden.stufe != stufe:
        vorhanden.stufe = stufe
    session.flush()


def entziehe(
    session: Session, *, person: Person, akte_id: uuid.UUID, benutzer_id: uuid.UUID
) -> bool:
    """Freigabe entziehen; ``False``, wenn es keine gab.

    Raises:
        AkteUnbekanntError, KeinRechtError: aus ``pruefe_recht``.
    """
    pruefe_recht(session, person, akte_id, "eigentuemer")
    geloescht = session.execute(
        delete(AkteFreigabe)
        .where(AkteFreigabe.akte_id == akte_id, AkteFreigabe.benutzer_id == benutzer_id)
        .returning(AkteFreigabe.benutzer_id)
    ).first()
    return geloescht is not None


def uebertrage(
    session: Session,
    *,
    person: Person,
    akte_id: uuid.UUID,
    an: uuid.UUID,
    eigene_stufe: EigeneStufe,
) -> None:
    """Akte an einen anderen Benutzer übertragen (E-54).

    Eine Freigabe an den neuen Eigentümer entfällt, er braucht sie nicht mehr. Der bisherige
    Eigentümer behält nach Wahl eine Freigabe zum Lesen oder Bearbeiten oder keine.

    Raises:
        AkteUnbekanntError, KeinRechtError: aus ``pruefe_recht``.
        FreigabeUngueltigError: wenn ``an`` kein anderer aktiver Benutzer des Haushalts ist.
    """
    pruefe_recht(session, person, akte_id, "eigentuemer")
    _pruefe_ziel(session, person, an)
    session.flush()
    session.execute(
        delete(AkteFreigabe).where(AkteFreigabe.akte_id == akte_id, AkteFreigabe.benutzer_id == an)
    )
    session.execute(update(Akte).where(Akte.id == akte_id).values(eigentuemer_id=an))
    if eigene_stufe != "keine":
        session.add(
            AkteFreigabe(akte_id=akte_id, benutzer_id=person.benutzer_id, stufe=eigene_stufe)
        )
    session.flush()
    session.expire_all()
