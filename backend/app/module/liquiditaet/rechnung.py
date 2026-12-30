# SPDX-License-Identifier: AGPL-3.0-or-later
"""Vorschau einer Person aus Posten, Zahlungsplan und Geldbeständen (Fachkonzept Kap. 4.6, 5.6;
E-69, E-72).

Zahlungsplan und Geldbestände kommen über die Register des Kerns; welche Module dahinterstehen,
weiß dieses Modul nicht. Jede Quelle liefert nur, was die Person sehen darf.
"""

from collections import defaultdict
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import date
from decimal import Decimal
from typing import Final

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.kern.austausch import GELDBESTAENDE, ZAHLUNGSPLAENE, Blick, Planquelle, Zahlungsrichtung
from app.kern.rhythmus import Rhythmus, faelligkeiten
from app.kern.sicherheit import Person
from app.kern.zeit import heute, zukunftsmeldung
from app.module.liquiditaet.db import Liquiditaetseinstellung, Postenrichtung
from app.module.liquiditaet.posten import (
    Postendaten,
    PostenUngueltigError,
    posten,
    pruefe_betrag,
    pruefe_zahlung,
)
from app.module.liquiditaet.vorschau import Vorschau, Zahlung, rechne, zeitraum

UNLESBAR: Final = "Posten ohne lesbare Bezeichnung"
RICHTUNG: Final = {
    Zahlungsrichtung.EINGANG: Postenrichtung.EINNAHME,
    Zahlungsrichtung.AUSGANG: Postenrichtung.AUSGABE,
}


@dataclass(frozen=True, slots=True)
class Einstellung:
    """Womit die Vorschau rechnet (Kap. 4.5).

    Raises:
        PostenUngueltigError: bei einer ungültigen Angabe.
    """

    puffer: Decimal = Decimal(0)
    startbestand: Decimal | None = None
    startbestand_am: date | None = None
    geldbestaende: tuple[str, ...] = ()
    quellen_ein: tuple[str, ...] = ()
    quellen_aus: tuple[str, ...] = ()

    def __post_init__(self) -> None:
        for betrag in (self.puffer, self.startbestand):
            if betrag is not None:
                pruefe_betrag(betrag)
        if self.puffer < 0:
            msg = "Der Puffer ist nicht negativ."
            raise PostenUngueltigError(msg)
        if (self.startbestand is None) != (self.startbestand_am is None):
            msg = "Zum Startbestand von Hand gehört sein Tag."
            raise PostenUngueltigError(msg)
        if self.startbestand_am is not None and self.startbestand_am > heute():
            raise PostenUngueltigError(zukunftsmeldung("Der Tag des Startbestands"))
        if self.startbestand is not None and self.geldbestaende:
            msg = "Der Startbestand kommt aus Konten oder von Hand, nicht aus beidem."
            raise PostenUngueltigError(msg)
        if set(self.quellen_ein) & set(self.quellen_aus):
            msg = "Eine Quelle ist entweder eingeschaltet oder ausgeschaltet."
            raise PostenUngueltigError(msg)

    def nutzt(self, quelle: Planquelle) -> bool:
        """Erwartete Eingänge sind anfangs aus, Ausgänge an (E-69)."""
        if quelle.kennung in self.quellen_ein:
            return True
        return (
            quelle.richtung is Zahlungsrichtung.AUSGANG and quelle.kennung not in self.quellen_aus
        )


def lies_einstellung(session: Session, person: Person) -> Einstellung:
    zeile = session.get(Liquiditaetseinstellung, person.benutzer_id)
    if zeile is None:
        return Einstellung()
    return Einstellung(
        puffer=zeile.puffer,
        startbestand=zeile.startbestand,
        startbestand_am=zeile.startbestand_am,
        geldbestaende=tuple(zeile.geldbestaende),
        quellen_ein=tuple(zeile.quellen_ein),
        quellen_aus=tuple(zeile.quellen_aus),
    )


def setze_einstellung(blick: Blick, einstellung: Einstellung) -> None:
    """Die Einstellung der Person ersetzen.

    Raises:
        PostenUngueltigError: bei einem Bestand oder einer Quelle, die es für sie nicht gibt, und
            bei einem neu gewählten Bestand ohne Wechselkurs.
    """
    bestaende = {b.kennung: b.betrag for b in geldbestaende(blick, heute())}
    quellen = {q.kennung for q in ZAHLUNGSPLAENE.alle()}
    if not set(einstellung.geldbestaende) <= bestaende.keys():
        msg = "Eines der gewählten Konten gibt es nicht mehr. Lade die Seite neu."
        raise PostenUngueltigError(msg)
    bisher = lies_einstellung(blick.session, blick.person).geldbestaende
    if any(bestaende[k] is None for k in set(einstellung.geldbestaende).difference(bisher)):
        msg = "Für eines der gewählten Konten fehlt der Wechselkurs. Trage ihn bei den Konten ein."
        raise PostenUngueltigError(msg)
    if not {*einstellung.quellen_ein, *einstellung.quellen_aus} <= quellen:
        msg = "Eine der gewählten Quellen gibt es nicht."
        raise PostenUngueltigError(msg)
    session, person = blick.session, blick.person
    zeile = session.scalar(
        select(Liquiditaetseinstellung)
        .where(Liquiditaetseinstellung.eigentuemer_id == person.benutzer_id)
        .with_for_update()
    )
    if zeile is None:
        zeile = Liquiditaetseinstellung(
            eigentuemer_id=person.benutzer_id, haushalt_id=person.haushalt_id
        )
        session.add(zeile)
    zeile.puffer = einstellung.puffer
    zeile.startbestand = einstellung.startbestand
    zeile.startbestand_am = einstellung.startbestand_am
    zeile.geldbestaende = sorted(set(einstellung.geldbestaende))
    zeile.quellen_ein = sorted(set(einstellung.quellen_ein))
    zeile.quellen_aus = sorted(set(einstellung.quellen_aus))
    session.flush()


@dataclass(frozen=True, slots=True)
class Bestand:
    """Ein wählbarer Geldbestand; ``kennung`` ist über alle Quellen eindeutig."""

    kennung: str
    quelle_name: str
    bezeichnung: str
    betrag: Decimal | None
    """In Euro; ``None`` ohne Wechselkurs."""
    unklar: bool
    """Die Quelle kennt ihn allein nicht verlässlich."""


def geldbestaende(blick: Blick, stichtag: date) -> list[Bestand]:
    return [
        Bestand(f"{q.kennung}:{b.kennung}", q.name, b.bezeichnung, b.betrag, b.unklar)
        for q in GELDBESTAENDE.alle()
        for b in q.lies(blick, stichtag)
    ]


BIS_HEUTE = "Zahlungen bis heute stecken schon im Startbestand."


@dataclass(frozen=True, slots=True)
class Zusatz:
    """Eine Zahlung für „Was wäre, wenn“; sie wird nicht gespeichert (Kap. 5.6 Nr. 8).

    Raises:
        PostenUngueltigError: bei einer ungültigen Angabe.
    """

    richtung: Postenrichtung
    betrag: Decimal
    rhythmus: Rhythmus
    beginn: date
    ende: date | None = None

    def __post_init__(self) -> None:
        pruefe_zahlung(self.betrag, self.rhythmus, self.beginn, self.ende)


@dataclass(frozen=True, slots=True)
class Doppelung:
    """Ein Posten mit demselben Betrag wie eine Zahlung aus dem Zahlungsplan.

    Vielleicht steht dieselbe Zahlung zweimal in der Vorschau. Gestrichen wird nichts
    (Entscheidung im Review vom 24.12.2026).
    """

    posten: str
    quelle_name: str
    herkunft: str


@dataclass(frozen=True, slots=True)
class Startbestand:
    betrag: Decimal
    fehlend: int = 0
    """Gewählte Konten, die es für die Person nicht mehr gibt."""
    ohne_kurs: int = 0
    """Gewählte Konten, deren Wechselkurs fehlt; sie zählen nicht mit."""
    unklar: tuple[Bestand, ...] = ()
    """Gewählte Bestände, die mitzählen, deren Betrag aber kein verlässlicher Stand ist (E-78),
    nach Namen."""

    @property
    def unklarer_betrag(self) -> Decimal:
        """So viel des Startbestands ist unklar."""
        return sum((b.betrag for b in self.unklar if b.betrag is not None), Decimal(0))


@dataclass(frozen=True, slots=True)
class Ergebnis:
    vorschau: Vorschau
    puffer: Decimal
    ohne_startbestand: bool
    """Weder Konten noch ein Betrag gewählt; gerechnet ist dann ab null."""
    startbestand: Startbestand
    doppelungen: tuple[Doppelung, ...]
    leer: bool
    """Keine Zahlung und kein Startbestand: Es gibt noch nichts zu zeigen."""
    hinweis: str | None = None
    """Zur zusätzlichen Zahlung, wenn sie schon begonnen hat."""


def berechne(blick: Blick, *, zusatz: Zusatz | None = None) -> Ergebnis:
    """Die Vorschau der Person ab heute, auf Wunsch mit einer zusätzlichen Zahlung.

    Raises:
        PostenUngueltigError: bei einer einmaligen Zahlung bis heute; sie änderte nichts.
    """
    stichtag = heute()
    hinweis = None
    if zusatz is not None and zusatz.beginn <= stichtag:
        if zusatz.rhythmus is Rhythmus.EINMALIG:
            raise PostenUngueltigError(BIS_HEUTE)
        hinweis = BIS_HEUTE
    von, bis = zeitraum(stichtag)
    einstellung = lies_einstellung(blick.session, blick.person)
    startbestand = _startbestand(blick, einstellung, stichtag)
    eigene = posten(blick.session, person=blick.person, bund=blick.bund)
    zahlungen = [
        Zahlung(tag, p.betrag, p.richtung, p.bezeichnung or UNLESBAR)
        for p in eigene
        for tag in faelligkeiten(p.rhythmus, p.beginn, p.ende, von, bis)
    ]
    geplante = [
        (quelle, Zahlung(z.tag, z.betrag, RICHTUNG[z.richtung], z.herkunft, quelle.kennung))
        for quelle in ZAHLUNGSPLAENE.alle()
        if einstellung.nutzt(quelle)
        for z in quelle.lies(blick, von, bis)
    ]
    zahlungen += [z for _, z in geplante]
    ohne = einstellung.startbestand is None and not einstellung.geldbestaende
    leer = ohne and not zahlungen
    if zusatz is not None:
        zahlungen += [
            Zahlung(tag, zusatz.betrag, zusatz.richtung, "Was wäre, wenn")
            for tag in faelligkeiten(zusatz.rhythmus, zusatz.beginn, zusatz.ende, von, bis)
        ]
    return Ergebnis(
        vorschau=rechne(
            stichtag=stichtag,
            startbestand=startbestand.betrag,
            puffer=einstellung.puffer,
            zahlungen=zahlungen,
        ),
        puffer=einstellung.puffer,
        ohne_startbestand=ohne,
        startbestand=startbestand,
        doppelungen=_doppelungen(eigene, geplante, von, bis),
        leer=leer,
        hinweis=hinweis,
    )


def _startbestand(blick: Blick, e: Einstellung, stichtag: date) -> Startbestand:
    if e.startbestand is not None:
        return Startbestand(e.startbestand)
    if not e.geldbestaende:
        return Startbestand(Decimal(0))
    vorhanden = [b for b in geldbestaende(blick, stichtag) if b.kennung in e.geldbestaende]
    return Startbestand(
        betrag=sum((b.betrag for b in vorhanden if b.betrag is not None), Decimal(0)),
        fehlend=len(e.geldbestaende) - len(vorhanden),
        ohne_kurs=sum(b.betrag is None for b in vorhanden),
        unklar=tuple(
            sorted(
                (b for b in vorhanden if b.unklar and b.betrag is not None),
                key=lambda b: (b.bezeichnung.casefold(), b.kennung),
            )
        ),
    )


def _doppelungen(
    eigene: Sequence[Postendaten],
    geplante: Sequence[tuple[Planquelle, Zahlung]],
    von: date,
    bis: date,
) -> tuple[Doppelung, ...]:
    nach_betrag: dict[tuple[Postenrichtung, Decimal], dict[tuple[str, str], None]] = defaultdict(
        dict
    )
    for quelle, z in geplante:
        nach_betrag[z.richtung, z.betrag][quelle.name, z.herkunft] = None
    return tuple(
        Doppelung(p.bezeichnung or UNLESBAR, quelle_name, herkunft)
        for p in eigene
        if any(faelligkeiten(p.rhythmus, p.beginn, p.ende, von, bis))
        for quelle_name, herkunft in nach_betrag.get((p.richtung, p.betrag), {})
    )
