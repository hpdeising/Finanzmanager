# SPDX-License-Identifier: AGPL-3.0-or-later
"""Geprüfte Ergebnisse des Auslesens (Fachkonzept 4.5, 11.1; E-67).

Ein Ergebnis gehört zu einem Dokument der Akte und einer Person; nur sie sieht es. Es ist mit dem
DEK verschlüsselt (E-62) und bleibt, bis sie die Prüfung abschließt oder verwirft. Gespeichert
sind die geprüften Werte mit ihren Fundstellen, weder der Text des Dokuments noch die rohe Antwort.
"""

import uuid
from dataclasses import dataclass, field
from datetime import datetime
from typing import Final

from pydantic import BaseModel, ConfigDict, ValidationError
from sqlalchemy import ColumnElement, delete, select
from sqlalchemy.orm import Session

from app.kern.sicherheit import Person, Schluesselbund, jetzt
from app.kern.sicherheit.entfernen import REGISTER as ENTFERNREGISTER
from app.kern.texte import lies_text, verschluessele_text
from app.module.verbindlichkeiten.auslesen.antwort import Auslesung, Beleg
from app.module.verbindlichkeiten.db import AuslesungZeile
from app.module.verbindlichkeiten.db.modelle import AUSLESUNG_ERGEBNIS
from app.module.verbindlichkeiten.db.texte import AUSLESUNG

_SPALTE: Final = "ergebnis"
_UEBERHANG: Final = 28


class AuslesungUnbekanntError(LookupError):
    """Das Ergebnis gibt es nicht, oder es gehört nicht zu dieser Akte und Person."""


class ErgebnisZuGrossError(ValueError):
    """Das Ergebnis ist größer, als die Datenbank erlaubt."""


class Ergebnis(BaseModel):
    """Inhalt einer Zeile: die Werte und je Wert die Prüfung seiner Fundstelle."""

    model_config = ConfigDict(frozen=True)

    auslesung: Auslesung
    belege: list[Beleg]


@dataclass(frozen=True, slots=True)
class Gespeichert:
    """Eine Zeile; ``ergebnis`` ist ``None``, wenn es sich nicht öffnen lässt."""

    id: uuid.UUID
    dokument_id: uuid.UUID
    angelegt_am: datetime
    ergebnis: Ergebnis | None = field(repr=False)


def _eigene(person: Person, akte_id: uuid.UUID) -> tuple[ColumnElement[bool], ...]:
    return (
        AuslesungZeile.haushalt_id == person.haushalt_id,
        AuslesungZeile.akte_id == akte_id,
        AuslesungZeile.benutzer_id == person.benutzer_id,
    )


def speichere(
    session: Session,
    person: Person,
    bund: Schluesselbund,
    *,
    akte_id: uuid.UUID,
    dokument_id: uuid.UUID,
    ergebnis: Ergebnis,
) -> uuid.UUID:
    """Ergebnis speichern; ein älteres eigenes zum selben Dokument ersetzt es.

    Raises:
        ErgebnisZuGrossError: wenn es zu groß ist.
    """
    text = ergebnis.model_dump_json()
    if len(text.encode()) + _UEBERHANG > AUSLESUNG_ERGEBNIS:
        raise ErgebnisZuGrossError
    session.execute(
        delete(AuslesungZeile).where(
            *_eigene(person, akte_id), AuslesungZeile.dokument_id == dokument_id
        )
    )
    auslesung_id = uuid.uuid4()
    session.add(
        AuslesungZeile(
            id=auslesung_id,
            haushalt_id=person.haushalt_id,
            akte_id=akte_id,
            dokument_id=dokument_id,
            benutzer_id=person.benutzer_id,
            ergebnis=verschluessele_text(
                bund.dek, AUSLESUNG, _SPALTE, auslesung_id, bund.version, text
            ),
            schluesselversion=bund.version,
            angelegt_am=jetzt(),
        )
    )
    session.flush()
    return auslesung_id


def offene(session: Session, person: Person, akte_id: uuid.UUID) -> list[AuslesungZeile]:
    """Eigene Ergebnisse der Akte, das jüngste zuerst; das Recht prüft der Aufrufer."""
    return list(
        session.scalars(
            select(AuslesungZeile)
            .where(*_eigene(person, akte_id))
            .order_by(AuslesungZeile.angelegt_am.desc(), AuslesungZeile.id)
        )
    )


def lies(
    session: Session,
    person: Person,
    bund: Schluesselbund,
    akte_id: uuid.UUID,
    auslesung_id: uuid.UUID,
    *,
    sperren: bool = False,
) -> Gespeichert:
    """Eigenes Ergebnis; ``sperren`` hält es bis zum Ende der Transaktion.

    Raises:
        AuslesungUnbekanntError: wenn es das für diese Person nicht gibt.
    """
    abfrage = select(AuslesungZeile).where(
        *_eigene(person, akte_id), AuslesungZeile.id == auslesung_id
    )
    zeile = session.scalars(abfrage.with_for_update() if sperren else abfrage).one_or_none()
    if zeile is None:
        raise AuslesungUnbekanntError(str(auslesung_id))
    text = lies_text(bund, AUSLESUNG, _SPALTE, zeile.id, zeile.schluesselversion, zeile.ergebnis)
    ergebnis = None
    if isinstance(text, str):
        try:
            ergebnis = Ergebnis.model_validate_json(text)
        except ValidationError:
            ergebnis = None
    return Gespeichert(zeile.id, zeile.dokument_id, zeile.angelegt_am, ergebnis)


def loesche(session: Session, auslesung_id: uuid.UUID) -> None:
    session.execute(delete(AuslesungZeile).where(AuslesungZeile.id == auslesung_id))


def loesche_alle_der_person(session: Session, benutzer_id: uuid.UUID) -> None:
    """Alle Ergebnisse einer Person löschen, wenn sie entfernt wird (E-52, E-67)."""
    session.execute(delete(AuslesungZeile).where(AuslesungZeile.benutzer_id == benutzer_id))


ENTFERNREGISTER.melde_an("verbindlichkeiten.auslesung", loesche_alle_der_person)
