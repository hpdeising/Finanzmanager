# SPDX-License-Identifier: AGPL-3.0-or-later
"""Liquiditätsvorschau über 12 volle Monate: reine Rechnung (Fachkonzept Kap. 5.6, E-69).

Ohne Datenbank und ohne Wissen über die Herkunft der Zahlungen. Sie sagt, was nach den
eingegebenen und gemeldeten Zahlungen übrig bleibt; sie rät zu nichts (Kap. 1.2).
"""

from collections.abc import Iterable, Sequence
from dataclasses import dataclass
from datetime import date, timedelta
from decimal import Decimal
from typing import Final

from app.kern.geld import runde_auf_cent
from app.kern.zeit import monate_spaeter
from app.module.liquiditaet.db.modelle import Postenrichtung

VOLLE_MONATE: Final = 12


@dataclass(frozen=True, slots=True)
class Zahlung:
    """Eine Ein- oder Auszahlung an einem Tag; der Betrag ist positiv."""

    tag: date
    betrag: Decimal
    richtung: Postenrichtung
    herkunft: str
    quelle: str | None = None
    """Kennung der Quelle im Zahlungsplan; ohne: ein eigener Posten."""


@dataclass(frozen=True, slots=True)
class Schritt:
    """Eine Zahlung und der Stand danach; zusammen der Rechenweg."""

    zahlung: Zahlung
    stand: Decimal


@dataclass(frozen=True, slots=True)
class Wegzeile:
    """Zahlungen eines Monats mit gleicher Herkunft, Quelle und Richtung (Kap. 5.6 Nr. 4)."""

    von: date
    bis: date
    anzahl: int
    summe: Decimal
    richtung: Postenrichtung
    herkunft: str
    quelle: str | None
    stand: Decimal
    """Stand nach der letzten Zahlung, also mit allem, was dazwischen kam und ging."""


@dataclass(frozen=True, slots=True)
class Monatszeile:
    von: date
    bis: date
    voll: bool
    """Ein voller Kalendermonat; der Rest des laufenden zählt nicht zum Durchschnitt."""
    einnahmen: Decimal
    ausgaben: Decimal
    stand: Decimal
    """Stand am Ende von ``bis``."""

    @property
    def ueberschuss(self) -> Decimal:
        return self.einnahmen - self.ausgaben


@dataclass(frozen=True, slots=True)
class Vorschau:
    stichtag: date
    startbestand: Decimal
    monate: tuple[Monatszeile, ...]
    schritte: tuple[Schritt, ...]
    niedrigster: Decimal
    niedrigster_am: date
    niedrigster_ohne_puffer: Decimal
    """Niedrigster Stand abzüglich des Puffers; negativ heißt: Es reicht nur mit dem Puffer."""
    frei_je_monat: Decimal


def zeitraum(stichtag: date) -> tuple[date, date]:
    """Vom Tag nach dem Stichtag bis zum Ende des zwölften vollen Kalendermonats (Kap. 5.6)."""
    return (
        stichtag + timedelta(days=1),
        monate_spaeter(stichtag.replace(day=1), VOLLE_MONATE + 1) - timedelta(days=1),
    )


def rechne(
    *, stichtag: date, startbestand: Decimal, puffer: Decimal, zahlungen: Iterable[Zahlung]
) -> Vorschau:
    """Die Vorschau aus Startbestand und Zahlungen (Kap. 5.6 Nr. 2 bis 7).

    Raises:
        ValueError: bei einer Zahlung außerhalb des Zeitraums.
    """
    von, bis = zeitraum(stichtag)
    # An einem Tag zählen Ausgaben vor Einnahmen; so ist der niedrigste Stand der vorsichtige.
    geordnet = sorted(zahlungen, key=lambda z: (z.tag, z.richtung is Postenrichtung.EINNAHME))
    if geordnet and not (von <= geordnet[0].tag and geordnet[-1].tag <= bis):
        msg = "Eine Zahlung liegt außerhalb des Zeitraums der Vorschau."
        raise ValueError(msg)
    stand = niedrigster = startbestand
    niedrigster_am = stichtag
    schritte: list[Schritt] = []
    for zahlung in geordnet:
        einnahme = zahlung.richtung is Postenrichtung.EINNAHME
        stand += zahlung.betrag if einnahme else -zahlung.betrag
        schritte.append(Schritt(zahlung, stand))
        if stand < niedrigster:
            niedrigster, niedrigster_am = stand, zahlung.tag
    monate = _monate(stichtag, startbestand, schritte)
    return Vorschau(
        stichtag=stichtag,
        startbestand=startbestand,
        monate=monate,
        schritte=tuple(schritte),
        niedrigster=niedrigster,
        niedrigster_am=niedrigster_am,
        niedrigster_ohne_puffer=niedrigster - puffer,
        frei_je_monat=runde_auf_cent(
            sum((m.ueberschuss for m in monate if m.voll), Decimal(0)) / VOLLE_MONATE
        ),
    )


def fasse_zusammen(schritte: Iterable[Schritt]) -> tuple[Wegzeile, ...]:
    """Der Rechenweg zum Lesen: je Monat, Herkunft, Quelle und Richtung eine Zeile.

    Gerechnet ist da schon alles, Tag für Tag. Die Zeilen stehen in der Reihenfolge ihrer letzten
    Zahlung; so endet jeder Monat mit seinem Stand am Monatsende.
    """
    gruppen: dict[tuple[int, int, Postenrichtung, str | None, str], list[Schritt]] = {}
    for schritt in schritte:
        z = schritt.zahlung
        schluessel = (z.tag.year, z.tag.month, z.richtung, z.quelle, z.herkunft)
        # Neu ans Ende: Die Gruppe steht dort, wo ihre letzte Zahlung steht.
        gruppe = gruppen.pop(schluessel, [])
        gruppe.append(schritt)
        gruppen[schluessel] = gruppe
    return tuple(
        Wegzeile(
            von=gruppe[0].zahlung.tag,
            bis=gruppe[-1].zahlung.tag,
            anzahl=len(gruppe),
            summe=sum((s.zahlung.betrag for s in gruppe), Decimal(0)),
            richtung=richtung,
            herkunft=herkunft,
            quelle=quelle,
            stand=gruppe[-1].stand,
        )
        for (_, _, richtung, quelle, herkunft), gruppe in gruppen.items()
    )


def _monate(
    stichtag: date, startbestand: Decimal, schritte: Sequence[Schritt]
) -> tuple[Monatszeile, ...]:
    erster = stichtag.replace(day=1)
    zeilen: list[Monatszeile] = []
    stand = startbestand
    for nummer in range(VOLLE_MONATE + 1):
        von = monate_spaeter(erster, nummer)
        bis = monate_spaeter(erster, nummer + 1) - timedelta(days=1)
        if nummer == 0:
            if bis == stichtag:  # Der Stichtag ist der letzte Tag des Monats: kein Rest.
                continue
            von = stichtag + timedelta(days=1)
        summen = {richtung: Decimal(0) for richtung in Postenrichtung}
        for schritt in schritte:
            if von <= schritt.zahlung.tag <= bis:
                summen[schritt.zahlung.richtung] += schritt.zahlung.betrag
        einnahmen, ausgaben = summen[Postenrichtung.EINNAHME], summen[Postenrichtung.AUSGABE]
        stand += einnahmen - ausgaben
        zeilen.append(
            Monatszeile(
                von=von,
                bis=bis,
                voll=nummer > 0,
                einnahmen=einnahmen,
                ausgaben=ausgaben,
                stand=stand,
            )
        )
    return tuple(zeilen)
