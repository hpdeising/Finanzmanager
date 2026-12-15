# SPDX-License-Identifier: AGPL-3.0-or-later
"""Was eine Person an einer Akte darf (Fachkonzept 11.1, Rechte; E-53, E-54).

Stufen, aufsteigend:

- ``lesen``: Akte, Berechnung, Fristen, Verjährung, Ereignisse und Dokumente ansehen,
  Dokumente herunterladen, Schreiben als Entwurf erzeugen, ohne sie abzulegen.
- ``bearbeiten``: zusätzlich Ereignisse, Zahlungen, Bestandteile und Dokumente erfassen und
  entfernen, Schreiben ablegen, Zahlungen aus dem Import zuordnen.
- ``eigentuemer``: zusätzlich freigeben, Freigaben entziehen, übertragen, löschen (E-45) und
  als irrtümlich angelegt schließen (E-46).

Wer welche Stufe hat:

- Der Eigentümer hat ``eigentuemer``, in jeder Betriebsart.
- In ``einzel`` und ``haushalt_gemeinsam`` haben alle anderen ``bearbeiten``, solange der
  Eigentümer aktiv ist.
- Sonst gilt die Freigabe: In ``haushalt_getrennt`` und bei Akten einer entfernten Person
  sieht eine Akte nur, wer sie freigegeben bekam (P-23).

Wer keine Stufe hat, sieht die Akte nicht; sie antwortet wie eine nicht vorhandene (404).
"""

import uuid
from typing import Final, Literal

from sqlalchemy import ColumnElement, and_, case, exists, literal, or_, select
from sqlalchemy.orm import Session

from app.kern.sicherheit import Benutzer, Person
from app.module.verbindlichkeiten.akten.fehler import AkteUnbekanntError, GlaeubigerUnbekanntError
from app.module.verbindlichkeiten.db import Akte, AkteFreigabe, Glaeubiger

Stufe = Literal["lesen", "bearbeiten", "eigentuemer"]
_RANG: Final[dict[str, int]] = {"lesen": 1, "bearbeiten": 2, "eigentuemer": 3}


class KeinRechtError(Exception):
    """Die Person sieht die Akte, ihre Stufe reicht für die Aktion aber nicht (403)."""


def _eigentuemer_aktiv() -> ColumnElement[bool]:
    return exists().where(Benutzer.id == Akte.eigentuemer_id, Benutzer.deaktiviert_am.is_(None))


def _freigabe(person: Person) -> ColumnElement[str]:
    return (
        select(AkteFreigabe.stufe)
        .where(AkteFreigabe.akte_id == Akte.id, AkteFreigabe.benutzer_id == person.benutzer_id)
        .scalar_subquery()
    )


def stufe_ausdruck(person: Person) -> ColumnElement[str | None]:
    """Stufe der Person an ``Akte`` als SQL-Ausdruck; ``NULL``, wenn sie sie nicht sieht."""
    faelle: list[tuple[ColumnElement[bool], ColumnElement[str]]] = [
        (Akte.eigentuemer_id == person.benutzer_id, literal("eigentuemer"))
    ]
    if not person.getrennt:
        faelle.append((_eigentuemer_aktiv(), literal("bearbeiten")))
    return case(*faelle, else_=_freigabe(person))


def sichtbar(person: Person) -> ColumnElement[bool]:
    """Bedingung für ``Akte``: im Haushalt der Person und mit einer Stufe."""
    bedingungen: list[ColumnElement[bool]] = [
        Akte.eigentuemer_id == person.benutzer_id,
        exists().where(
            AkteFreigabe.akte_id == Akte.id, AkteFreigabe.benutzer_id == person.benutzer_id
        ),
    ]
    if not person.getrennt:
        bedingungen.append(_eigentuemer_aktiv())
    return and_(Akte.haushalt_id == person.haushalt_id, or_(*bedingungen))


def glaeubiger_sichtbar(person: Person) -> ColumnElement[bool]:
    """Bedingung für ``Glaeubiger`` (Kap. 11.1, Rechte; Entscheidung vom 14.12.2026, E-54).

    Einen Gläubiger sieht, wer ihn angelegt hat; außerhalb von ``haushalt_getrennt`` jeder im
    Haushalt, solange der Benutzer aktiv ist, der ihn angelegt hat; sonst nur, wer eine Akte
    mit ihm sieht. Gläubiger einer entfernten Person werden so behandelt wie ihre Akten.
    """
    bedingungen: list[ColumnElement[bool]] = [
        Glaeubiger.angelegt_von == person.benutzer_id,
        exists().where(Akte.glaeubiger_id == Glaeubiger.id, sichtbar(person)),
    ]
    if not person.getrennt:
        bedingungen.append(
            exists().where(
                Benutzer.id == Glaeubiger.angelegt_von, Benutzer.deaktiviert_am.is_(None)
            )
        )
    return and_(Glaeubiger.haushalt_id == person.haushalt_id, or_(*bedingungen))


def glaeubiger_bearbeitbar(person: Person) -> ColumnElement[bool]:
    """Bedingung für ``Glaeubiger``: Die Person darf seine Angaben ändern (M9b, E-57).

    Das Fachkonzept regelt nur, wer einen Gläubiger sieht. Annahme bis zur Entscheidung: Ändern
    darf, wer ihn angelegt hat, und außerhalb von ``haushalt_getrennt`` jeder im Haushalt,
    solange der Benutzer aktiv ist, der ihn angelegt hat. Wer ihn nur über eine Akte sieht,
    liest ihn nur.
    """
    bedingungen: list[ColumnElement[bool]] = [Glaeubiger.angelegt_von == person.benutzer_id]
    if not person.getrennt:
        bedingungen.append(
            exists().where(
                Benutzer.id == Glaeubiger.angelegt_von, Benutzer.deaktiviert_am.is_(None)
            )
        )
    return and_(Glaeubiger.haushalt_id == person.haushalt_id, or_(*bedingungen))


# Vorschlag für den Wortlaut, den Henry entscheidet (M9b): Meldung, wenn jemand einen
# Gläubiger ändern will, den er nur sieht.
GLAEUBIGER_NUR_LESEN: Final = "Diesen Gläubiger kann nur ändern, wer ihn angelegt hat."


def pruefe_glaeubiger(
    session: Session, person: Person, glaeubiger_id: uuid.UUID, *, aendern: bool = False
) -> bool:
    """Ob die Person den Gläubiger ändern darf; er muss für sie sichtbar sein.

    Raises:
        GlaeubigerUnbekanntError: wenn sie ihn nicht sieht (404, wie ein nicht vorhandener).
        KeinRechtError: wenn ``aendern`` verlangt ist und sie ihn nur sieht.
    """
    bearbeitbar = session.execute(
        select(glaeubiger_bearbeitbar(person)).where(
            Glaeubiger.id == glaeubiger_id, glaeubiger_sichtbar(person)
        )
    ).scalar_one_or_none()
    if bearbeitbar is None:
        raise GlaeubigerUnbekanntError(str(glaeubiger_id))
    if aendern and not bearbeitbar:
        raise KeinRechtError(GLAEUBIGER_NUR_LESEN)
    return bearbeitbar


def stufe(session: Session, person: Person, akte_id: uuid.UUID) -> Stufe | None:
    """Stufe der Person an der Akte; ``None``, wenn sie sie nicht sieht oder es sie nicht gibt."""
    gefunden = session.execute(
        select(stufe_ausdruck(person)).where(Akte.id == akte_id, sichtbar(person))
    ).scalar_one_or_none()
    return _als_stufe(gefunden)


def stufen(session: Session, person: Person) -> dict[uuid.UUID, Stufe]:
    """Stufe der Person an jeder Akte, die sie sieht."""
    zeilen = session.execute(select(Akte.id, stufe_ausdruck(person)).where(sichtbar(person)))
    return {akte_id: s for akte_id, wert in zeilen if (s := _als_stufe(wert)) is not None}


def reicht(vorhanden: Stufe, mindestens: Stufe) -> bool:
    return _RANG[vorhanden] >= _RANG[mindestens]


def pruefe_recht(session: Session, person: Person, akte_id: uuid.UUID, mindestens: Stufe) -> Stufe:
    """Stufe der Person, wenn sie für die Aktion reicht.

    Raises:
        AkteUnbekanntError: wenn die Person die Akte nicht sieht, wie bei einer fehlenden.
        KeinRechtError: wenn sie die Akte sieht, ihre Stufe aber nicht reicht.
    """
    vorhanden = stufe(session, person, akte_id)
    if vorhanden is None:
        raise AkteUnbekanntError(str(akte_id))
    if not reicht(vorhanden, mindestens):
        msg = _MELDUNG[mindestens]
        raise KeinRechtError(msg)
    return vorhanden


_MELDUNG: Final[dict[str, str]] = {
    "lesen": "Für diese Akte fehlt das Recht zu lesen.",
    "bearbeiten": "Diese Akte ist nur zum Lesen freigegeben.",
    "eigentuemer": "Das darf nur, wem die Akte gehört.",
}


def _als_stufe(wert: str | None) -> Stufe | None:
    if wert == "lesen":
        return "lesen"
    if wert == "bearbeiten":
        return "bearbeiten"
    if wert == "eigentuemer":
        return "eigentuemer"
    return None
