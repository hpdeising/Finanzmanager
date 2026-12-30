# SPDX-License-Identifier: AGPL-3.0-or-later
"""Bekannter Stand, Anfangsbestand und Beginn eines Kontos (Fachkonzept Kap. 5.8, 5.10; E-76,
E-78).

Fester Punkt ist der bekannte Stand am Ende eines Tages. Der Anfangsbestand ist dieser Stand
minus alle zählenden Umsätze, die darin schon enthalten sind. Vorschau und Buchung rechnen mit
denselben Funktionen.
"""

import uuid
from collections import deque
from collections.abc import Collection, Iterable, Mapping, Sequence
from dataclasses import dataclass
from datetime import date, datetime
from decimal import Decimal
from types import MappingProxyType
from typing import cast

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.kern.ledger import buche_alle, storniere_alle
from app.kern.zeit import heute, tag_von
from app.module.konten.buchung import Entwerfer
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


def tagesbetraege(
    session: Session, konto_ids: Collection[uuid.UUID]
) -> dict[uuid.UUID, list[Tagesbetrag]]:
    """Alle zählenden Umsätze der Konten je Tag."""
    ergebnis: dict[uuid.UUID, list[Tagesbetrag]] = {k: [] for k in konto_ids}
    for konto_id, tag, betrag, nach_stand in session.execute(
        select(
            UmsatzZeile.bankkonto_id,
            UmsatzZeile.buchungstag,
            func.sum(UmsatzZeile.betrag),
            UmsatzZeile.nach_stand,
        )
        .where(
            UmsatzZeile.bankkonto_id.in_(konto_ids),
            UmsatzZeile.stand == Umsatzstand.GEBUCHT.value,
        )
        .group_by(UmsatzZeile.bankkonto_id, UmsatzZeile.buchungstag, UmsatzZeile.nach_stand)
    ):
        ergebnis[konto_id].append(Tagesbetrag(tag, betrag, nach_stand))
    return ergebnis


def angelegt_tag(konto: Bankkonto) -> date:
    """Tag der Anlage; ein Konto, das noch nicht gespeichert ist, entsteht heute."""
    angelegt = cast("datetime | None", konto.angelegt_am)
    return heute() if angelegt is None else tag_von(angelegt)


# --- Konto mit seinen Töpfen --------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class Gruppe:
    """Ein Konto, dessen Stand die Bank nennt, mit seinen Töpfen (Kap. 5.10, Nummer 6)."""

    konto: Bankkonto
    toepfe: tuple[Bankkonto, ...] = ()

    @property
    def alle(self) -> tuple[Bankkonto, ...]:
        return (self.konto, *self.toepfe)

    @property
    def ids(self) -> tuple[uuid.UUID, ...]:
        return tuple(k.id for k in self.alle)


def gruppe_von(session: Session, konto: Bankkonto) -> Gruppe:
    """Gruppe eines Kontos oder eines Topfs; die Töpfe in der Reihenfolge ihrer Anlage."""
    if konto.topf and konto.hauptkonto_id is not None:
        konto = session.get_one(Bankkonto, konto.hauptkonto_id)
    toepfe = session.scalars(
        select(Bankkonto)
        .where(Bankkonto.hauptkonto_id == konto.id, Bankkonto.topf.is_(True))
        .order_by(Bankkonto.angelegt_am, Bankkonto.id)
    )
    return Gruppe(konto, tuple(toepfe))


def topf_unvollstaendig(nicht_zugeordnet: Decimal, *, angegeben: bool) -> bool:
    """Ob dem Stand eines Topfs Entnahmen fehlen (Kap. 5.10, Nummer 8; E-78): „Noch nicht
    zugeordnet“ ist negativ, und die Person hat für ihn keinen Stand angegeben."""
    return nicht_zugeordnet < 0 and not angegeben


def anfang_des_topfs(fixpunkt: Fixpunkt | None, umsaetze: Sequence[Tagesbetrag]) -> Decimal:
    """Anfangsbestand eines Topfs (Kap. 5.10, Nummern 7 und 9)."""
    ohne = [Tagesbetrag(u.tag, u.betrag) for u in umsaetze]  # nach_stand meint das ganze Konto
    return berechne_anfang(fixpunkt, ohne, ohne_umsatz=date.min).betrag


def setze_fixpunkt(session: Session, konto: Bankkonto, fixpunkt: Fixpunkt | None) -> None:
    """Anderen bekannten Stand eintragen; schon erfasste Umsätze seines Tages sind enthalten.

    Danach ist ``ziehe_anfang_nach`` nötig.
    """
    konto.bekannt_am = None if fixpunkt is None else fixpunkt.tag
    konto.bekannter_stand = None if fixpunkt is None else fixpunkt.betrag
    konto.bekannt_offen = fixpunkt is not None and fixpunkt.offen
    session.flush()
    if konto.topf:
        return
    for zeile in session.scalars(
        select(UmsatzZeile).where(
            UmsatzZeile.bankkonto_id.in_(gruppe_von(session, konto).ids),
            UmsatzZeile.nach_stand.is_(True),
        )
    ):
        zeile.nach_stand = False


def ziehe_anfang_nach(
    session: Session,
    konto: Bankkonto,
    geschlossen: Mapping[uuid.UUID, date | None] = MappingProxyType({}),
) -> None:
    """Anfangsbestand und Beginn eines Kontos und seiner Töpfe neu berechnen, nach jedem Vorgang,
    der zählende Umsätze oder den bekannten Stand ändert (Kap. 5.8, Nummer 8). Je Vorgang wird die
    Funktion einmal gerufen, am Ende.

    ``geschlossen`` setzt dabei den Tag des Schließens, denn kein Konto beginnt danach. Ändert sich
    Anfangsbestand oder Beginn, wird die Buchung storniert und neu gebucht (CLAUDE.md, Buchungen).
    """
    session.flush()
    gruppe = gruppe_von(session, konto)
    schluss = {k.id: geschlossen.get(k.id, k.geschlossen_am) for k in gruppe.alle}
    umsaetze = tagesbetraege(session, gruppe.ids)
    gesamt = berechne_anfang(
        fixpunkt_von(gruppe.konto),
        [u for liste in umsaetze.values() for u in liste],
        ohne_umsatz=angelegt_tag(gruppe.konto),
        geschlossen_am=min((s for s in schluss.values() if s is not None), default=None),
    )
    betraege = {t.id: anfang_des_topfs(fixpunkt_von(t), umsaetze[t.id]) for t in gruppe.toepfe}
    betraege[gruppe.konto.id] = gesamt.betrag - sum(betraege.values(), NULL)
    andere = [
        k for k in gruppe.alle if (betraege[k.id], gesamt.tag) != (k.anfangsbestand, k.anfang_am)
    ]
    storniere_alle(
        session, buchung_ids=[k.anfang_buchung_id for k in andere if k.anfang_buchung_id]
    )
    entwerfer = Entwerfer(session)
    mit_bestand = [k for k in andere if betraege[k.id]]
    buchungen = buche_alle(
        session,
        haushalt_id=konto.haushalt_id,
        entwuerfe=[entwerfer.entwirf_anfang(k, gesamt.tag, betraege[k.id]) for k in mit_bestand],
    )
    neu = {k.id: b.id for k, b in zip(mit_bestand, buchungen, strict=True)}
    for k in andere:
        k.anfangsbestand, k.anfang_am = betraege[k.id], gesamt.tag
        k.anfang_buchung_id = neu.get(k.id)
    for k in gruppe.alle:
        k.geschlossen_am = schluss[k.id]
    session.flush()
