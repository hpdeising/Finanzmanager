# SPDX-License-Identifier: AGPL-3.0-or-later
"""Aktenzeichen einer Akte (Fachkonzept Kap. 4.5, E-59).

Eine Akte hat beliebig viele Aktenzeichen, je mit der Stelle, die es vergeben hat; bei der
Stelle ``vertreter`` mit dem Vertreter. Die Reihenfolge ist die der Erfassung. Schreiben
schlagen das Aktenzeichen ihres Empfängers vor (Kap. 9), die Zuordnung im Import sucht in allen
(Kap. 8).

Ein Aktenzeichen ist eine Angabe des Nutzers: Ändern heißt löschen und neu anlegen. Auch eine
als irrtümlich angelegt geschlossene Akte nimmt es an; E-46 sperrt nur Ereignisse, Zahlungen und
Bestandteile. Meldungen nennen nie den Wert (CLAUDE.md, Sicherheit).
"""

import uuid
from collections.abc import Iterable, Sequence
from dataclasses import dataclass

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.module.verbindlichkeiten.akten.fehler import (
    AktenzeichenUnbekanntError,
    AkteUnbekanntError,
    VertreterUnbekanntError,
)
from app.module.verbindlichkeiten.akten.glaeubiger import bereinigte_zeile
from app.module.verbindlichkeiten.db import Akte, AkteAktenzeichen, Vertreter
from app.module.verbindlichkeiten.domain import EingabeUngueltigError, Stelle


@dataclass(frozen=True, slots=True)
class Aktenzeichen:
    """Ein Aktenzeichen der Akte; ``vertreter_id`` nur bei der Stelle ``vertreter``."""

    id: uuid.UUID
    stelle: Stelle
    aktenzeichen: str
    vertreter_id: uuid.UUID | None = None


def erstes_zeichen(
    aktenzeichen: Sequence[Aktenzeichen], stelle: Stelle, vertreter_id: uuid.UUID | None = None
) -> str | None:
    """Das zuerst erfasste Aktenzeichen dieser Stelle; bei ``vertreter`` dieses Vertreters."""
    for z in aktenzeichen:
        if z.stelle is stelle and (
            stelle is not Stelle.VERTRETER or z.vertreter_id == vertreter_id
        ):
            return z.aktenzeichen
    return None


def aktenzeichen_der_akten(
    session: Session, akte_ids: Iterable[uuid.UUID]
) -> dict[uuid.UUID, tuple[Aktenzeichen, ...]]:
    """Die Aktenzeichen je Akte in der Reihenfolge der Erfassung; Akten ohne fehlen."""
    ergebnis: dict[uuid.UUID, list[Aktenzeichen]] = {}
    zeilen = session.scalars(
        select(AkteAktenzeichen)
        .where(AkteAktenzeichen.akte_id.in_(list(akte_ids)))
        .order_by(AkteAktenzeichen.laufnummer)
    )
    for z in zeilen:
        ergebnis.setdefault(z.akte_id, []).append(
            Aktenzeichen(
                id=z.id,
                stelle=Stelle(z.stelle),
                aktenzeichen=z.aktenzeichen,
                vertreter_id=z.vertreter_id,
            )
        )
    return {akte_id: tuple(liste) for akte_id, liste in ergebnis.items()}


def lege_aktenzeichen_an(
    session: Session,
    *,
    haushalt_id: uuid.UUID,
    akte_id: uuid.UUID,
    stelle: Stelle,
    aktenzeichen: str,
    vertreter_id: uuid.UUID | None = None,
) -> uuid.UUID:
    """Aktenzeichen an der Akte erfassen (ohne Commit).

    Ob die Person die Akte bearbeiten und den Vertreter sehen darf, prüft der Aufrufer.

    Raises:
        AkteUnbekanntError: wenn die Akte nicht zum Haushalt gehört.
        VertreterUnbekanntError: wenn der Vertreter nicht zum Haushalt gehört.
        EingabeUngueltigError: wenn das Aktenzeichen leer oder mehrzeilig ist oder der
            Vertreter fehlt oder nicht zur Stelle passt.
    """
    zeichen = bereinigte_zeile("aktenzeichen", aktenzeichen)
    if zeichen is None:
        msg = "Das Aktenzeichen fehlt."
        raise EingabeUngueltigError(msg)
    if stelle is Stelle.VERTRETER and vertreter_id is None:
        msg = "Bei einem Aktenzeichen des Vertreters fehlt der Vertreter."
        raise EingabeUngueltigError(msg)
    if stelle is not Stelle.VERTRETER and vertreter_id is not None:
        msg = "Einen Vertreter nennt nur ein Aktenzeichen des Vertreters."
        raise EingabeUngueltigError(msg)
    if (
        session.scalar(select(Akte.id).where(Akte.id == akte_id, Akte.haushalt_id == haushalt_id))
        is None
    ):
        raise AkteUnbekanntError(str(akte_id))
    if vertreter_id is not None and (
        session.scalar(
            select(Vertreter.id).where(
                Vertreter.id == vertreter_id, Vertreter.haushalt_id == haushalt_id
            )
        )
        is None
    ):
        raise VertreterUnbekanntError(str(vertreter_id))
    zeile = AkteAktenzeichen(
        haushalt_id=haushalt_id,
        akte_id=akte_id,
        stelle=stelle.value,
        vertreter_id=vertreter_id,
        aktenzeichen=zeichen,
    )
    session.add(zeile)
    session.flush()
    return zeile.id


def loesche_aktenzeichen(
    session: Session, *, akte_id: uuid.UUID, aktenzeichen_id: uuid.UUID
) -> None:
    """Aktenzeichen der Akte löschen (ohne Commit).

    Raises:
        AktenzeichenUnbekanntError: wenn es nicht zur Akte gehört.
    """
    zeile = session.get(AkteAktenzeichen, aktenzeichen_id)
    if zeile is None or zeile.akte_id != akte_id:
        raise AktenzeichenUnbekanntError(str(aktenzeichen_id))
    session.delete(zeile)
    session.flush()
