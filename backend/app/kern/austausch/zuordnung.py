# SPDX-License-Identifier: AGPL-3.0-or-later
"""Zuordnung von Umsätzen zu Buchungen anderer Module (Fachkonzept Kap. 4.2, 4.6, 8; E-68,
E-72).

Ein Modul schlägt für einen Umsatz vor, wozu er gehört, und übernimmt ihn nach Bestätigung. Seine
Buchung geht gegen „Externe Mittel“; die des Umsatzes auch, und beide gleichen sich dort aus.
"""

import uuid
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
from decimal import Decimal
from typing import Final

from sqlalchemy import exists, func, select
from sqlalchemy.orm import Session, aliased

from app.kern.austausch.register import Blick, Register
from app.kern.geld import EURO
from app.kern.import_ import Richtung, Umsatz
from app.kern.ledger import EXTERNE_MITTEL, STORNO, Buchung, Konto, Posting


class ZuordnungUngueltigError(ValueError):
    """Die Zuordnung passt nicht zum Umsatz; die Meldung nennt keinen Wert."""


class ZielUnbekanntError(LookupError):
    """Das Ziel gibt es nicht, oder die Person darf dort nichts erfassen."""


@dataclass(frozen=True, slots=True)
class Ziel:
    """Wozu ein Umsatz gehören kann, etwa eine Akte. ``kennung`` vergibt das Modul."""

    kennung: str
    bezeichnung: str


@dataclass(frozen=True, slots=True)
class Zielvorschlag:
    """``buchung_id`` nennt eine schon erfasste Zahlung; sie wird nur verknüpft.

    ``gruende`` sind kurze Texte für die Oberfläche. ``empfohlen`` ist höchstens einer.
    """

    ziel: Ziel
    gruende: tuple[str, ...]
    empfohlen: bool = False
    buchung_id: uuid.UUID | None = None


@dataclass(frozen=True, slots=True)
class Teilzuordnung:
    """Teil eines Umsatzes für ein Ziel; mit ``buchung_id`` die schon erfasste Zahlung dort."""

    ziel: str
    betrag: Decimal
    buchung_id: uuid.UUID | None = None


@dataclass(frozen=True, slots=True)
class Zuordnungsquelle:
    """Ein Modul, das Umsätze übernimmt.

    ``schlage_vor`` liefert je Umsatz die Vorschläge, in der Reihenfolge der Umsätze.
    ``ziele`` nennt alles, was die Person von Hand wählen kann. ``uebernimm`` erfasst je Teil die
    Zahlung oder prüft die genannte und liefert die Buchungen in der Reihenfolge der Teile. Es
    prüft selbst, ob die Person dort etwas erfassen darf.

    Raises (``uebernimm``):
        ZielUnbekanntError: wenn die Person das Ziel nicht bearbeiten darf.
        ZuordnungUngueltigError: wenn die genannte Buchung nicht zum Ziel gehört.
    """

    kennung: str
    name: str
    sammelname: str
    """So heißen alle übernommenen Umsätze zusammen, etwa „Zahlungen auf Akten“."""
    reihenfolge: int
    schlage_vor: Callable[[Blick, Sequence[Umsatz]], list[tuple[Zielvorschlag, ...]]]
    ziele: Callable[[Blick, Richtung], tuple[Ziel, ...]]
    uebernimm: Callable[[Blick, Umsatz, Sequence[Teilzuordnung]], list[uuid.UUID]]
    benenne: Callable[[Blick, Richtung], Mapping[str, str]] | None = None
    """Bezeichnung je Kennung für schon zugeordnete Umsätze. Ohne: die der wählbaren Ziele."""

    def bezeichnungen(self, blick: Blick, richtung: Richtung) -> Mapping[str, str]:
        if self.benenne is not None:
            return self.benenne(blick, richtung)
        return {z.kennung: z.bezeichnung for z in self.ziele(blick, richtung)}


ZUORDNUNGEN: Final = Register[Zuordnungsquelle]()


def uebernimm(
    blick: Blick, quelle: Zuordnungsquelle, umsatz: Umsatz, teile: Sequence[Teilzuordnung]
) -> list[uuid.UUID]:
    """Umsatz nach der Bestätigung an ein Modul geben und dessen Buchungen prüfen.

    Schlägt etwas fehl, bleibt nichts gebucht.

    Raises:
        ZielUnbekanntError, ZuordnungUngueltigError: siehe ``Zuordnungsquelle``.
    """
    if not teile:
        msg = "Ein Umsatz wird mindestens einem Ziel zugeordnet."
        raise ZuordnungUngueltigError(msg)
    if any(t.betrag <= 0 for t in teile):
        msg = "Jeder Teilbetrag ist positiv."
        raise ZuordnungUngueltigError(msg)
    if sum((t.betrag for t in teile), Decimal(0)) != umsatz.betrag:
        msg = "Die Teilbeträge ergeben nicht den Betrag des Umsatzes."
        raise ZuordnungUngueltigError(msg)
    with blick.session.begin_nested():
        buchungen = quelle.uebernimm(blick, umsatz, teile)
        pruefe_verknuepfung(
            blick.session,
            haushalt_id=blick.person.haushalt_id,
            buchung_ids=buchungen,
            richtung=umsatz.richtung,
            betrag=umsatz.betrag,
        )
    return buchungen


def pruefe_verknuepfung(
    session: Session,
    *,
    haushalt_id: uuid.UUID,
    buchung_ids: Sequence[uuid.UUID],
    richtung: Richtung,
    betrag: Decimal,
) -> None:
    """Buchungen eines Moduls passen zu einem Umsatz (Kap. 4.6), sinngemäß wie beim Import.

    Sie liegen im Haushalt, sind weder Storno noch storniert und bewegen zusammen genau den
    Betrag über „Externe Mittel“ in Euro: bei einer Belastung hinaus, bei einer Gutschrift hinein.
    Die Wertstellung darf abweichen, weil eine von Hand erfasste Zahlung einen anderen Tag tragen
    kann.

    Raises:
        ZuordnungUngueltigError: wenn eine Regel verletzt ist.
    """
    if not buchung_ids or len(set(buchung_ids)) != len(buchung_ids):
        msg = "Zu einem Umsatz gehört mindestens eine Buchung, jede nur einmal."
        raise ZuordnungUngueltigError(msg)
    buchungen = session.scalars(select(Buchung).where(Buchung.id.in_(buchung_ids))).all()
    if len(buchungen) != len(buchung_ids) or any(b.haushalt_id != haushalt_id for b in buchungen):
        msg = "Eine Buchung gibt es im Haushalt nicht."
        raise ZuordnungUngueltigError(msg)
    storno = aliased(Buchung)
    if any(b.art == STORNO for b in buchungen) or session.scalar(
        select(exists().where(storno.storno_von.in_(buchung_ids)))
    ):
        msg = "Eine Buchung ist storniert."
        raise ZuordnungUngueltigError(msg)
    bewegt = session.scalar(
        select(func.coalesce(func.sum(Posting.betrag), Decimal(0)))
        .join(Konto, Konto.id == Posting.konto_id)
        .where(
            Posting.buchung_id.in_(buchung_ids),
            Konto.rolle == EXTERNE_MITTEL,
            Konto.waehrung == EURO,
        )
    )
    if bewegt != (-betrag if richtung is Richtung.BELASTUNG else betrag):
        msg = "Die Buchungen bewegen nicht genau den Betrag des Umsatzes."
        raise ZuordnungUngueltigError(msg)
