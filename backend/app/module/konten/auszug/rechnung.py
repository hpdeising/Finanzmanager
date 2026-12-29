# SPDX-License-Identifier: AGPL-3.0-or-later
"""Anfangsbestand, Stand und Tagesfrage, bevor ein Auszug gespeichert ist (Fachkonzept Kap. 5.8,
8; E-68, E-76).

Reine Rechnung ohne Datenbank, je Konto samt seinen Töpfen.
"""

import uuid
from collections.abc import Collection, Sequence
from dataclasses import dataclass, field, replace
from datetime import date
from decimal import Decimal
from enum import StrEnum

from app.kern.import_ import Dateisalden
from app.kern.zeit import heute
from app.module.konten.auszug.datei import Dateizeile, Ort
from app.module.konten.db import Umsatzstand
from app.module.konten.stand import Anfang, Fixpunkt, Tagesbetrag, berechne_anfang, staende_am


class Art(StrEnum):
    """Was mit einer Zeile der Datei geschieht."""

    NEU = "neu"
    BEKANNT = "bekannt"
    """Schon übernommen; es bleibt alles, wie es ist."""
    STORNIERT = "storniert"
    """Schon übernommen und dann storniert."""
    NACHTRAG = "nachtrag"
    """Aus einem früheren freien Import: Ihr Umsatz bekommt nur das Merkmal."""
    UMZUG = "umzug"
    """Ihr Umsatz wird storniert und an der richtigen Stelle neu gebucht."""


@dataclass(frozen=True, slots=True)
class Bestandsumsatz:
    """Ein Umsatz, der schon gespeichert ist, soweit der Plan ihn braucht."""

    id: uuid.UUID
    konto_id: uuid.UUID
    tag: date
    betrag: Decimal = field(repr=False)
    stand: Umsatzstand
    nach_stand: bool
    mit_merkmal: bool = False
    """Aus einer Vorlage."""


@dataclass(frozen=True, slots=True)
class Planzeile:
    zeile: Dateizeile
    ort: Ort
    """Konto oder Topf, in dem der Umsatz danach steht."""
    art: Art = Art.NEU
    bestand: Bestandsumsatz | None = None
    gleicht: uuid.UUID | int | None = None
    """Umsatz des Kontos oder Platz einer früheren Zeile dieses Kontos, dem sie gleicht."""
    nach_stand: bool = False
    moeglich: tuple[Ort, ...] | None = None
    """Vorschläge, wenn der Topf nicht eindeutig ist."""
    wie_gespeichert: bool = False
    """Tag und Betrag gelten, wie sie gespeichert sind; die Person kann sie korrigiert haben."""

    @property
    def zaehlt_neu(self) -> bool:
        return self.art is Art.NEU and self.gleicht is None

    @property
    def tag(self) -> date:
        if self.wie_gespeichert and self.bestand is not None:
            return self.bestand.tag
        return self.zeile.angaben.buchungstag

    @property
    def betrag(self) -> Decimal:
        if self.wie_gespeichert and self.bestand is not None:
            return self.bestand.betrag
        return self.zeile.angaben.betrag


class Antwort(StrEnum):
    """Woher die Antwort kommt, ob Umsätze am Tag des bekannten Stands darin enthalten sind."""

    OFFEN = "offen"
    PERSON = "person"
    DATEI = "datei"


@dataclass(frozen=True, slots=True)
class Tagesfrage:
    """Neue Umsätze am Tag des bekannten Stands; ohne Antwort gelten sie vorerst als enthalten."""

    tag: date
    umsaetze: int
    enthalten: int
    antwort: Antwort


@dataclass(frozen=True, slots=True)
class Lagebild:
    """Beginn, Anfangsbestand und Stand heute; vor dem Beginn gibt es keinen Stand."""

    anfang_am: date
    anfangsbestand: Decimal
    stand_heute: Decimal


@dataclass(frozen=True, slots=True)
class Abweichung:
    """Erster Tag, an dem ein Saldo der Datei nicht zum berechneten Stand passt."""

    tag: date
    laut_datei: Decimal
    berechnet: Decimal

    @property
    def differenz(self) -> Decimal:
        return self.laut_datei - self.berechnet


@dataclass(frozen=True, slots=True)
class Rechnung:
    """``vorhanden`` sind die Umsätze, die außer den neuen Zeilen zählen."""

    fixpunkt: Fixpunkt | None
    vorhanden: tuple[Tagesbetrag, ...]
    angelegt: date

    def mit(self, zeilen: Sequence[Planzeile]) -> tuple[Anfang, list[Tagesbetrag]]:
        """Nur was zählt: Mögliche Dubletten bleiben draußen."""
        alle = [
            *self.vorhanden,
            *(Tagesbetrag(z.tag, z.betrag, z.nach_stand) for z in zeilen if z.zaehlt_neu),
        ]
        return berechne_anfang(self.fixpunkt, alle, ohne_umsatz=self.angelegt), alle

    def staende(self, zeilen: Sequence[Planzeile], tage: Sequence[date]) -> list[Decimal | None]:
        anfang, alle = self.mit(zeilen)
        return staende_am(anfang, alle, tage)

    def lagebild(self, zeilen: Sequence[Planzeile]) -> Lagebild:
        anfang, alle = self.mit(zeilen)
        [stand] = staende_am(anfang, alle, [heute()])
        return Lagebild(anfang.tag, anfang.betrag, stand or Decimal(0))

    def vergleiche(self, zeilen: Sequence[Planzeile], salden: Dateisalden) -> Abweichung | None:
        berechnet = self.staende(zeilen, [s.tag for s in salden.staende])
        for laut_datei, stand in zip(salden.staende, berechnet, strict=True):
            if stand is not None and stand != laut_datei.betrag:
                return Abweichung(laut_datei.tag, laut_datei.betrag, stand)
        return None


def beantworte(
    rechnung: Rechnung,
    tag: date,
    zeilen: tuple[Planzeile, ...],
    salden: Dateisalden,
    im_stand_enthalten: bool | None,
    nach_stand: Collection[uuid.UUID],
) -> tuple[tuple[Planzeile, ...], Tagesfrage | None]:
    """Welche Umsätze am Tag des bekannten Stands darin schon enthalten sind (Kap. 5.8,
    Nummern 6 und 7). Zuerst antwortet der Saldo der Datei, dann die Person.

    ``nach_stand`` sind die Umsätze des Kontos, die an diesem Tag erst nach dem Stand kamen.
    Stehen in der Datei für den Tag nur mögliche Dubletten, gilt für sie dasselbe wie für den
    Umsatz, dem sie gleichen.
    """
    stellen = [i for i, z in enumerate(zeilen) if z.tag == tag and z.art is Art.NEU]
    neue = [i for i in stellen if zeilen[i].gleicht is None]
    if not neue:
        spaeter: set[int] = set()
        for i in stellen:
            gleicht = zeilen[i].gleicht
            if gleicht in (spaeter if isinstance(gleicht, int) else nach_stand):
                spaeter.add(i)
        return _markiere(zeilen, spaeter), None
    if salden.neueste_zuerst:
        stellen.reverse()
    enthalten = _antwort_der_datei(rechnung, stellen, zeilen, salden)
    antwort = Antwort.DATEI
    if enthalten is None:
        antwort = Antwort.OFFEN if im_stand_enthalten is None else Antwort.PERSON
        enthalten = 0 if im_stand_enthalten is False else len(stellen)
    danach = set(stellen[enthalten:])
    frage = Tagesfrage(tag, len(neue), sum(i not in danach for i in neue), antwort)
    return _markiere(zeilen, danach), frage


def beantworte_fonds(
    rechnung: Rechnung,
    tag: date,
    zeilen: tuple[Planzeile, ...],
    im_stand_enthalten: bool | None,
    nach_stand: Collection[uuid.UUID],
) -> tuple[tuple[Planzeile, ...], Tagesfrage | None]:
    """Wie ``beantworte`` für einen Geldmarktfonds, dessen Datei keinen Saldo nennt (Kap. 5.11,
    Nummer 9; E-84). Ergeben die Umsätze mit einer der beiden Antworten genau den bekannten Stand,
    ist sie richtig, und es gibt keine Frage."""
    ohne = Dateisalden()
    for enthalten in (False, True):
        geordnet, _ = beantworte(rechnung, tag, zeilen, ohne, enthalten, nach_stand)
        anfang, _ = rechnung.mit(geordnet)
        if not anfang.betrag:
            return geordnet, None
    return beantworte(rechnung, tag, zeilen, ohne, im_stand_enthalten, nach_stand)


def weicht_ab(
    vorher: Lagebild, nachher: Lagebild, zeilen: Sequence[Planzeile], bekannt_am: date
) -> bool:
    """Ob neue Umsätze eines Geldmarktfonds nicht zu seinem bekannten Stand passen (Kap. 5.11,
    Nummer 9; E-84): Sie fallen in die Zeit, für die er schon galt, oder ergeben mehr als ihn.
    Ältere verschieben nur den Beginn."""
    if not nachher.anfangsbestand:
        return False
    if nachher.anfangsbestand < 0 <= vorher.anfangsbestand:
        return True
    dazu = (
        z.betrag
        for z in zeilen
        if z.zaehlt_neu and not z.nach_stand and vorher.anfang_am <= z.tag <= bekannt_am
    )
    return bool(sum(dazu, Decimal(0)))


def _antwort_der_datei(
    rechnung: Rechnung,
    stellen: Sequence[int],
    zeilen: tuple[Planzeile, ...],
    salden: Dateisalden,
) -> int | None:
    """Wie viele Umsätze des Tages, der Reihe nach, im bekannten Stand enthalten sind, damit der
    berechnete Stand zum Schlusssaldo passt; ``None``, wenn keine Zahl passt.

    Zählt ein Umsatz nicht als enthalten, steigen Anfangsbestand und jeder Tagesstand um seinen
    Betrag. Ohne bekannte Reihenfolge gibt es nur alle oder keinen.
    """
    schluss = salden.schlusssaldo
    if schluss is None:
        return None
    [stand] = rechnung.staende(zeilen, [schluss.tag])
    if stand is None:
        return None
    for enthalten in range(len(stellen), -1, -1):
        if stand == schluss.betrag and (
            salden.neueste_zuerst is not None or enthalten in (0, len(stellen))
        ):
            return enthalten
        if enthalten and zeilen[stellen[enthalten - 1]].gleicht is None:
            stand += zeilen[stellen[enthalten - 1]].betrag
    return None


def _markiere(zeilen: tuple[Planzeile, ...], danach: Collection[int]) -> tuple[Planzeile, ...]:
    return tuple(replace(z, nach_stand=i in danach) for i, z in enumerate(zeilen))
