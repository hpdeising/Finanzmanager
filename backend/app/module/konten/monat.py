# SPDX-License-Identifier: AGPL-3.0-or-later
"""Monatsübersicht nach Kategorien und Monatsbudgets (Fachkonzept Kap. 4.5; E-68).

Gerechnet wird über die eigenen Konten der Person, nach dem Buchungstag der Umsätze. Konten, die
sie nur mitliest, gehören nicht dazu: Deren Kategorien und Budgets sind die einer anderen Person.
Beträge sind hier positiv; ob Einnahme oder Ausgabe, sagt die Richtung.
"""

import uuid
from collections import defaultdict
from dataclasses import dataclass
from datetime import date, timedelta
from decimal import Decimal

from sqlalchemy import ColumnElement, func, select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session

from app.kern.austausch import ZUORDNUNGEN
from app.kern.sicherheit import Person, Schluesselbund
from app.kern.zeit import monate_spaeter
from app.module.konten.db import (
    Bankkonto,
    Budget,
    Kategorie,
    Kategorierichtung,
    UmsatzKategorie,
    Umsatzstand,
    UmsatzVerknuepfung,
    UmsatzZeile,
)
from app.module.konten.fehler import EingabeUngueltigError
from app.module.konten.kategorien import (
    eigene_kategorie,
    kategorienliste,
    ohne_kategorie,
    richtung_von,
)
from app.module.konten.konten import geprueft_betrag


@dataclass(frozen=True, slots=True)
class Budgetstand:
    """``rest`` ist negativ, wenn mehr ausgegeben ist als vorgesehen."""

    betrag: Decimal
    rest: Decimal
    gilt_ab: date


@dataclass(frozen=True, slots=True)
class Monatszeile:
    """Eine Kategorie; ``kategorie_id`` ist ``None`` für Umsätze ohne Kategorie."""

    kategorie_id: uuid.UUID | None
    name: str | None
    richtung: Kategorierichtung
    betrag: Decimal
    vormonat: Decimal
    budget: Budgetstand | None


@dataclass(frozen=True, slots=True)
class Herkunftszeile:
    """Umsätze, die zu einem anderen Modul gehören, etwa „Zahlungen auf Akten“."""

    quelle: str
    name: str
    richtung: Kategorierichtung
    betrag: Decimal
    vormonat: Decimal


@dataclass(frozen=True, slots=True)
class Monatsuebersicht:
    """``einnahmen`` und ``ausgaben`` enthalten weder Umbuchungen noch, was zu einem anderen Modul
    gehört; das steht je Herkunft in ``verknuepft``."""

    monat: date
    zeilen: tuple[Monatszeile, ...]
    einnahmen: Decimal
    ausgaben: Decimal
    einnahmen_vormonat: Decimal
    ausgaben_vormonat: Decimal
    verknuepft: tuple[Herkunftszeile, ...]


Schluessel = tuple[uuid.UUID | None, Kategorierichtung]


def _im_monat(person: Person, monat: date) -> tuple[ColumnElement[bool], ...]:
    return (
        Bankkonto.eigentuemer_id == person.benutzer_id,
        UmsatzZeile.buchungstag.between(monat, monate_spaeter(monat, 1) - timedelta(days=1)),
        UmsatzZeile.stand == Umsatzstand.GEBUCHT.value,
    )


def _nach_herkunft(
    session: Session, person: Person, monat: date
) -> dict[tuple[str, Kategorierichtung], Decimal]:
    """Summe je Quelle und Richtung. Ein Umsatz gehört ganz zu einer Quelle, auch wenn er sich
    dort auf mehrere Buchungen verteilt."""
    quelle = select(UmsatzVerknuepfung.umsatz_id, UmsatzVerknuepfung.quelle).distinct().subquery()
    summen = session.execute(
        select(quelle.c.quelle, func.sum(UmsatzZeile.betrag))
        .join(quelle, quelle.c.umsatz_id == UmsatzZeile.id)
        .join(Bankkonto, Bankkonto.id == UmsatzZeile.bankkonto_id)
        .where(*_im_monat(person, monat))
        .group_by(quelle.c.quelle, UmsatzZeile.betrag > 0)
    )
    return {(kennung, richtung_von(summe)): abs(summe) for kennung, summe in summen}


def _herkunftszeilen(session: Session, person: Person, monat: date) -> tuple[Herkunftszeile, ...]:
    jetzt = _nach_herkunft(session, person, monat)
    vorher = _nach_herkunft(session, person, monate_spaeter(monat, -1))
    return tuple(
        Herkunftszeile(
            quelle=q.kennung,
            name=q.sammelname,
            richtung=richtung,
            betrag=jetzt.get((q.kennung, richtung), Decimal(0)),
            vormonat=vorher.get((q.kennung, richtung), Decimal(0)),
        )
        for q in ZUORDNUNGEN.alle()
        for richtung in Kategorierichtung
        if (q.kennung, richtung) in jetzt or (q.kennung, richtung) in vorher
    )


def _summen(session: Session, person: Person, monat: date) -> dict[Schluessel, Decimal]:
    """Summe je Kategorie und Richtung im Monat, mit positivem Betrag."""
    im_monat = _im_monat(person, monat)
    eingang = UmsatzZeile.betrag > 0
    summen: dict[Schluessel, Decimal] = defaultdict(Decimal)
    mit = session.execute(
        select(UmsatzKategorie.kategorie_id, eingang, func.sum(UmsatzKategorie.betrag))
        .join(UmsatzZeile, UmsatzZeile.id == UmsatzKategorie.umsatz_id)
        .join(Bankkonto, Bankkonto.id == UmsatzZeile.bankkonto_id)
        .where(*im_monat)
        .group_by(UmsatzKategorie.kategorie_id, eingang)
    )
    for kategorie_id, _, summe in mit:
        summen[kategorie_id, richtung_von(summe)] = abs(summe)
    ohne = session.scalars(
        select(func.sum(UmsatzZeile.betrag))
        .join(Bankkonto, Bankkonto.id == UmsatzZeile.bankkonto_id)
        .where(*im_monat, ohne_kategorie())
        .group_by(eingang)
    )
    for summe in ohne:
        summen[None, richtung_von(summe)] = abs(summe)
    return summen


def _budgets(session: Session, person: Person, monat: date) -> dict[uuid.UUID, Budget]:
    """Je eigener Kategorie der jüngste Eintrag, der im Monat schon gilt."""
    zeilen = session.scalars(
        select(Budget)
        .join(Kategorie, Kategorie.id == Budget.kategorie_id)
        .where(Kategorie.eigentuemer_id == person.benutzer_id, Budget.gilt_ab <= monat)
        .order_by(Budget.gilt_ab)
    )
    return {zeile.kategorie_id: zeile for zeile in zeilen}


def monatsuebersicht(
    session: Session, *, person: Person, bund: Schluesselbund, monat: date
) -> Monatsuebersicht:
    """Einnahmen und Ausgaben eines Monats je Kategorie, daneben der Vormonat.

    Eine Zeile gibt es für jede Kategorie mit Umsätzen in einem der beiden Monate oder mit einem
    Budget, dazu je Richtung eine für Umsätze ohne Kategorie.
    """
    monat = monat.replace(day=1)
    jetzt = _summen(session, person, monat)
    vorher = _summen(session, person, monate_spaeter(monat, -1))
    budgets = _budgets(session, person, monat)
    zeilen: list[Monatszeile] = []

    def zeile(
        kategorie_id: uuid.UUID | None,
        name: str | None,
        richtung: Kategorierichtung,
        budget: Budget | None,
    ) -> None:
        betrag = jetzt.get((kategorie_id, richtung), Decimal(0))
        vormonat = vorher.get((kategorie_id, richtung), Decimal(0))
        stand = None
        if budget is not None and budget.monatsbetrag is not None:
            stand = Budgetstand(budget.monatsbetrag, budget.monatsbetrag - betrag, budget.gilt_ab)
        if betrag or vormonat or stand:
            zeilen.append(Monatszeile(kategorie_id, name, richtung, betrag, vormonat, stand))

    kategorien = kategorienliste(session, person=person, bund=bund)
    for richtung in Kategorierichtung:
        for k in kategorien:
            if k.richtung is richtung:
                zeile(k.id, k.name, richtung, budgets.get(k.id))
        zeile(None, None, richtung, None)

    def summe(werte: dict[Schluessel, Decimal], richtung: Kategorierichtung) -> Decimal:
        return sum((b for (_, r), b in werte.items() if r is richtung), Decimal(0))

    return Monatsuebersicht(
        monat=monat,
        zeilen=tuple(zeilen),
        einnahmen=summe(jetzt, Kategorierichtung.EINNAHME),
        ausgaben=summe(jetzt, Kategorierichtung.AUSGABE),
        einnahmen_vormonat=summe(vorher, Kategorierichtung.EINNAHME),
        ausgaben_vormonat=summe(vorher, Kategorierichtung.AUSGABE),
        verknuepft=_herkunftszeilen(session, person, monat),
    )


def setze_budget(
    session: Session,
    *,
    person: Person,
    kategorie_id: uuid.UUID,
    ab_monat: date,
    monatsbetrag: Decimal | None,
) -> None:
    """Monatsbudget einer Ausgabenkategorie ab einem Monat; ``None`` beendet es ab dann.

    Frühere Monate behalten ihr Budget; ein schon eingetragener späterer Monat bleibt.

    Raises:
        UnbekanntError: wenn die Kategorie der Person nicht gehört.
        EingabeUngueltigError: bei einem Betrag, der nicht positiv ist, oder einer Kategorie für
            Einnahmen.
    """
    kategorie = eigene_kategorie(session, person, kategorie_id)
    if kategorie.richtung != Kategorierichtung.AUSGABE.value:
        msg = "Ein Budget gibt es nur für Ausgaben. Wähle eine Kategorie für Ausgaben."
        raise EingabeUngueltigError(msg)
    if monatsbetrag is not None:
        geprueft_betrag(monatsbetrag)
        if monatsbetrag <= 0:
            msg = "Das Budget muss größer als null sein. Lass das Feld leer, wenn es enden soll."
            raise EingabeUngueltigError(msg)
    werte = {"monatsbetrag": monatsbetrag}
    session.execute(
        insert(Budget)
        .values(kategorie_id=kategorie.id, gilt_ab=ab_monat.replace(day=1), **werte)
        .on_conflict_do_update(index_elements=["kategorie_id", "gilt_ab"], set_=werte)
    )
    session.flush()
