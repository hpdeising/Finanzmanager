# SPDX-License-Identifier: AGPL-3.0-or-later
"""Auswertungen über alle Akten für das Dashboard (Fachkonzept Kap. 10).

Grundlage ist je Akte der Stand zum Stichtag (``Aktenstand``): Berechnung (Kap. 5.2, 5.3),
Fristen (Kap. 5.4) und Status (Kap. 6). Eine Akte ohne Berechnung, etwa weil Stammdaten
fehlen, zählt als „nicht berechnet“ und fließt in keine Summe ein. Gespeichert wird nichts.
"""

import uuid
from collections import Counter
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import date, timedelta
from decimal import Decimal
from enum import StrEnum
from typing import Final

from app.kern.geld import runde_auf_cent, schneide_ab, teile
from app.module.verbindlichkeiten.berechnung import Ergebnis
from app.module.verbindlichkeiten.domain import Aktenparameter, Ereignistyp, Zahltag, Zahlung
from app.module.verbindlichkeiten.fristen import Frist, Fristart
from app.module.verbindlichkeiten.status import Aufgabe, Merkmal, Status, Statusergebnis

HUNDERT: Final = Decimal(100)
# „Pro Monat“ heißt hier: 30 Zinstage beim heutigen Stand (Annahme, siehe zinszuwachs_pro_monat).
MONAT_IN_TAGEN: Final = 30
NULL: Final = Decimal("0.00")


@dataclass(frozen=True, slots=True)
class Akteninfo:
    """Was ein Widget zur Akte zeigt und verlinkt."""

    id: uuid.UUID
    glaeubiger_name: str
    aktenzeichen: str | None


@dataclass(frozen=True, slots=True)
class Aktenstand:
    """Stand einer Akte zum Stichtag; ``ergebnis`` und ``status`` fehlen, wenn nicht berechenbar.

    ``zahlungen`` sind die nicht stornierten Zahlungen der Akte, auch solche nach dem Stichtag;
    ``laufende_rate`` ist die Rate des Ratenplans, der am Stichtag läuft (Entscheidung vom
    29.11.2026); ``vergleichsrate`` die Rate eines am Stichtag vereinbarten Vergleichs (E-58).
    ``erledigt_uebernommen``: Die Akte ist zum Stichtag als erledigte Forderung übernommen und
    geschlossen (E-65).
    """

    stichtag: date
    akte: Akteninfo
    parameter: Aktenparameter
    zahlungen: tuple[Zahlung, ...]
    ergebnis: Ergebnis | None
    fristen: tuple[Frist, ...]
    status: Statusergebnis | None
    laufende_rate: Decimal | None
    vergleichsrate: Decimal | None
    erledigt_uebernommen: bool = False


# --- Restschuld --------------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class Restschuldsumme:
    hauptforderung: Decimal
    zinsen: Decimal
    kosten: Decimal
    gesamt: Decimal
    nicht_berechnet: int
    nebenforderung: Decimal = NULL
    """Nicht aufgeteilte Nebenforderungen (E-65)."""


def summe_restschuld(staende: Sequence[Aktenstand]) -> Restschuldsumme:
    """Restschuld über alle Akten, aufgeteilt in Hauptforderung, Zinsen, Kosten und nicht
    aufgeteilte Nebenforderungen (Kap. 10, E-65).

    Eine als erledigt übernommene Akte zählt nicht (E-65).
    """
    zaehlend = [s for s in staende if not s.erledigt_uebernommen]
    berechnet = [s.ergebnis for s in zaehlend if s.ergebnis is not None]
    hauptforderung = sum((e.hauptforderung for e in berechnet), NULL)
    zinsen = sum((e.zinsen for e in berechnet), NULL)
    kosten = sum((e.kosten for e in berechnet), NULL)
    nebenforderung = sum((e.nebenforderung for e in berechnet), NULL)
    return Restschuldsumme(
        hauptforderung,
        zinsen,
        kosten,
        hauptforderung + zinsen + kosten + nebenforderung,
        len(zaehlend) - len(berechnet),
        nebenforderung,
    )


# --- Fristen -----------------------------------------------------------------------------------


class Ampel(StrEnum):
    GRUEN = "gruen"
    GELB = "gelb"
    ROT = "rot"


@dataclass(frozen=True, slots=True)
class Fristeintrag:
    akte: Akteninfo
    frist: Frist
    ampel: Ampel
    tage_bis: int


def ampel(frist: Frist, heute: date) -> Ampel:
    """Ampel aus den Warnstufen der Frist (Kap. 5.4); Regel in ``ampel_aus_warnstufen``."""
    return ampel_aus_warnstufen(frist.ende, frist.warnstufen, heute)


def ampel_aus_warnstufen(ende: date, stufen: Sequence[date], heute: date) -> Ampel:
    """Ampel aus dem letzten Tag und den aufsteigenden Warnstufen (Kap. 5.4, Kap. 10).

    Gelb ab der ersten Warnstufe, rot ab der zweiten und immer ab dem letzten Tag. Hat etwas
    nur eine Warnstufe (Information, auch die Verjährung), bleibt es bis zum letzten Tag gelb.
    Rot schon ab der zweiten statt erst ab der letzten Warnstufe schützt den Schuldner (E-36):
    Bei einer Notfrist sind das drei Tage statt einem. Dieselbe Regel gilt für die Fristen im
    Dashboard und für die Verjährung an der Akte.
    """
    if heute >= ende or (len(stufen) >= 2 and heute >= stufen[1]):
        return Ampel.ROT
    if stufen and heute >= stufen[0]:
        return Ampel.GELB
    return Ampel.GRUEN


def naechste_fristen(
    staende: Sequence[Aktenstand], heute: date, anzahl: int = 10
) -> list[Fristeintrag]:
    """Fristen, die heute oder später enden; Notfristen stehen immer oben (Kap. 10)."""
    offen = [
        Fristeintrag(s.akte, f, ampel(f, heute), (f.ende - heute).days)
        for s in staende
        for f in s.fristen
        if f.ende >= heute
    ]
    offen.sort(key=lambda e: (e.frist.art is not Fristart.NOTFRIST, e.frist.ende, e.frist.name))
    return offen[:anzahl]


# --- Zinszuwachs -------------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class Zinszuwachs:
    akte: Akteninfo
    betrag: Decimal


@dataclass(frozen=True, slots=True)
class Zinszuwachssumme:
    """Summe über alle berechneten Akten; ``je_akte`` nur Akten mit Zinszuwachs über 0,00 €."""

    gesamt: Decimal
    je_akte: tuple[Zinszuwachs, ...]
    nicht_berechnet: int


def zinszuwachs_pro_monat(ergebnis: Ergebnis, heute: date) -> Decimal:
    """Zinsen, die beim heutigen Stand in 30 Tagen auflaufen (Kap. 10, Annahme).

    Je Bestandteil zählt der Abschnitt, der den heutigen Tag enthält: Basis x Jahressatz x
    30 / Tagesbasis (Kap. 5.2 Schritt 4), ohne Zwischenrundung, für die Akte auf Cent gerundet.
    Künftige Zahlungen, Satzwechsel und Teilungen bleiben außer Betracht.
    """
    exakt = sum(
        (
            teile(a.basis * a.satz * MONAT_IN_TAGEN, HUNDERT * a.tagesbasis)
            for a in ergebnis.abschnitte
            if a.von <= heute <= a.bis
        ),
        Decimal(0),
    )
    return runde_auf_cent(exakt)


def zinszuwachs(staende: Sequence[Aktenstand], heute: date) -> Zinszuwachssumme:
    """Zinszuwachs pro Monat über alle Akten (Kap. 10); die Summe der je Akte gerundeten Werte.

    Je Akte stehen nur Akten, bei denen Zinsen laufen, also mit einem Betrag über 0,00 €
    (Festlegung vom 21.12.2026); eine Akte ohne Berechnung fehlt in der Summe und wird gezählt.
    """
    alle = tuple(
        Zinszuwachs(s.akte, zinszuwachs_pro_monat(s.ergebnis, heute))
        for s in staende
        if s.ergebnis is not None
    )
    return Zinszuwachssumme(
        gesamt=sum((z.betrag for z in alle), NULL),
        je_akte=tuple(z for z in alle if z.betrag > NULL),
        nicht_berechnet=sum(1 for s in staende if s.ergebnis is None),
    )


# --- Raten -------------------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class Ratenstand:
    """Fortschritt einer Akte: ``fortschritt`` in ganzen Prozent, abgeschnitten (Annahme)."""

    akte: Akteninfo
    gezahlt: Decimal
    restschuld: Decimal
    fortschritt: int
    laufende_rate: Decimal | None
    vergleichsrate: Decimal | None
    deckt_zinszuwachs_nicht: bool


def _bis_stichtag(stand: Aktenstand) -> list[Zahlung]:
    """Zahlungen bis zum Stichtag, nach Wertstellung; spätere zählen nicht (Kap. 5.2)."""
    return sorted((z for z in stand.zahlungen if z.datum <= stand.stichtag), key=lambda z: z.datum)


def deckt_zinszuwachs_nicht(stand: Aktenstand) -> bool:
    """Warnung aus Kap. 5.3: Ist eine Rate kleiner als der Zinszuwachs seit der vorigen Rate,
    sinkt die Hauptforderung nie.

    Verglichen wird die letzte Zahlung mit den Zinsen der Abschnitte zwischen der vorigen und
    ihr. Die Abschnitte teilen an jeder Zahlung (E-30, E-32): bei ``zahltag = alter_betrag``
    am Folgetag, sonst am Zahltag. Ohne vorige Zahlung gibt es keine Warnung.
    """
    if stand.ergebnis is None:
        return False
    zahlungen = _bis_stichtag(stand)
    if len(zahlungen) < 2:
        return False
    vorige, letzte = zahlungen[-2], zahlungen[-1]
    schritt = timedelta(days=1 if stand.parameter.zahltag is Zahltag.ALTER_BETRAG else 0)
    beginn, ende = vorige.datum + schritt, letzte.datum + schritt
    zins = sum(
        (a.zins_exakt for a in stand.ergebnis.abschnitte if beginn <= a.von and a.bis < ende),
        Decimal(0),
    )
    return letzte.betrag < runde_auf_cent(zins)


def raten(staende: Sequence[Aktenstand]) -> list[Ratenstand]:
    """Fortschritt je Akte mit Zahlungen, laufendem Ratenplan oder vereinbartem Vergleich mit
    Rate (Kap. 10, E-58).

    Fortschritt ist der Anteil des Gezahlten an Gezahltem und Restschuld zum Stichtag.
    """
    eintraege: list[Ratenstand] = []
    for s in staende:
        if s.ergebnis is None:
            continue
        zahlungen = _bis_stichtag(s)
        if not zahlungen and s.laufende_rate is None and s.vergleichsrate is None:
            continue
        gezahlt = sum((z.betrag for z in zahlungen), NULL)
        restschuld = s.ergebnis.gesamt
        gesamt = gezahlt + restschuld
        fortschritt = int(schneide_ab(teile(gezahlt * HUNDERT, gesamt), 0)) if gesamt > 0 else 0
        eintraege.append(
            Ratenstand(
                s.akte,
                gezahlt,
                restschuld,
                fortschritt,
                s.laufende_rate,
                s.vergleichsrate,
                deckt_zinszuwachs_nicht(s),
            )
        )
    return eintraege


# --- Status und Nachwirkung --------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class Statusverteilung:
    anzahl: dict[Status, int]
    nicht_berechnet: int


def verteilung_nach_status(staende: Sequence[Aktenstand]) -> Statusverteilung:
    """Akten nach Status (Kap. 10), in der Reihenfolge des Lebenszyklus (Kap. 6)."""
    zaehler = Counter(s.status.status for s in staende if s.status is not None)
    anzahl = {status: zaehler[status] for status in Status if zaehler[status]}
    return Statusverteilung(anzahl, sum(1 for s in staende if s.status is None))


@dataclass(frozen=True, slots=True)
class OffeneAufgabe:
    akte: Akteninfo
    aufgabe: Aufgabe


@dataclass(frozen=True, slots=True)
class Loeschdatum:
    akte: Akteninfo
    tag: date
    norm: str


@dataclass(frozen=True, slots=True)
class Nachwirkung:
    aufgaben: tuple[OffeneAufgabe, ...]
    loeschdaten: tuple[Loeschdatum, ...]


def nachwirkung(staende: Sequence[Aktenstand]) -> Nachwirkung:
    """Offene Nachwirkungs-Aufgaben und Löschdaten (Kap. 6, 10).

    Löschdatum ist das Ende der Eintragung im Schuldnerverzeichnis von Amts wegen (§ 882e
    Abs. 1 ZPO), solange die Akte eingetragen ist. Löschdaten der Auskunfteien sind
    zurückgestellt (Kap. 5.4); sie erscheinen als Aufgabe ohne Datum.
    """
    aufgaben = tuple(
        OffeneAufgabe(s.akte, a)
        for s in staende
        if s.status is not None
        for a in s.status.aufgaben
        if a.erledigt_am is None
    )
    loeschdaten = tuple(
        sorted(
            (
                Loeschdatum(s.akte, f.ende, f.norm)
                for s in staende
                if s.status is not None
                and Merkmal.SCHULDNERVERZEICHNIS_EINGETRAGEN in s.status.merkmale
                for f in s.fristen
                if f.ausloeser.typ is Ereignistyp.EINTRAGUNGSANORDNUNG
                and f.art is Fristart.INFORMATION
            ),
            key=lambda eintrag: eintrag.tag,
        )
    )
    return Nachwirkung(aufgaben, loeschdaten)
