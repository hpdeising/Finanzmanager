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
from typing import Any, Final, Literal

from sqlalchemy import ColumnElement, String, and_, case, cast, exists, literal, or_, select, true
from sqlalchemy.orm import QueryableAttribute, Session

from app.kern.sicherheit import Benutzer, Person
from app.module.verbindlichkeiten.akten.fehler import (
    AkteUnbekanntError,
    GlaeubigerUnbekanntError,
    VertreterUnbekanntError,
)
from app.module.verbindlichkeiten.db import (
    Akte,
    AkteAktenzeichen,
    AkteFreigabe,
    EreignisZeile,
    Glaeubiger,
    Vertreter,
)
from app.module.verbindlichkeiten.domain import Ereignistyp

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


def _erlaubt(person: Person) -> ColumnElement[bool]:
    """Handelt ein Sprachmodell für die Person, gibt es für es nur ihre eigenen Akten und die,
    deren Eigentümer es erlaubt (``sprachmodell_andere``), in jeder Betriebsart (E-66)."""
    if not person.sprachmodell:
        return true()
    return or_(Akte.eigentuemer_id == person.benutzer_id, Akte.sprachmodell_andere)


def sichtbar(person: Person) -> ColumnElement[bool]:
    """Bedingung für ``Akte``: im Haushalt der Person und mit einer Stufe; für ein Sprachmodell
    dazu nur mit Erlaubnis des Eigentümers (E-66)."""
    bedingungen: list[ColumnElement[bool]] = [
        Akte.eigentuemer_id == person.benutzer_id,
        exists().where(
            AkteFreigabe.akte_id == Akte.id, AkteFreigabe.benutzer_id == person.benutzer_id
        ),
    ]
    if not person.getrennt:
        bedingungen.append(_eigentuemer_aktiv())
    return and_(Akte.haushalt_id == person.haushalt_id, or_(*bedingungen), _erlaubt(person))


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


# Meldung, wenn jemand einen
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


def eintrag_sichtbar(person: Person, eigentuemer: QueryableAttribute[Any]) -> ColumnElement[bool]:
    """Bedingung für einen Eintrag am Gläubiger: Die Person sieht ihn (Kap. 11.1; E-54, E-57).

    Ein Eintrag am Gläubiger gehört dem, der ihn anlegt; in ``haushalt_getrennt`` sieht nur er
    ihn. Sonst sieht ihn jeder im Haushalt, der den Gläubiger sieht, solange der Eigentümer
    aktiv ist; Einträge einer entfernten Person werden behandelt wie ihre Akten. Den Gläubiger
    prüft der Aufrufer (``pruefe_glaeubiger``). Annahme bis zur Entscheidung, wie beim
    Gläubiger (``glaeubiger_bearbeitbar``): Wer einen Eintrag sieht, darf ihn auch ändern und
    löschen. ``eigentuemer`` ist die Spalte des Eigentümers, am Ereignis oder am Dokument.
    """
    bedingungen: list[ColumnElement[bool]] = [eigentuemer == person.benutzer_id]
    if not person.getrennt:
        bedingungen.append(
            exists().where(Benutzer.id == eigentuemer, Benutzer.deaktiviert_am.is_(None))
        )
    return or_(*bedingungen)


def _vertreter_angelegt_von_aktiv() -> ColumnElement[bool]:
    return exists().where(Benutzer.id == Vertreter.angelegt_von, Benutzer.deaktiviert_am.is_(None))


def vertreter_der_akte() -> ColumnElement[bool]:
    """Bedingung für ``Vertreter`` und ``Akte``: Die Akte nennt den Vertreter (E-59).

    Sie nennt ihn mit einem Aktenzeichen der Stelle ``vertreter`` oder in einem Ereignis
    ``vertreterwechsel``.
    """
    return or_(
        exists().where(
            AkteAktenzeichen.akte_id == Akte.id, AkteAktenzeichen.vertreter_id == Vertreter.id
        ),
        exists().where(
            EreignisZeile.akte_id == Akte.id,
            EreignisZeile.typ == Ereignistyp.VERTRETERWECHSEL.value,
            EreignisZeile.details["vertreter"].astext == cast(Vertreter.id, String),
        ),
    )


def vertreter_sichtbar(person: Person) -> ColumnElement[bool]:
    """Bedingung für ``Vertreter``: sichtbar wie ein Gläubiger (Kap. 4.5, 11.1; E-59).

    Einen Vertreter sieht, wer ihn angelegt hat; außerhalb von ``haushalt_getrennt`` jeder im
    Haushalt, solange der Benutzer aktiv ist, der ihn angelegt hat; sonst nur, wer eine Akte
    sieht, die ihn nennt (``vertreter_der_akte``).
    """
    bedingungen: list[ColumnElement[bool]] = [
        Vertreter.angelegt_von == person.benutzer_id,
        exists().where(vertreter_der_akte(), sichtbar(person)),
    ]
    if not person.getrennt:
        bedingungen.append(_vertreter_angelegt_von_aktiv())
    return and_(Vertreter.haushalt_id == person.haushalt_id, or_(*bedingungen))


def vertreter_bearbeitbar(person: Person) -> ColumnElement[bool]:
    """Bedingung für ``Vertreter``: Die Person darf seine Angaben ändern (M9b, E-59).

    Wie beim Gläubiger (``glaeubiger_bearbeitbar``, Annahme bis zur Entscheidung): wer ihn
    angelegt hat, und außerhalb von ``haushalt_getrennt`` jeder, solange dieser Benutzer aktiv
    ist. Wer ihn nur über eine Akte sieht, liest ihn nur.
    """
    bedingungen: list[ColumnElement[bool]] = [Vertreter.angelegt_von == person.benutzer_id]
    if not person.getrennt:
        bedingungen.append(_vertreter_angelegt_von_aktiv())
    return and_(Vertreter.haushalt_id == person.haushalt_id, or_(*bedingungen))


# Meldung, wenn jemand einen
# Vertreter ändern will, den er nur sieht.
VERTRETER_NUR_LESEN: Final = "Diesen Vertreter kann nur ändern, wer ihn angelegt hat."


def pruefe_vertreter(
    session: Session, person: Person, vertreter_id: uuid.UUID, *, aendern: bool = False
) -> bool:
    """Ob die Person den Vertreter ändern darf; er muss für sie sichtbar sein.

    Raises:
        VertreterUnbekanntError: wenn sie ihn nicht sieht (404, wie ein nicht vorhandener).
        KeinRechtError: wenn ``aendern`` verlangt ist und sie ihn nur sieht.
    """
    bearbeitbar = session.execute(
        select(vertreter_bearbeitbar(person)).where(
            Vertreter.id == vertreter_id, vertreter_sichtbar(person)
        )
    ).scalar_one_or_none()
    if bearbeitbar is None:
        raise VertreterUnbekanntError(str(vertreter_id))
    if aendern and not bearbeitbar:
        raise KeinRechtError(VERTRETER_NUR_LESEN)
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
