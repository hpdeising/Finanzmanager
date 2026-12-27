# SPDX-License-Identifier: AGPL-3.0-or-later
"""Bekannter Stand, Anfangsbestand und Beginn eines Kontos (Fachkonzept Kap. 5.8, E-76).

Fester Punkt ist der bekannte Stand am Ende eines Tages. Der Anfangsbestand ist dieser Stand
minus alle zählenden Umsätze, die darin schon enthalten sind. Vorschau und Buchung rechnen mit
denselben Funktionen.
"""

import uuid
from collections import deque
from collections.abc import Iterable, Sequence
from dataclasses import dataclass
from datetime import date, datetime
from decimal import Decimal
from typing import cast

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.kern.ledger import storniere
from app.kern.zeit import heute, tag_von
from app.module.konten.buchung import buche_anfang
from app.module.konten.db import Bankkonto, Umsatzstand, UmsatzZeile

NULL = Decimal(0)


@dataclass(frozen=True, slots=True)
class Tagesbetrag:
    """Zählende Umsätze eines Tages, zusammengefasst; ``nach_stand`` siehe ``UmsatzZeile``."""

    tag: date
    betrag: Decimal
    nach_stand: bool = False


@dataclass(frozen=True, slots=True)
class Fixpunkt:
    """Bekannter Stand am Ende des Tages. ``offen``: Es konnten an ihm noch Umsätze folgen."""

    tag: date
    betrag: Decimal
    offen: bool = False


@dataclass(frozen=True, slots=True)
class Anfang:
    """Berechneter Anfangsbestand am Anfang des Tages."""

    tag: date
    betrag: Decimal


def berechne_anfang(
    fixpunkt: Fixpunkt | None,
    umsaetze: Sequence[Tagesbetrag],
    *,
    ohne_umsatz: date,
    geschlossen_am: date | None = None,
) -> Anfang:
    """Anfangsbestand und Beginn (Kap. 5.8, Nummern 2 bis 4).

    ``ohne_umsatz`` ist der Beginn eines Kontos ohne bekannten Stand und ohne Umsätze.
    """
    tage = {u.tag for u in umsaetze}
    if fixpunkt is None:
        betrag, beginn = NULL, min(tage, default=ohne_umsatz)
    else:
        enthalten = (
            u.betrag
            for u in umsaetze
            if u.tag < fixpunkt.tag or (u.tag == fixpunkt.tag and not u.nach_stand)
        )
        betrag, beginn = fixpunkt.betrag - sum(enthalten, NULL), min(tage | {fixpunkt.tag})
    return Anfang(beginn if geschlossen_am is None else min(beginn, geschlossen_am), betrag)


def staende_am(
    anfang: Anfang, umsaetze: Iterable[Tagesbetrag], tage: Sequence[date]
) -> list[Decimal | None]:
    """Stand am Ende jedes Tages (Nummer 5); vor dem Beginn keiner. ``tage`` ist aufsteigend."""
    offen = deque(sorted(umsaetze, key=lambda u: u.tag))
    stand = anfang.betrag
    ergebnis: list[Decimal | None] = []
    for tag in tage:
        while offen and offen[0].tag <= tag:
            stand += offen.popleft().betrag
        ergebnis.append(None if tag < anfang.tag else stand)
    return ergebnis


def fixpunkt_von(konto: Bankkonto) -> Fixpunkt | None:
    if konto.bekannt_am is None or konto.bekannter_stand is None:
        return None
    return Fixpunkt(konto.bekannt_am, konto.bekannter_stand, konto.bekannt_offen)


def tagesbetraege(session: Session, konto_id: uuid.UUID) -> list[Tagesbetrag]:
    """Alle zählenden Umsätze eines Kontos je Tag."""
    return [
        Tagesbetrag(tag, betrag, nach_stand)
        for tag, betrag, nach_stand in session.execute(
            select(UmsatzZeile.buchungstag, func.sum(UmsatzZeile.betrag), UmsatzZeile.nach_stand)
            .where(
                UmsatzZeile.bankkonto_id == konto_id,
                UmsatzZeile.stand == Umsatzstand.GEBUCHT.value,
            )
            .group_by(UmsatzZeile.buchungstag, UmsatzZeile.nach_stand)
        )
    ]


def angelegt_tag(konto: Bankkonto) -> date:
    """Tag der Anlage; ein Konto, das noch nicht gespeichert ist, entsteht heute."""
    angelegt = cast("datetime | None", konto.angelegt_am)
    return heute() if angelegt is None else tag_von(angelegt)


def setze_fixpunkt(session: Session, konto: Bankkonto, fixpunkt: Fixpunkt | None) -> None:
    """Anderen bekannten Stand eintragen; schon erfasste Umsätze seines Tages sind enthalten.

    Danach ist ``ziehe_anfang_nach`` nötig.
    """
    konto.bekannt_am = None if fixpunkt is None else fixpunkt.tag
    konto.bekannter_stand = None if fixpunkt is None else fixpunkt.betrag
    konto.bekannt_offen = fixpunkt is not None and fixpunkt.offen
    session.flush()
    for zeile in session.scalars(
        select(UmsatzZeile).where(
            UmsatzZeile.bankkonto_id == konto.id, UmsatzZeile.nach_stand.is_(True)
        )
    ):
        zeile.nach_stand = False


def ziehe_anfang_nach(session: Session, konto: Bankkonto) -> None:
    """Anfangsbestand und Beginn neu berechnen, nach jedem Vorgang, der zählende Umsätze oder den
    bekannten Stand ändert (Nummer 8). Je Vorgang wird die Funktion einmal gerufen, am Ende."""
    schliesse_am(session, konto, konto.geschlossen_am)


def schliesse_am(session: Session, konto: Bankkonto, geschlossen_am: date | None) -> None:
    """Tag des Schließens setzen und wie ``ziehe_anfang_nach``, denn das Konto beginnt nie danach.

    Ändert sich Anfangsbestand oder Beginn, wird die Buchung storniert und neu gebucht (CLAUDE.md,
    Buchungen).
    """
    session.flush()
    anfang = berechne_anfang(
        fixpunkt_von(konto),
        tagesbetraege(session, konto.id),
        ohne_umsatz=angelegt_tag(konto),
        geschlossen_am=geschlossen_am,
    )
    if (anfang.betrag, anfang.tag) != (konto.anfangsbestand, konto.anfang_am):
        if konto.anfang_buchung_id is not None:
            storniere(session, buchung_id=konto.anfang_buchung_id)
        buchung = buche_anfang(session, konto, anfang.tag, anfang.betrag) if anfang.betrag else None
        konto.anfangsbestand, konto.anfang_am = anfang.betrag, anfang.tag
        konto.anfang_buchung_id = None if buchung is None else buchung.id
    konto.geschlossen_am = geschlossen_am
    session.flush()
