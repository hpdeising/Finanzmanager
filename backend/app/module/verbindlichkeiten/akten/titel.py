# SPDX-License-Identifier: AGPL-3.0-or-later
"""Titel einer Akte (Fachkonzept Kap. 4.5, E-59).

Eine Akte hat beliebig viele Titel, in der Reihenfolge der Erfassung. Ein Titel ist eine Angabe
des Nutzers: Art, ausstellende Stelle, Land, Aktenzeichen, Tag des Erlasses und ob er vorliegt
oder der Gläubiger ihn nur behauptet. Zustellung und Rechtskraft bleiben Ereignisse und
verweisen optional auf ihren Titel; einen Titel, auf den ein Ereignis verweist, löscht nur, wer
zuerst den Verweis entfernt.

Stelle und Aktenzeichen sind optional (E-65): Fehlen sie, zeigt die Akte „fehlt“; die
Rechtswirkung kommt allein aus Art und Ereignissen.

Wie die Aktenzeichen nimmt auch eine als irrtümlich angelegt geschlossene Akte Titel an; E-46
sperrt nur Ereignisse, Zahlungen und Bestandteile. Meldungen nennen nie einen Wert (CLAUDE.md,
Sicherheit).
"""

import uuid
from collections.abc import Iterable
from dataclasses import dataclass
from datetime import date

from sqlalchemy import exists, select
from sqlalchemy.orm import Session

from app.kern.stammdaten import LAENDER
from app.module.verbindlichkeiten.akten.fehler import (
    AkteUnbekanntError,
    TitelUnbekanntError,
    TitelVerwendetError,
)
from app.module.verbindlichkeiten.akten.glaeubiger import bereinigte_zeile
from app.module.verbindlichkeiten.db import Akte, EreignisZeile, TitelZeile
from app.module.verbindlichkeiten.domain import EingabeUngueltigError, Nachweis, Titelart


@dataclass(frozen=True, slots=True)
class Titelangaben:
    """Was der Nutzer zu einem Titel angibt; nur Art und Nachweis sind Pflicht (E-65)."""

    art: Titelart
    stelle: str | None
    aktenzeichen: str | None
    nachweis: Nachweis
    land: str | None = None
    erlassen_am: date | None = None


@dataclass(frozen=True, slots=True)
class Titel:
    """Ein erfasster Titel der Akte."""

    id: uuid.UUID
    art: Titelart
    stelle: str | None
    land: str | None
    aktenzeichen: str | None
    erlassen_am: date | None
    nachweis: Nachweis


def titel_der_akten(
    session: Session, akte_ids: Iterable[uuid.UUID]
) -> dict[uuid.UUID, tuple[Titel, ...]]:
    """Die Titel je Akte in der Reihenfolge der Erfassung; Akten ohne fehlen."""
    ergebnis: dict[uuid.UUID, list[Titel]] = {}
    zeilen = session.scalars(
        select(TitelZeile)
        .where(TitelZeile.akte_id.in_(list(akte_ids)))
        .order_by(TitelZeile.laufnummer)
    )
    for z in zeilen:
        ergebnis.setdefault(z.akte_id, []).append(
            Titel(
                id=z.id,
                art=Titelart(z.art),
                stelle=z.stelle,
                land=z.land,
                aktenzeichen=z.aktenzeichen,
                erlassen_am=z.erlassen_am,
                nachweis=Nachweis(z.nachweis),
            )
        )
    return {akte_id: tuple(liste) for akte_id, liste in ergebnis.items()}


def _bereinigt(angaben: Titelangaben) -> tuple[str | None, str | None]:
    """Stelle und Aktenzeichen ohne Rand; leer heißt „fehlt“ (E-65)."""
    stelle = bereinigte_zeile("stelle", angaben.stelle)
    zeichen = bereinigte_zeile("aktenzeichen", angaben.aktenzeichen)
    if angaben.land is not None and angaben.land not in LAENDER:
        msg = "Das Land des Titels ist unbekannt."
        raise EingabeUngueltigError(msg)
    return stelle, zeichen


def lege_titel_an(
    session: Session, *, haushalt_id: uuid.UUID, akte_id: uuid.UUID, angaben: Titelangaben
) -> uuid.UUID:
    """Titel an der Akte erfassen (ohne Commit).

    Ob die Person die Akte bearbeiten darf, prüft der Aufrufer.

    Raises:
        AkteUnbekanntError: wenn die Akte nicht zum Haushalt gehört.
        EingabeUngueltigError: wenn Stelle oder Aktenzeichen mehrzeilig oder zu lang sind oder
            das Land unbekannt ist.
    """
    stelle, zeichen = _bereinigt(angaben)
    if (
        session.scalar(select(Akte.id).where(Akte.id == akte_id, Akte.haushalt_id == haushalt_id))
        is None
    ):
        raise AkteUnbekanntError(str(akte_id))
    zeile = TitelZeile(
        akte_id=akte_id,
        art=angaben.art.value,
        stelle=stelle,
        land=angaben.land,
        aktenzeichen=zeichen,
        erlassen_am=angaben.erlassen_am,
        nachweis=angaben.nachweis.value,
    )
    session.add(zeile)
    session.flush()
    return zeile.id


def _zeile(session: Session, akte_id: uuid.UUID, titel_id: uuid.UUID) -> TitelZeile:
    zeile = session.get(TitelZeile, titel_id)
    if zeile is None or zeile.akte_id != akte_id:
        raise TitelUnbekanntError(str(titel_id))
    return zeile


def aendere_titel(
    session: Session, *, akte_id: uuid.UUID, titel_id: uuid.UUID, angaben: Titelangaben
) -> None:
    """Alle Angaben eines Titels ersetzen (ohne Commit), etwa wenn er nun vorliegt.

    Raises:
        TitelUnbekanntError: wenn der Titel nicht zur Akte gehört.
        EingabeUngueltigError: wie bei ``lege_titel_an``.
    """
    stelle, zeichen = _bereinigt(angaben)
    zeile = _zeile(session, akte_id, titel_id)
    zeile.art = angaben.art.value
    zeile.stelle = stelle
    zeile.land = angaben.land
    zeile.aktenzeichen = zeichen
    zeile.erlassen_am = angaben.erlassen_am
    zeile.nachweis = angaben.nachweis.value
    session.flush()


def ist_titel_der_akte(session: Session, *, akte_id: uuid.UUID, titel_id: uuid.UUID) -> bool:
    """Gehört der Titel zur Akte? Für den Verweis eines Ereignisses."""
    return (
        session.scalar(
            select(TitelZeile.id).where(TitelZeile.id == titel_id, TitelZeile.akte_id == akte_id)
        )
        is not None
    )


def loesche_titel(session: Session, *, akte_id: uuid.UUID, titel_id: uuid.UUID) -> None:
    """Titel der Akte löschen (ohne Commit).

    Raises:
        TitelUnbekanntError: wenn er nicht zur Akte gehört.
        TitelVerwendetError: wenn noch ein Ereignis auf ihn verweist.
    """
    zeile = _zeile(session, akte_id, titel_id)
    if session.scalar(select(exists().where(EreignisZeile.titel_id == titel_id))):
        msg = "Auf den Titel verweisen noch Ereignisse. Entferne zuerst den Verweis."
        raise TitelVerwendetError(msg)
    session.delete(zeile)
    session.flush()
