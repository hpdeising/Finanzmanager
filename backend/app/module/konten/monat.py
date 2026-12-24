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

from app.kern.sicherheit import Person, Schluesselbund
from app.kern.zeit import monate_spaeter
from app.module.konten.db import (
    Bankkonto,
    Budget,
    Kategorie,
    Kategorierichtung,
    UmsatzKategorie,
    Umsatzstand,
    UmsatzZeile,
)
from app.module.konten.fehler import EingabeUngueltigError
from app.module.konten.kategorien import (
    eigene_kategorie,
    kategorienliste,
    ohne_kategorie,
    richtung_von,
    verknuepft,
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
class Zahlungen:
    """Mit anderen Modulen verknüpfte Umsätze eines Monats, etwa Zahlungen auf Akten."""

    eingaenge: Decimal
    ausgaenge: Decimal


@dataclass(frozen=True, slots=True)
class Monatsuebersicht:
    """``einnahmen`` und ``ausgaben`` enthalten weder Umbuchungen noch verknüpfte Zahlungen;
    die stehen in ``zahlungen``."""

    monat: date
    zeilen: tuple[Monatszeile, ...]
    einnahmen: Decimal
    ausgaben: Decimal
    einnahmen_vormonat: Decimal
    ausgaben_vormonat: Decimal
    zahlungen: Zahlungen
    zahlungen_vormonat: Zahlungen


Schluessel = tuple[uuid.UUID | None, Kategorierichtung]


def _im_monat(person: Person, monat: date) -> tuple[ColumnElement[bool], ...]:
    return (
        Bankkonto.eigentuemer_id == person.benutzer_id,
        UmsatzZeile.buchungstag.between(monat, monate_spaeter(monat, 1) - timedelta(days=1)),
        UmsatzZeile.stand == Umsatzstand.GEBUCHT.value,
    )


def _zahlungen(session: Session, person: Person, monat: date) -> Zahlungen:
    summen = session.scalars(
        select(func.sum(UmsatzZeile.betrag))
        .join(Bankkonto, Bankkonto.id == UmsatzZeile.bankkonto_id)
        .where(*_im_monat(person, monat), verknuepft())
        .group_by(UmsatzZeile.betrag > 0)
    ).all()
    return Zahlungen(
        eingaenge=sum((s for s in summen if s > 0), Decimal(0)),
        ausgaenge=-sum((s for s in summen if s < 0), Decimal(0)),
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
        zahlungen=_zahlungen(session, person, monat),
        zahlungen_vormonat=_zahlungen(session, person, monate_spaeter(monat, -1)),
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
        msg = "Ein Budget gibt es nur für Ausgaben."
        raise EingabeUngueltigError(msg)
    if monatsbetrag is not None:
        geprueft_betrag(monatsbetrag)
        if monatsbetrag <= 0:
            msg = "Das Budget ist größer als null."
            raise EingabeUngueltigError(msg)
    werte = {"monatsbetrag": monatsbetrag}
    session.execute(
        insert(Budget)
        .values(kategorie_id=kategorie.id, gilt_ab=ab_monat.replace(day=1), **werte)
        .on_conflict_do_update(index_elements=["kategorie_id", "gilt_ab"], set_=werte)
    )
    session.flush()
