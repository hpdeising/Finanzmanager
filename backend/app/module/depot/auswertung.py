# SPDX-License-Identifier: AGPL-3.0-or-later
"""Ein Depot auswerten: Kennzahlen, Anteile, Erträge, Ziel und Grenze (Fachkonzept Kap. 5.7; E-82).

Reine Rechnung auf dem Stand, den ``inhalt.lade`` liefert. Das Programm nennt, was ist, und rät zu
nichts. Die Nummern beziehen sich auf den Block „Auswerten“ in Kap. 5.7.
"""

import uuid
from collections import defaultdict
from collections.abc import Collection, Iterable, Sequence
from dataclasses import dataclass, field
from datetime import date, timedelta
from decimal import Decimal
from typing import Final

from app.kern.geld import multipliziere, runde, runde_auf_cent, runde_stueck, schneide_ab, teile
from app.kern.zeit import monate_spaeter
from app.module.depot.bestand import HUNDERT, NULL, Vorgangsart, Wertpapierart
from app.module.depot.inhalt import Depot, Position, Vorgangsdaten

ZWOELF: Final = Decimal(12)
_AB_HIER_HUNDERTER: Final = Decimal(1000)


@dataclass(frozen=True, slots=True)
class Prozent:
    """``genau`` hat acht Nachkommastellen und dient zum Sortieren und Zeichnen, ``anzeige`` eine
    (Nr. 16)."""

    genau: Decimal = field(repr=False)
    anzeige: Decimal = field(repr=False)


def prozent(zaehler: Decimal, nenner: Decimal | None) -> Prozent | None:
    """``zaehler`` durch ``nenner`` in Prozent; ``None``, wenn es keinen positiven Nenner gibt."""
    if nenner is None or nenner <= 0:
        return None
    wert = teile(multipliziere(zaehler, HUNDERT), nenner)
    return Prozent(runde_stueck(wert), runde(wert, 1))


@dataclass(frozen=True, slots=True)
class Ausschuettung:
    """Ausschüttungen nach Gebühr und Steuer und der Betrag davor (Nr. 2)."""

    angekommen: Decimal = field(default=NULL, repr=False)
    davor: Decimal = field(default=NULL, repr=False)

    def __add__(self, andere: "Ausschuettung") -> "Ausschuettung":
        return Ausschuettung(self.angekommen + andere.angekommen, self.davor + andere.davor)

    @property
    def im_monat(self) -> "Ausschuettung":
        """Ein Zwölftel, auf Cent gerundet (Nr. 10)."""
        return Ausschuettung(*(runde_auf_cent(teile(w, ZWOELF)) for w in self.beide))

    @property
    def in_vollen_euro(self) -> "Ausschuettung":
        """Für die Zahl über einer Säule (Nr. 16)."""
        return Ausschuettung(*(runde(w, 0) for w in self.beide))

    @property
    def beide(self) -> tuple[Decimal, Decimal]:
        return self.angekommen, self.davor


@dataclass(frozen=True, slots=True)
class Ertragssatz:
    """Ausschüttungen der zwölf Monate durch Kurswert oder Einstand."""

    angekommen: Prozent
    davor: Prozent


def _satz(summe: Ausschuettung, nenner: Decimal | None) -> Ertragssatz | None:
    angekommen, davor = (prozent(w, nenner) for w in summe.beide)
    return None if angekommen is None or davor is None else Ertragssatz(angekommen, davor)


@dataclass(frozen=True, slots=True)
class Zeile:
    """Was zu einer Position des Bestands gerechnet wird (Nr. 4, 5, 14)."""

    position: Position = field(repr=False)
    anteil: Prozent | None
    gewinn_prozent: Prozent | None
    schnitt: Decimal | None = field(repr=False)
    """Einstand je Stück, bei einer Anleihe in Prozent des Nennwerts."""
    ausschuettungen: Ausschuettung
    ertrag_kurswert: Ertragssatz | None
    ertrag_einstand: Ertragssatz | None
    zusammen: Ausschuettung | None
    """Nicht realisierter Gewinn plus alle Ausschüttungen bis zum Stichtag."""
    ueber_grenze: bool

    @property
    def wertpapier_id(self) -> uuid.UUID:
        return self.position.wertpapier.id


@dataclass(frozen=True, slots=True)
class Summe:
    """Summe über Zeilen des Bestands. Einstand und Gewinn zählen nur, was einen Kurs und einen
    bekannten Einstand hat (Nr. 3)."""

    kurswert: Decimal | None = field(repr=False)
    """``None``, wenn keine der Zeilen einen Kurs hat."""
    anteil: Prozent | None
    einstand: Decimal | None = field(repr=False)
    gewinn: Decimal | None = field(repr=False)
    gewinn_prozent: Prozent | None
    ausschuettungen: Ausschuettung


@dataclass(frozen=True, slots=True)
class Jahresertrag:
    """Ausschüttungen eines Kalenderjahres, ``monate`` von Januar bis Dezember."""

    jahr: int
    monate: tuple[Ausschuettung, ...]

    @property
    def monate_rund(self) -> tuple[Ausschuettung, ...]:
        return tuple(m.in_vollen_euro for m in self.monate)

    @property
    def summe(self) -> Ausschuettung:
        return sum(self.monate, Ausschuettung())


@dataclass(frozen=True, slots=True)
class Zielstand:
    """Wo das Depot beim Ziel im Monat steht (Nr. 11, 12)."""

    erreicht: int
    """In ganzen Prozent, abgeschnitten."""
    ueberschlag: Decimal | None = field(repr=False)
    """Kurswert, der beim heutigen Ertrag zum Ziel gehört, ohne Kursänderung."""
    ertrag: Prozent | None
    """Der heutige Ertrag, mit dem der Überschlag rechnet."""


@dataclass(frozen=True, slots=True)
class Auswertung:
    beginn: date
    """Der erste Tag der zwölf Monate bis zum Stichtag (Nr. 1)."""
    erster_vorgang: date | None
    zeilen: tuple[Zeile, ...]
    summe: Summe
    """Über alle Zeilen."""
    groesster: Zeile | None
    """Das Wertpapier mit dem größten Anteil."""
    ausschuettungen: Ausschuettung
    """Des ganzen Depots, auch von Wertpapieren, die nicht mehr im Bestand sind."""
    nicht_mehr: Ausschuettung
    """Davon die der Wertpapiere, die nicht mehr im Bestand sind (Nr. 15)."""
    nicht_mehr_anzahl: int
    vorjahr: Ausschuettung | None
    """Des Kalenderjahres vor dem Stichtag; ``None``, wenn es bis zu dessen Ende keinen Vorgang
    gab."""
    jahre: tuple[Jahresertrag, ...]
    """Vom ersten Jahr mit einer Ausschüttung bis zu dem des Stichtags, das neueste zuerst."""
    ziel: Decimal | None = field(repr=False)
    ziel_angekommen: Zielstand | None
    ziel_davor: Zielstand | None
    grenze: Decimal | None = field(repr=False)


def zwoelf_monate(stichtag: date) -> date:
    """Der erste Tag der zwölf Monate bis zum Stichtag (Nr. 1)."""
    return monate_spaeter(stichtag, -12) + timedelta(days=1)


def _von(v: Vorgangsdaten) -> Ausschuettung:
    betrag = v.betrag or NULL
    return Ausschuettung(betrag - v.gebuehr - v.steuer, betrag)


def _je_papier(vorgaenge: Iterable[Vorgangsdaten]) -> defaultdict[uuid.UUID, Ausschuettung]:
    ergebnis: defaultdict[uuid.UUID, Ausschuettung] = defaultdict(Ausschuettung)
    for v in vorgaenge:
        if v.wertpapier_id is not None:
            ergebnis[v.wertpapier_id] += _von(v)
    return ergebnis


def _schnitt(p: Position) -> Decimal | None:
    einstand = p.bestand.einstand
    if einstand is None:
        return None
    if p.wertpapier.art is Wertpapierart.ANLEIHE:
        einstand = multipliziere(einstand, HUNDERT)
    wert = teile(einstand, p.bestand.stueck - p.bestand.stueck_ohne_einstand)
    return runde_auf_cent(wert) if wert >= 1 else runde_stueck(wert)


def _zeile(
    p: Position,
    gesamt: Decimal,
    grenze: Decimal | None,
    zwoelf: Ausschuettung,
    alle: Ausschuettung,
) -> Zeile:
    wert, gewinn = p.kurswert, p.gewinn
    einstand_bekannt = p.bestand.stueck_ohne_einstand == 0
    return Zeile(
        position=p,
        anteil=None if wert is None else prozent(wert, gesamt),
        gewinn_prozent=None if gewinn is None else prozent(gewinn, p.bestand.einstand),
        schnitt=_schnitt(p),
        ausschuettungen=zwoelf,
        ertrag_kurswert=_satz(zwoelf, wert),
        ertrag_einstand=_satz(zwoelf, p.bestand.einstand) if einstand_bekannt else None,
        zusammen=(
            Ausschuettung(gewinn, gewinn) + alle
            if gewinn is not None and einstand_bekannt
            else None
        ),
        ueber_grenze=(
            wert is not None
            and grenze is not None
            and multipliziere(wert, HUNDERT) > multipliziere(grenze, gesamt)
        ),
    )


def summiere(zeilen: Collection[Zeile], gesamt: Decimal) -> Summe:
    """``gesamt`` ist der Kurswert des ganzen Depots; auf ihn bezieht sich der Anteil (Nr. 4)."""
    werte = [z.position.kurswert for z in zeilen if z.position.kurswert is not None]
    kurswert = sum(werte, NULL) if werte else None
    einstand, gewinn = NULL, NULL
    bekannt = False
    for z in zeilen:
        if z.position.gewinn is not None and z.position.bestand.einstand is not None:
            bekannt = True
            einstand += z.position.bestand.einstand
            gewinn += z.position.gewinn
    return Summe(
        kurswert=kurswert,
        anteil=None if kurswert is None else prozent(kurswert, gesamt),
        einstand=einstand if bekannt else None,
        gewinn=gewinn if bekannt else None,
        gewinn_prozent=prozent(gewinn, einstand) if bekannt else None,
        ausschuettungen=sum((z.ausschuettungen for z in zeilen), Ausschuettung()),
    )


def _jahre(ausschuettungen: Sequence[Vorgangsdaten], letztes: int) -> tuple[Jahresertrag, ...]:
    if not ausschuettungen:
        return ()
    monate: defaultdict[tuple[int, int], Ausschuettung] = defaultdict(Ausschuettung)
    for v in ausschuettungen:
        monate[v.tag.year, v.tag.month] += _von(v)
    erstes = min(v.tag.year for v in ausschuettungen)
    return tuple(
        Jahresertrag(jahr, tuple(monate[jahr, monat] for monat in range(1, 13)))
        for jahr in range(letztes, erstes - 1, -1)
    )


def _zielstand(
    ziel: Decimal, jahr: Decimal, ertrag_jahr: Decimal, kurswert: Decimal | None
) -> Zielstand:
    """``ertrag_jahr`` sind die Ausschüttungen der Wertpapiere, die einen Kurs haben, und
    ``kurswert`` deren Kurswert (Nr. 12)."""
    ziel_jahr = multipliziere(ziel, ZWOELF)
    erreicht = teile(multipliziere(max(jahr, NULL), HUNDERT), ziel_jahr)
    ueberschlag = ertrag = None
    if jahr < ziel_jahr and ertrag_jahr > 0 and kurswert:
        wert = teile(multipliziere(ziel_jahr, kurswert), ertrag_jahr)
        ueberschlag = runde(wert, -2 if wert >= _AB_HIER_HUNDERTER else 0)
        ertrag = prozent(ertrag_jahr, kurswert)
    return Zielstand(int(schneide_ab(erreicht, 0)), ueberschlag, ertrag)


def werte_aus(depot: Depot, stichtag: date) -> Auswertung:
    """``depot`` muss für denselben ``stichtag`` geladen sein."""
    beginn = zwoelf_monate(stichtag)
    geltend = [v for v in depot.vorgaenge if not v.storniert and v.tag <= stichtag]
    alle = [v for v in geltend if v.art is Vorgangsart.AUSSCHUETTUNG]
    letzte = [v for v in alle if v.tag >= beginn]
    zwoelf, bisher = _je_papier(letzte), _je_papier(alle)
    gesamt, grenze, ziel = depot.kurswert, depot.anteil_grenze, depot.ziel_monat
    zeilen = tuple(
        _zeile(p, gesamt, grenze, zwoelf[p.wertpapier.id], bisher[p.wertpapier.id])
        for p in depot.bestaende
    )
    im_bestand = {z.wertpapier_id for z in zeilen}
    nicht_mehr = _je_papier(v for v in letzte if v.wertpapier_id not in im_bestand)
    summe = sum((_von(v) for v in letzte), Ausschuettung())
    erster = min((v.tag for v in geltend), default=None)
    vorjahr = None
    if erster is not None and erster.year < stichtag.year:
        vorjahr = sum((_von(v) for v in alle if v.tag.year == stichtag.year - 1), Ausschuettung())
    mit_kurs = sum(
        (z.ausschuettungen for z in zeilen if z.position.kurswert is not None), Ausschuettung()
    )
    staende = (
        (None, None)
        if ziel is None
        else tuple(
            _zielstand(ziel, jahr, ertrag, gesamt)
            for jahr, ertrag in zip(summe.beide, mit_kurs.beide, strict=True)
        )
    )
    return Auswertung(
        beginn=beginn,
        erster_vorgang=erster,
        zeilen=zeilen,
        summe=summiere(zeilen, gesamt),
        groesster=max(
            (z for z in zeilen if z.anteil is not None),
            key=lambda z: z.position.kurswert or NULL,
            default=None,
        ),
        ausschuettungen=summe,
        nicht_mehr=sum(nicht_mehr.values(), Ausschuettung()),
        nicht_mehr_anzahl=len(nicht_mehr),
        vorjahr=vorjahr,
        jahre=_jahre(alle, stichtag.year),
        ziel=ziel,
        ziel_angekommen=staende[0],
        ziel_davor=staende[1],
        grenze=grenze,
    )
