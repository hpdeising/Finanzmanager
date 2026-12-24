# SPDX-License-Identifier: AGPL-3.0-or-later
"""Freigaben und Übertragung einer Akte (Fachkonzept 11.1, Rechte; E-54).

Nur der Eigentümer gibt frei, ändert die Stufe einer Freigabe, entzieht sie und überträgt die
Akte. Freigegeben und übertragen wird nur an aktive Benutzer des Haushalts, nie an den
Eigentümer selbst. Beim Übertragen wählt der bisherige Eigentümer seine eigene Stufe danach:
keine, lesen oder bearbeiten.

Akten einer entfernten Person bleiben bei ihr und sind für niemanden sichtbar, außer über
bestehende Freigaben; ein Verwalter kann sie ausdrücklich übertragen (E-54, P-23). Dafür sieht
er je entfernter Person nur die Zahl ihrer Akten, nicht die Akten selbst. Die Übertragung steht
über den Trigger an ``akte`` im Audit-Log.

Alle Funktionen committen nicht.
"""

import uuid
from dataclasses import dataclass
from typing import Literal

from sqlalchemy import delete, func, select, update
from sqlalchemy.orm import Session

from app.kern.sicherheit import Benutzer, Person
from app.module.verbindlichkeiten.akten.rechte import KeinRechtError, pruefe_recht
from app.module.verbindlichkeiten.db import Akte, AkteFreigabe

Freigabestufe = Literal["lesen", "bearbeiten"]
EigeneStufe = Literal["keine", "lesen", "bearbeiten"]


class FreigabeUngueltigError(ValueError):
    """Ziel einer Freigabe oder Übertragung ist kein anderer aktiver Benutzer des Haushalts."""


@dataclass(frozen=True, slots=True)
class AktenEntfernter:
    """Wie viele Akten noch einer entfernten Person gehören (P-23)."""

    benutzer_id: uuid.UUID
    anmeldename: str
    anzahl: int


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
    Eigentümer behält nach Wahl eine Freigabe zum Lesen oder Bearbeiten oder keine. Ob andere
    die Akte mit einem Sprachmodell besprechen dürfen, entscheidet der neue Eigentümer neu (E-66).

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
    session.execute(
        update(Akte).where(Akte.id == akte_id).values(eigentuemer_id=an, sprachmodell_andere=False)
    )
    if eigene_stufe != "keine":
        session.add(
            AkteFreigabe(akte_id=akte_id, benutzer_id=person.benutzer_id, stufe=eigene_stufe)
        )
    session.flush()
    session.expire_all()


def erlaube_sprachmodell(
    session: Session, *, person: Person, akte_id: uuid.UUID, andere: bool
) -> None:
    """„Andere dürfen diese Akte mit einem Sprachmodell besprechen“ setzen oder zurücknehmen
    (E-66). Gilt für den Chat und den MCP-Server; Rechte in der Oberfläche ändern sich nicht.

    Raises:
        AkteUnbekanntError, KeinRechtError: aus ``pruefe_recht``; nur der Eigentümer darf es.
    """
    pruefe_recht(session, person, akte_id, "eigentuemer")
    session.execute(
        update(Akte)
        .where(Akte.id == akte_id, Akte.sprachmodell_andere.is_distinct_from(andere))
        .values(sprachmodell_andere=andere)
    )
    session.expire_all()


def _pruefe_verwalter(person: Person) -> None:
    if not person.verwalter:
        msg = "Akten einer entfernten Person überträgt nur ein Verwalter."
        raise KeinRechtError(msg)


def akten_entfernter(session: Session, *, person: Person) -> list[AktenEntfernter]:
    """Entfernte Personen des Haushalts mit der Zahl ihrer Akten; nur für Verwalter (P-23).

    Raises:
        KeinRechtError: wenn ``person`` kein Verwalter ist.
    """
    _pruefe_verwalter(person)
    zeilen = session.execute(
        select(Benutzer.id, Benutzer.anmeldename, func.count(Akte.id))
        .join(Akte, Akte.eigentuemer_id == Benutzer.id)
        .where(Benutzer.haushalt_id == person.haushalt_id, Benutzer.deaktiviert_am.is_not(None))
        .group_by(Benutzer.id, Benutzer.anmeldename)
        .order_by(Benutzer.anmeldename, Benutzer.id)
    ).all()
    return [AktenEntfernter(b, name, anzahl) for b, name, anzahl in zeilen]


def uebertrage_akten_entfernter(
    session: Session, *, person: Person, von: uuid.UUID, an: uuid.UUID
) -> int:
    """Alle Akten der entfernten Person ``von`` an den aktiven Benutzer ``an`` übertragen
    (E-54, P-23). Gibt die Zahl der Akten.

    Bestehende Freigaben bleiben; eine Freigabe an ``an`` entfällt, er braucht sie nicht mehr.
    ``an`` darf der Verwalter selbst sein.

    Raises:
        KeinRechtError: wenn ``person`` kein Verwalter ist.
        FreigabeUngueltigError: wenn ``von`` keine entfernte Person des Haushalts oder ``an``
            kein aktiver Benutzer des Haushalts ist.
    """
    _pruefe_verwalter(person)
    alt = session.get(Benutzer, von)
    if alt is None or alt.haushalt_id != person.haushalt_id or alt.deaktiviert_am is None:
        msg = "Eine entfernte Person mit dieser ID gibt es im Haushalt nicht."
        raise FreigabeUngueltigError(msg)
    neu = session.get(Benutzer, an)
    if neu is None or neu.haushalt_id != person.haushalt_id or neu.deaktiviert_am is not None:
        msg = "Diesen Benutzer gibt es im Haushalt nicht."
        raise FreigabeUngueltigError(msg)
    akten = select(Akte.id).where(
        Akte.haushalt_id == person.haushalt_id, Akte.eigentuemer_id == von
    )
    session.execute(
        delete(AkteFreigabe).where(AkteFreigabe.akte_id.in_(akten), AkteFreigabe.benutzer_id == an)
    )
    uebertragen = session.execute(
        update(Akte)
        .where(Akte.haushalt_id == person.haushalt_id, Akte.eigentuemer_id == von)
        .values(eigentuemer_id=an, sprachmodell_andere=False)
        .returning(Akte.id)
    ).all()
    session.flush()
    session.expire_all()
    return len(uebertragen)
