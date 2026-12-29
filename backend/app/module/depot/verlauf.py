# SPDX-License-Identifier: AGPL-3.0-or-later
"""Wertverlauf aller eigenen Depots (Fachkonzept Kap. 5.7 „Wertverlauf aller Depots“, 10; E-83).

Gerechnet wird bei jeder Abfrage aus Vorgängen und gespeicherten Kursen. Geschätzt, aufgefüllt
und abgerufen wird nichts: Fehlt ein Kurs, haben beide Reihen an diesem Punkt eine Lücke. Die
Nummern beziehen sich auf den genannten Block in Kap. 5.7.
"""

import uuid
from collections import defaultdict
from collections.abc import Collection, Iterable, Mapping, Sequence
from dataclasses import dataclass, field, replace
from datetime import date, timedelta
from decimal import Decimal
from enum import StrEnum
from itertools import count, takewhile
from typing import Any, Final

from sqlalchemy import TableValuedAlias, column, func, select, true
from sqlalchemy.orm import Session
from sqlalchemy.types import TypeEngine

from app.kern.sicherheit import Person, Schluesselbund
from app.kern.zeit import monate_spaeter
from app.module.depot.auswertung import Prozent, prozent
from app.module.depot.bestand import NULL, Vorgang, Wertpapierart, rechne_bestaende
from app.module.depot.db import KursZeile
from app.module.depot.inhalt import Depot, Kursstand, Position, Vorgangsdaten, Wertpapier, lade

HOECHSTENS_ALT: Final = timedelta(days=31)
"""So alt darf der Kurs eines Punkts sein (Nr. 5)."""


class Zeitraum(StrEnum):
    HALBJAHR = "halbjahr"
    JAHR = "jahr"
    GESAMT = "gesamt"


_MONATE: Final = {Zeitraum.HALBJAHR: 6, Zeitraum.JAHR: 12}

Kurse = Mapping[tuple[uuid.UUID, date], Kursstand]
"""Der letzte Kurs eines Wertpapiers bis zu einem Tag, höchstens ``HOECHSTENS_ALT`` alt."""


@dataclass(frozen=True, slots=True)
class Summe:
    """Einstand und Gewinn zählen nur Stücke mit Kurs und bekanntem Einstand (Nr. 2, 8)."""

    kurswert: Decimal | None = field(default=None, repr=False)
    """``None``, wenn etwas im Bestand ist, aber nichts davon einen Kurs hat."""
    einstand: Decimal | None = field(default=None, repr=False)
    gewinn: Decimal | None = field(default=None, repr=False)
    gewinn_prozent: Prozent | None = None


@dataclass(frozen=True, slots=True)
class Punkt(Summe):
    """Ein Tag des Verlaufs; ohne ``kurswert`` ist dort eine Lücke in beiden Reihen."""

    tag: date = field(kw_only=True)


@dataclass(frozen=True, slots=True)
class Fehlend:
    """Ein Wertpapier im Bestand und die Punkte des Zeitraums, für die es keinen Kurs hat."""

    papier: Wertpapier
    ab: date
    """Der früheste dieser Punkte."""
    punkte: int


@dataclass(frozen=True, slots=True)
class Linie:
    zeitraum: Zeitraum
    punkte: tuple[Punkt, ...]
    luecken: tuple[Fehlend, ...]
    """Wertpapiere, für die Kurse fehlen, sodass beide Reihen reißen (Nr. 6, 10)."""
    ohne_kurs: tuple[Fehlend, ...]
    """Wertpapiere, die im ganzen Zeitraum keinen Kurs haben und deshalb fehlen (Nr. 7, 10)."""
    ohne_einstand: int
    """Wertpapiere, bei denen der Einstand von Stücken unbekannt ist (Nr. 8)."""
    nachladbar: bool
    """Ob unter den Wertpapieren mit fehlenden Kursen eines ist, für das es einen Abruf gibt."""


@dataclass(frozen=True, slots=True)
class Depotstand:
    id: uuid.UUID
    kurswert: Decimal | None = field(repr=False)


@dataclass(frozen=True, slots=True)
class Stand:
    """Was der Kopf für heute nennt, mit den Regeln des Depots (Nr. 2)."""

    summe: Summe
    je_depot: tuple[Depotstand, ...]
    ohne_kurs: tuple[Wertpapier, ...]
    """Wertpapiere im Bestand ohne Kurs, nach Namen (Nr. 10)."""
    alter_kurs: int
    """Wertpapiere, deren letzter Kurs älter als ``HOECHSTENS_ALT`` ist (Nr. 9)."""


@dataclass(frozen=True, slots=True)
class Verlauf:
    heute: Stand
    linien: tuple[Linie, ...]


# --- Punkte -------------------------------------------------------------------------------------


def erster_vorgang(depots: Iterable[Depot], heute: date) -> date | None:
    """Der Tag des ersten geltenden Vorgangs bis heute, in allen Depots."""
    return min(
        (v.tag for d in depots for v in d.vorgaenge if not v.storniert and v.tag <= heute),
        default=None,
    )


def punkttage(zeitraum: Zeitraum, erster: date, heute: date) -> tuple[date, ...]:
    """Die Tage der Punkte, aufsteigend (Nr. 4)."""
    monate = _MONATE.get(zeitraum)
    if monate is None:
        beginn = erster
        enden = (monate_spaeter(erster.replace(day=1), n) - timedelta(days=1) for n in count(1))
        tage = set(takewhile(lambda tag: tag < heute, enden))
    else:
        beginn = monate_spaeter(heute, -monate)
        wochen = (heute - timedelta(weeks=n) for n in count(1))
        tage = set(takewhile(lambda tag: tag >= max(beginn, erster), wochen))
    if erster >= beginn:
        tage.add(erster)
    return tuple(sorted(tage | {heute}))


# --- Rechnung -----------------------------------------------------------------------------------


def _summiere(gehalten: Collection[Position]) -> Summe:
    bewertet = [(w, p) for p in gehalten if (w := p.kurswert) is not None]
    if gehalten and not bewertet:
        return Summe()
    gewinne = [
        (g, e)
        for _, p in bewertet
        if (g := p.gewinn) is not None and (e := p.bestand.einstand) is not None
    ]
    kurswert = sum((w for w, _ in bewertet), NULL)
    if gehalten and not gewinne:
        return Summe(kurswert)
    gewinn = sum((g for g, _ in gewinne), NULL)
    einstand = sum((e for _, e in gewinne), NULL)
    return Summe(kurswert, einstand, gewinn, prozent(gewinn, einstand))


def _als_vorgang(v: Vorgangsdaten) -> Vorgang:
    return Vorgang(
        id=v.id,
        art=v.art,
        tag=v.tag,
        laufnummer=v.laufnummer,
        stueck=v.stueck or NULL,
        betrag=v.betrag or NULL,
        gebuehr=v.gebuehr,
        steuer=v.steuer,
        neu=v.neu,
        alt=v.alt,
        einstand=v.einstand,
        angeschafft_am=v.angeschafft_am,
    )


def _je_tag(
    depots: Iterable[Depot], kurse: Kurse, tage: Sequence[date]
) -> dict[date, list[Position]]:
    """Jedes Wertpapier jedes Depots an jedem Tag mit dem Kurs, der dann galt; auch ohne Bestand."""
    ergebnis: dict[date, list[Position]] = {tag: [] for tag in tage}
    papier_am: dict[tuple[uuid.UUID, date], Wertpapier] = {}
    for depot in depots:
        vorgaenge: defaultdict[uuid.UUID | None, list[Vorgang]] = defaultdict(list)
        for v in depot.vorgaenge:
            if not v.storniert:
                vorgaenge[v.wertpapier_id].append(_als_vorgang(v))
        for papier in (p.wertpapier for p in depot.positionen):
            bestaende = rechne_bestaende(vorgaenge[papier.id], tage)
            for tag, bestand in zip(tage, bestaende, strict=True):
                stelle = papier.id, tag
                if stelle not in papier_am:
                    papier_am[stelle] = replace(papier, kurs=kurse.get(stelle))
                ergebnis[tag].append(Position(papier_am[stelle], bestand))
    return ergebnis


def _nach_namen(papier: Wertpapier) -> tuple[str, str]:
    return papier.anzeige.casefold(), str(papier.id)


def _meiste_zuerst(fehlend: Iterable[Fehlend]) -> tuple[Fehlend, ...]:
    return tuple(sorted(fehlend, key=lambda f: (-f.punkte, _nach_namen(f.papier))))


def _linie(
    zeitraum: Zeitraum, tage: Sequence[date], je_tag: Mapping[date, Sequence[Position]]
) -> Linie:
    mit_kurs = {p.wertpapier.id for tag in tage for p in je_tag[tag] if p.kurs is not None}
    ohne: dict[uuid.UUID, Fehlend] = {}
    ohne_einstand: set[uuid.UUID] = set()
    punkte: list[Punkt] = []
    for tag in tage:
        gehalten = [p for p in je_tag[tag] if p.bestand.posten]
        fehlend = {p.wertpapier.id: p.wertpapier for p in gehalten if p.kurs is None}
        for i, papier in fehlend.items():
            bisher = ohne.get(i, Fehlend(papier, tag, 0))
            ohne[i] = replace(bisher, punkte=bisher.punkte + 1)
        ohne_einstand |= {
            p.wertpapier.id
            for p in gehalten
            if p.kurs is not None and p.bestand.stueck_ohne_einstand
        }
        s = _summiere(gehalten) if mit_kurs.isdisjoint(fehlend) else Summe()
        punkte.append(Punkt(s.kurswert, s.einstand, s.gewinn, s.gewinn_prozent, tag=tag))
    return Linie(
        zeitraum=zeitraum,
        punkte=tuple(punkte),
        luecken=_meiste_zuerst(f for i, f in ohne.items() if i in mit_kurs),
        ohne_kurs=_meiste_zuerst(f for i, f in ohne.items() if i not in mit_kurs),
        ohne_einstand=len(ohne_einstand),
        nachladbar=any(f.papier.art is not Wertpapierart.ANLEIHE for f in ohne.values()),
    )


def zeichne(
    depots: Sequence[Depot], kurse: Kurse, zeitraeume: Mapping[Zeitraum, Sequence[date]]
) -> tuple[Linie, ...]:
    """Je Zeitraum eine Linie; ``zeitraeume`` nennt die Tage ihrer Punkte, aufsteigend."""
    je_tag = _je_tag(depots, kurse, sorted({tag for tage in zeitraeume.values() for tag in tage}))
    return tuple(_linie(z, tage, je_tag) for z, tage in zeitraeume.items())


def stand_heute(depots: Sequence[Depot], heute: date) -> Stand:
    """``depots`` müssen für ``heute`` geladen sein."""
    alle = [p for d in depots for p in d.bestaende]
    kurse = {p.wertpapier.id: p.kurs for p in alle if p.kurs is not None}
    return Stand(
        summe=_summiere(alle),
        je_depot=tuple(Depotstand(d.id, _summiere(d.bestaende).kurswert) for d in depots),
        ohne_kurs=tuple(
            sorted(
                {p.wertpapier.id: p.wertpapier for p in alle if p.kurs is None}.values(),
                key=_nach_namen,
            )
        ),
        alter_kurs=sum(heute - k.tag > HOECHSTENS_ALT for k in kurse.values()),
    )


# --- Laden --------------------------------------------------------------------------------------


def _unnest(werte: Sequence[object], name: str, typ: TypeEngine[Any]) -> TableValuedAlias:
    """Werte als Tabelle mit einer Spalte."""
    return func.unnest(list(werte)).table_valued(column(name, typ)).render_derived()


def lade_kurse(
    session: Session, wertpapier_ids: Sequence[uuid.UUID], tage: Sequence[date]
) -> Kurse:
    """Je Wertpapier und Tag der letzte Kurs, höchstens ``HOECHSTENS_ALT`` alt (Nr. 5)."""
    punkt = _unnest(tage, "tag", KursZeile.tag.type)
    papier = _unnest(wertpapier_ids, "id", KursZeile.wertpapier_id.type)
    letzter = (
        select(KursZeile.id, KursZeile.tag, KursZeile.kurs)
        .where(
            KursZeile.wertpapier_id == papier.c.id,
            KursZeile.tag <= punkt.c.tag,
            KursZeile.tag >= punkt.c.tag - HOECHSTENS_ALT.days,
        )
        .order_by(KursZeile.tag.desc())
        .limit(1)
        .lateral("letzter")
    )
    return {
        (papier_id, tag): Kursstand(kurs_id, kurstag, kurs)
        for papier_id, tag, kurs_id, kurstag, kurs in session.execute(
            select(papier.c.id, punkt.c.tag, letzter.c.id, letzter.c.tag, letzter.c.kurs)
            .select_from(papier)
            .join(punkt, true())
            .join(letzter, true())
        )
    }


def lade_verlauf(session: Session, *, person: Person, bund: Schluesselbund, heute: date) -> Verlauf:
    """Verlauf über die eigenen Depots der Person; ohne einen Vorgang gibt es keine Linie."""
    depots = lade(session, person=person, bund=bund, stichtag=heute)
    erster = erster_vorgang(depots, heute)
    linien: tuple[Linie, ...] = ()
    if erster is not None:
        zeitraeume = {z: punkttage(z, erster, heute) for z in Zeitraum}
        papiere = {p.wertpapier.id for d in depots for p in d.positionen}
        tage = sorted({tag for je in zeitraeume.values() for tag in je})
        linien = zeichne(depots, lade_kurse(session, list(papiere), tage), zeitraeume)
    return Verlauf(stand_heute(depots, heute), linien)
