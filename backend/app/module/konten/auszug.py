# SPDX-License-Identifier: AGPL-3.0-or-later
"""Was ein Kontoauszug an einem Konto ändert, vor dem Speichern berechnet (Fachkonzept Kap. 5.8,
8; E-68, E-76).

Vorschau und Einlesen nutzen denselben Plan. Er nennt mögliche Dubletten, Beginn, Anfangsbestand
und Stand heute, die Frage zum Tag des bekannten Stands und den Vergleich mit den Salden der
Datei. Geschrieben wird hier nichts.
"""

import uuid
from collections.abc import Collection, Sequence
from dataclasses import dataclass, field, replace
from datetime import date, timedelta
from decimal import Decimal
from enum import StrEnum
from typing import Final

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.kern.import_ import Dateisalden, Format, Richtung, Umsatz
from app.kern.sicherheit import Schluesselbund
from app.kern.zeit import heute
from app.module.konten.db import Bankkonto, Umsatzstand, UmsatzZeile
from app.module.konten.dubletten import (
    HOECHSTENS_TAGE,
    Bekannt,
    Glied,
    dublettenschluessel,
    finde_gleiche,
    ursprung,
)
from app.module.konten.fehler import EingabeUngueltigError, WaehrungPasstNichtError
from app.module.konten.konten import geprueft_betrag
from app.module.konten.stand import (
    Anfang,
    Fixpunkt,
    Tagesbetrag,
    angelegt_tag,
    berechne_anfang,
    fixpunkt_von,
    staende_am,
    tagesbetraege,
)
from app.module.konten.umsaetze import Umsatzangaben, pruefe_offen, umsatzdaten

HOECHSTENS_ZEILEN: Final = 5_000


@dataclass(frozen=True, slots=True)
class Auszug:
    """Gelesene Datei mit dem, was die Person dazu gewählt hat."""

    umsaetze: Sequence[Umsatz] = field(repr=False)
    dateiformat: Format
    salden: Dateisalden = field(default_factory=Dateisalden, repr=False)
    im_stand_enthalten: bool | None = None
    """Antwort zum Tag des bekannten Stands (Kap. 5.8, Nummer 6)."""
    stand_uebernehmen: bool = False
    """Schlusssaldo der Datei als bekannten Stand eintragen."""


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
class Planzeile:
    angaben: Umsatzangaben
    gleicht: uuid.UUID | int | None
    """Umsatz des Kontos oder Platz einer früheren Zeile dieser Datei, dem sie gleicht."""
    nach_stand: bool = False


@dataclass(frozen=True, slots=True)
class Plan:
    waehrung: str
    zeilen: tuple[Planzeile, ...]
    fixpunkt: Fixpunkt | None
    """Bekannter Stand nach dem Einlesen."""
    vorher: Lagebild
    nachher: Lagebild
    frage: Tagesfrage | None
    abweichung: Abweichung | None

    @property
    def von(self) -> date:
        return min(z.angaben.buchungstag for z in self.zeilen)

    @property
    def bis(self) -> date:
        return max(z.angaben.buchungstag for z in self.zeilen)

    @property
    def moegliche_dubletten(self) -> int:
        return sum(z.gleicht is not None for z in self.zeilen)


def plane(session: Session, bund: Schluesselbund, konto: Bankkonto, auszug: Auszug) -> Plan:
    """Raises:
    NichtMoeglichError: wenn das Konto geschlossen ist.
    WaehrungPasstNichtError: wenn die Datei eine andere Währung oder mehrere nennt.
    EingabeUngueltigError: ohne Umsätze, bei zu vielen, oder wenn der Stand aus der Datei
        gelten soll und sie keinen nennt.
    """
    pruefe_offen(konto)
    _pruefe_waehrung(konto, auszug)
    zeilen = _zeilen(session, bund, konto, auszug.umsaetze)
    vorhanden = tagesbetraege(session, konto.id)
    fixpunkt = fixpunkt_von(konto)
    rechnung = _Rechnung(fixpunkt, tuple(vorhanden), angelegt_tag(konto))
    vorher = rechnung.lagebild(())
    schluss = auszug.salden.schlusssaldo
    frage = None
    if auszug.stand_uebernehmen:
        if schluss is None:
            msg = "Die Datei nennt keinen Saldo. Lies sie ein, ohne den Stand zu übernehmen."
            raise EingabeUngueltigError(msg)
        # Alle Umsätze dieses Tages stecken im Schlusssaldo, auch die schon erfassten.
        rechnung = replace(
            rechnung,
            fixpunkt=Fixpunkt(schluss.tag, schluss.betrag, schluss.tag >= heute()),
            vorhanden=tuple(replace(u, nach_stand=False) for u in vorhanden),
        )
    elif fixpunkt is not None and fixpunkt.offen:
        nach_stand = session.scalars(
            select(UmsatzZeile.id).where(
                UmsatzZeile.bankkonto_id == konto.id, UmsatzZeile.nach_stand.is_(True)
            )
        ).all()
        zeilen, frage = _beantworte(rechnung, fixpunkt.tag, zeilen, auszug, nach_stand)
    return Plan(
        waehrung=konto.waehrung,
        zeilen=zeilen,
        fixpunkt=rechnung.fixpunkt,
        vorher=vorher,
        nachher=rechnung.lagebild(zeilen),
        frage=frage,
        abweichung=rechnung.vergleiche(zeilen, auszug.salden),
    )


def _pruefe_waehrung(konto: Bankkonto, auszug: Auszug) -> None:
    """Nennt die Datei keine Währung, gilt die des Kontos (Kap. 8, E-77)."""
    genannt = {u.waehrung for u in auszug.umsaetze} | {s.waehrung for s in auszug.salden.staende}
    waehrungen = sorted(w for w in genannt if w is not None)
    if set(waehrungen) - {konto.waehrung}:
        raise WaehrungPasstNichtError(konto.waehrung, waehrungen)


@dataclass(frozen=True, slots=True)
class _Rechnung:
    fixpunkt: Fixpunkt | None
    vorhanden: tuple[Tagesbetrag, ...]
    angelegt: date

    def _mit(self, zeilen: Sequence[Planzeile]) -> tuple[Anfang, list[Tagesbetrag]]:
        """Nur was zählt: Mögliche Dubletten bleiben draußen."""
        alle = [
            *self.vorhanden,
            *(
                Tagesbetrag(z.angaben.buchungstag, z.angaben.betrag, z.nach_stand)
                for z in zeilen
                if z.gleicht is None
            ),
        ]
        return berechne_anfang(self.fixpunkt, alle, ohne_umsatz=self.angelegt), alle

    def staende(self, zeilen: Sequence[Planzeile], tage: Sequence[date]) -> list[Decimal | None]:
        anfang, alle = self._mit(zeilen)
        return staende_am(anfang, alle, tage)

    def lagebild(self, zeilen: Sequence[Planzeile]) -> Lagebild:
        anfang, alle = self._mit(zeilen)
        [stand] = staende_am(anfang, alle, [heute()])
        return Lagebild(anfang.tag, anfang.betrag, stand or Decimal(0))

    def vergleiche(self, zeilen: Sequence[Planzeile], salden: Dateisalden) -> Abweichung | None:
        berechnet = self.staende(zeilen, [s.tag for s in salden.staende])
        for laut_datei, stand in zip(salden.staende, berechnet, strict=True):
            if stand is not None and stand != laut_datei.betrag:
                return Abweichung(laut_datei.tag, laut_datei.betrag, stand)
        return None


def _beantworte(
    rechnung: _Rechnung,
    tag: date,
    zeilen: tuple[Planzeile, ...],
    auszug: Auszug,
    nach_stand: Collection[uuid.UUID],
) -> tuple[tuple[Planzeile, ...], Tagesfrage | None]:
    """Welche Umsätze am Tag des bekannten Stands darin schon enthalten sind (Kap. 5.8,
    Nummern 6 und 7). Zuerst antwortet der Saldo der Datei, dann die Person.

    ``nach_stand`` sind die Umsätze des Kontos, die an diesem Tag erst nach dem Stand kamen.
    Stehen in der Datei für den Tag nur mögliche Dubletten, gilt für sie dasselbe wie für den
    Umsatz, dem sie gleichen.
    """
    stellen = [i for i, z in enumerate(zeilen) if z.angaben.buchungstag == tag]
    neue = [i for i in stellen if zeilen[i].gleicht is None]
    if not neue:
        spaeter: set[int] = set()
        for i in stellen:
            gleicht = zeilen[i].gleicht
            if gleicht in (spaeter if isinstance(gleicht, int) else nach_stand):
                spaeter.add(i)
        return _markiere(zeilen, spaeter), None
    if auszug.salden.neueste_zuerst:
        stellen.reverse()
    enthalten = _antwort_der_datei(rechnung, stellen, zeilen, auszug.salden)
    antwort = Antwort.DATEI
    if enthalten is None:
        antwort = Antwort.OFFEN if auszug.im_stand_enthalten is None else Antwort.PERSON
        enthalten = 0 if auszug.im_stand_enthalten is False else len(stellen)
    danach = set(stellen[enthalten:])
    frage = Tagesfrage(tag, len(neue), sum(i not in danach for i in neue), antwort)
    return _markiere(zeilen, danach), frage


def _antwort_der_datei(
    rechnung: _Rechnung,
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
            stand += zeilen[stellen[enthalten - 1]].angaben.betrag
    return None


def _markiere(zeilen: tuple[Planzeile, ...], danach: Collection[int]) -> tuple[Planzeile, ...]:
    return tuple(replace(z, nach_stand=i in danach) for i, z in enumerate(zeilen))


def _zeilen(
    session: Session, bund: Schluesselbund, konto: Bankkonto, umsaetze: Sequence[Umsatz]
) -> tuple[Planzeile, ...]:
    if not umsaetze:
        msg = "Die Datei enthält keine Umsätze. Wähle beim Export einen längeren Zeitraum."
        raise EingabeUngueltigError(msg)
    if len(umsaetze) > HOECHSTENS_ZEILEN:
        msg = (
            f"Die Datei enthält mehr als {HOECHSTENS_ZEILEN:_} Umsätze. Teile den Zeitraum auf"
            " mehrere Dateien auf."
        ).replace("_", ".")
        raise EingabeUngueltigError(msg)
    alle = [
        _angaben(umsatz, position, konto.waehrung)
        for position, umsatz in enumerate(umsaetze, start=1)
    ]
    tage = [a.buchungstag for a in alle]
    gleiche = finde_gleiche(
        [
            dublettenschluessel(a.buchungstag, a.betrag, a.gegen_iban, a.verwendungszweck)
            for a in alle
        ],
        _bekannte(session, bund, konto, min(tage), max(tage)),
    )
    return tuple(Planzeile(a, g) for a, g in zip(alle, gleiche, strict=True))


def glieder_von(session: Session, konto_id: uuid.UUID) -> dict[uuid.UUID, Glied]:
    """Stand und Verweis aller Umsätze eines Kontos."""
    return {
        umsatz_id: Glied(Umsatzstand(stand), gleicht_id, import_id)
        for umsatz_id, stand, gleicht_id, import_id in session.execute(
            select(
                UmsatzZeile.id, UmsatzZeile.stand, UmsatzZeile.gleicht_id, UmsatzZeile.import_id
            ).where(UmsatzZeile.bankkonto_id == konto_id)
        )
    }


def _bekannte(
    session: Session, bund: Schluesselbund, konto: Bankkonto, von: date, bis: date
) -> list[Bekannt]:
    """Umsätze des Kontos, denen eine Zeile aus dem Zeitraum gleichen kann.

    Eine bestätigte Dublette gehört dazu: Sonst zählte dieselbe Zeile beim nächsten Auszug doch
    noch neben dem Umsatz, den die Person von Hand erfasst hat.
    """
    glieder = glieder_von(session, konto.id)
    gegenueber = {
        g.gleicht_id
        for g in glieder.values()
        if g.import_id is not None and g.stand is not Umsatzstand.STORNIERT
    }
    rand = timedelta(days=HOECHSTENS_TAGE)
    ergebnis: list[Bekannt] = []
    for zeile in session.scalars(
        select(UmsatzZeile)
        .where(
            UmsatzZeile.bankkonto_id == konto.id,
            UmsatzZeile.buchungstag.between(von - rand, bis + rand),
        )
        .order_by(UmsatzZeile.angelegt_am, UmsatzZeile.position, UmsatzZeile.id)
    ):
        steht_fuer = ursprung(zeile.id, glieder)
        if steht_fuer is None:
            continue
        d = umsatzdaten(bund, zeile, eigen=True, waehrung=konto.waehrung)
        ergebnis.append(
            Bekannt(
                id=zeile.id,
                ursprung=steht_fuer,
                schluessel=dublettenschluessel(
                    d.buchungstag, d.betrag, d.gegen_iban, d.verwendungszweck
                ),
                gebucht=d.stand is Umsatzstand.GEBUCHT,
                importiert=zeile.import_id is not None,
                gegenueber=zeile.id in gegenueber,
            )
        )
    return ergebnis


def _angaben(umsatz: Umsatz, position: int, waehrung: str) -> Umsatzangaben:
    try:
        geprueft_betrag(umsatz.betrag, waehrung)
        return Umsatzangaben(
            buchungstag=umsatz.buchungstag,
            valuta=umsatz.valuta,
            betrag=-umsatz.betrag if umsatz.richtung is Richtung.BELASTUNG else umsatz.betrag,
            gegenueber=umsatz.gegen_name,
            gegen_iban=umsatz.gegen_iban,
            verwendungszweck=umsatz.verwendungszweck,
        )
    except EingabeUngueltigError as fehler:
        msg = f"Umsatz Nr. {position}: {fehler}"
        raise EingabeUngueltigError(msg) from fehler
