# SPDX-License-Identifier: AGPL-3.0-or-later
"""Regelmäßige Einnahmen und Ausgaben einer Person (Fachkonzept Kap. 4.5, 11.1; E-69).

Ein Posten gehört dem, der ihn anlegt; nur er sieht und ändert ihn, in jeder Betriebsart. Alle
Funktionen schreiben ohne Commit. Keine Meldung nennt Bezeichnung oder Betrag.
"""

import uuid
from dataclasses import dataclass
from datetime import date
from decimal import Decimal

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.kern.geld import speicherbar
from app.kern.rhythmus import Rhythmus
from app.kern.sicherheit import Person, Schluesselbund
from app.kern.texte import NICHT_LESBAR, lies_texte, setze_texte
from app.module.liquiditaet.db import (
    BEZEICHNUNG_LAENGE,
    Liquiditaetsposten,
    Postenrichtung,
)
from app.module.liquiditaet.db.texte import POSTEN


class PostenUngueltigError(ValueError):
    """Eine Angabe eines Postens ist ungültig; die Meldung nennt keinen Wert."""


class PostenUnbekanntError(LookupError):
    """Den Posten gibt es nicht, oder er gehört einer anderen Person."""


@dataclass(frozen=True, slots=True)
class Postenangaben:
    """Angaben zu einem Posten (Kap. 4.5).

    Raises:
        PostenUngueltigError: bei einer ungültigen Angabe.
    """

    bezeichnung: str
    richtung: Postenrichtung
    betrag: Decimal
    rhythmus: Rhythmus
    beginn: date
    ende: date | None = None

    def __post_init__(self) -> None:
        if not 1 <= len(self.bezeichnung.strip()) <= BEZEICHNUNG_LAENGE:
            msg = f"Die Bezeichnung hat 1 bis {BEZEICHNUNG_LAENGE} Zeichen."
            raise PostenUngueltigError(msg)
        pruefe_zahlung(self.betrag, self.rhythmus, self.beginn, self.ende)


def pruefe_zahlung(betrag: Decimal, rhythmus: Rhythmus, beginn: date, ende: date | None) -> None:
    """Betrag und Zeitraum prüfen, auch für „Was wäre, wenn“, das nichts speichert.

    Raises:
        PostenUngueltigError: bei einer ungültigen Angabe.
    """
    pruefe_betrag(betrag)
    if betrag <= 0:
        msg = "Der Betrag ist größer als null. Ob er abgeht, sagt die Richtung."
        raise PostenUngueltigError(msg)
    if rhythmus is Rhythmus.EINMALIG and ende is not None:
        msg = "Eine einmalige Zahlung hat kein Ende."
        raise PostenUngueltigError(msg)
    if ende is not None and ende < beginn:
        msg = "Das Ende liegt vor dem Beginn."
        raise PostenUngueltigError(msg)


def pruefe_betrag(betrag: Decimal) -> None:
    try:
        speicherbar(betrag)
    except (TypeError, ValueError):
        msg = "Ein Betrag hat höchstens 15 Stellen vor und vier nach dem Komma."
        raise PostenUngueltigError(msg) from None


@dataclass(frozen=True, slots=True)
class Postendaten:
    id: uuid.UUID
    bezeichnung: str | None
    nicht_lesbar: bool
    richtung: Postenrichtung
    betrag: Decimal
    rhythmus: Rhythmus
    beginn: date
    ende: date | None


def posten(session: Session, *, person: Person, bund: Schluesselbund) -> list[Postendaten]:
    """Eigene Posten: Einnahmen zuerst, dann nach Beginn."""
    zeilen = session.scalars(
        select(Liquiditaetsposten)
        .where(
            Liquiditaetsposten.haushalt_id == person.haushalt_id,
            Liquiditaetsposten.eigentuemer_id == person.benutzer_id,
        )
        .order_by(
            Liquiditaetsposten.richtung.desc(), Liquiditaetsposten.beginn, Liquiditaetsposten.id
        )
    )
    return [_daten(zeile, bund) for zeile in zeilen]


def _daten(zeile: Liquiditaetsposten, bund: Schluesselbund) -> Postendaten:
    text = lies_texte(bund, POSTEN, zeile)["bezeichnung"]
    return Postendaten(
        id=zeile.id,
        bezeichnung=None if text is NICHT_LESBAR else text,
        nicht_lesbar=text is NICHT_LESBAR,
        richtung=Postenrichtung(zeile.richtung),
        betrag=zeile.betrag,
        rhythmus=Rhythmus(zeile.rhythmus),
        beginn=zeile.beginn,
        ende=zeile.ende,
    )


def _schreibe(zeile: Liquiditaetsposten, bund: Schluesselbund, angaben: Postenangaben) -> None:
    zeile.richtung = angaben.richtung.value
    zeile.betrag = angaben.betrag
    zeile.rhythmus = angaben.rhythmus.value
    zeile.beginn = angaben.beginn
    zeile.ende = angaben.ende
    setze_texte(bund, POSTEN, zeile, {"bezeichnung": angaben.bezeichnung.strip()})


def lege_posten_an(
    session: Session, *, person: Person, bund: Schluesselbund, angaben: Postenangaben
) -> uuid.UUID:
    zeile = Liquiditaetsposten(
        id=uuid.uuid4(),  # steht in den Zusatzdaten der Bezeichnung
        haushalt_id=person.haushalt_id,
        eigentuemer_id=person.benutzer_id,
    )
    _schreibe(zeile, bund, angaben)
    session.add(zeile)
    session.flush()
    return zeile.id


def _eigener(session: Session, person: Person, posten_id: uuid.UUID) -> Liquiditaetsposten:
    zeile = session.scalar(
        select(Liquiditaetsposten)
        .where(
            Liquiditaetsposten.id == posten_id,
            Liquiditaetsposten.haushalt_id == person.haushalt_id,
            Liquiditaetsposten.eigentuemer_id == person.benutzer_id,
        )
        .with_for_update()
    )
    if zeile is None:
        raise PostenUnbekanntError(str(posten_id))
    return zeile


def aendere_posten(
    session: Session,
    *,
    person: Person,
    bund: Schluesselbund,
    posten_id: uuid.UUID,
    angaben: Postenangaben,
) -> None:
    """Alle Angaben eines eigenen Postens ersetzen.

    Raises:
        PostenUnbekanntError: wenn er der Person nicht gehört.
    """
    _schreibe(_eigener(session, person, posten_id), bund, angaben)
    session.flush()


def loesche_posten(session: Session, *, person: Person, posten_id: uuid.UUID) -> None:
    """Einen eigenen Posten löschen.

    Raises:
        PostenUnbekanntError: wenn er der Person nicht gehört.
    """
    session.delete(_eigener(session, person, posten_id))
    session.flush()
