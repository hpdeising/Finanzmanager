# SPDX-License-Identifier: AGPL-3.0-or-later
"""Umbuchungen, die beim Einlesen schon eindeutig sind (Fachkonzept Kap. 5.10, 8; E-78, E-80).

Reine Rechnung ohne Datenbank. Alles, was hier nicht eindeutig ist, bleibt Einnahme oder Ausgabe
und wird danach wie jede andere Umbuchung nur vorgeschlagen.
"""

import uuid
from bisect import bisect_left
from collections import Counter, defaultdict
from collections.abc import Callable, Hashable, Iterable, Mapping, Sequence
from dataclasses import dataclass, field
from datetime import date, datetime, timedelta
from decimal import Decimal
from typing import Final

from app.module.konten.auszug.datei import Ort
from app.module.konten.verknuepfung import ABWEICHUNG_TEILER

HOECHSTENS_TAGE: Final = 5
NULL: Final = Decimal(0)

type Platz = int | uuid.UUID
"""Nummer einer Zeile der Datei oder ein gespeicherter Umsatz."""


@dataclass(frozen=True, slots=True)
class Seite:
    """Ein zählender Umsatz ohne Kategorie und ohne Zuordnung."""

    platz: Platz
    konto: Ort
    """Konto, dessen Stand die Bank nennt, auch wenn der Umsatz in einem Topf steht."""
    waehrung: str
    tag: date
    betrag: Decimal = field(repr=False)
    neu: bool
    """Aus diesem Einlesen; gespeicherte Umsätze allein verknüpft es nicht."""
    gegen_iban: str | None = field(default=None, repr=False)
    beginn: datetime | None = None
    text: str | None = field(default=None, repr=False)
    gebuehr: Decimal = field(default=NULL, repr=False)
    ziel: Ort | None = None
    """Konto, zu dem die Person die Gegenseite dieses Umsatzes erklärt hat (E-80)."""


@dataclass(frozen=True, slots=True)
class Paar:
    abgang: Seite
    zugang: Seite

    @property
    def umtausch(self) -> bool:
        return self.abgang.waehrung != self.zugang.waehrung

    @property
    def gebuehr(self) -> Decimal | None:
        """Nur bei einem Umtausch; im Abgang enthalten."""
        return self.abgang.gebuehr or None


def _paar(eins: Seite, zwei: Seite) -> Paar | None:
    if eins.konto == zwei.konto or not (eins.neu or zwei.neu) or eins.betrag * zwei.betrag > 0:
        return None
    return Paar(eins, zwei) if eins.betrag < 0 else Paar(zwei, eins)


def in_der_datei(seiten: Sequence[Seite], *, mit_gebuehr: bool) -> list[Paar]:
    """Zwei Zeilen mit demselben Beginn und Text, die sich ausgleichen oder tauschen.

    ``mit_gebuehr`` sagt, ob ein Umtausch mit Gebühr möglich ist: Sie braucht eine Kategorie.
    """
    gleichzeitige: dict[Hashable, list[Seite]] = {}
    for seite in seiten:
        if seite.beginn is not None and seite.text:
            gleichzeitige.setdefault((seite.beginn, seite.text), []).append(seite)
    ergebnis: list[Paar] = []
    for gruppe in gleichzeitige.values():
        je_betrag: dict[tuple[str, Decimal], list[Seite]] = {}
        for seite in gruppe:
            je_betrag.setdefault((seite.waehrung, abs(seite.betrag)), []).append(seite)
        for gleiche in je_betrag.values():
            if len(gleiche) == 2 and not any(s.gebuehr for s in gleiche):
                paar = _paar(*gleiche)
                if paar is not None:
                    ergebnis.append(paar)
        if len(gruppe) == 2:
            paar = _paar(*gruppe)
            if paar is not None and paar.umtausch and _gebuehr_passt(paar, moeglich=mit_gebuehr):
                ergebnis.append(paar)
    return ergebnis


def _gebuehr_passt(paar: Paar, *, moeglich: bool) -> bool:
    gebuehr = paar.abgang.gebuehr
    if paar.zugang.gebuehr:
        return False
    return not gebuehr or (moeglich and 0 < gebuehr < -paar.abgang.betrag)


def ueber_iban(seiten: Sequence[Seite], ibans: Mapping[Ort, str]) -> list[Paar]:
    """Zwei Umsätze, von denen mindestens einer die IBAN des anderen Kontos nennt und keiner eine
    fremde. Verknüpft wird nur, was in beide Richtungen eindeutig ist."""
    je_betrag: dict[tuple[str, Decimal], list[Seite]] = {}
    for seite in seiten:
        if seite.betrag > 0:
            je_betrag.setdefault((seite.waehrung, seite.betrag), []).append(seite)
    moegliche: list[Paar] = []
    for abgang in seiten:
        if abgang.betrag > 0:
            continue
        for zugang in je_betrag.get((abgang.waehrung, -abgang.betrag), ()):
            if (
                abgang.konto != zugang.konto
                and abs((abgang.tag - zugang.tag).days) <= HOECHSTENS_TAGE
                and _nennen_sich(abgang, zugang, ibans)
            ):
                moegliche.append(Paar(abgang, zugang))
    return [p for p in _eindeutige(moegliche) if p.abgang.neu or p.zugang.neu]


def _nennen_sich(eins: Seite, zwei: Seite, ibans: Mapping[Ort, str]) -> bool:
    genannt = [
        (seite.gegen_iban, ibans.get(andere.konto))
        for seite, andere in ((eins, zwei), (zwei, eins))
        if seite.gegen_iban is not None
    ]
    return bool(genannt) and all(iban == gemeint for iban, gemeint in genannt)


def mit_ziel(
    seiten: Sequence[Seite],
    *,
    wert: Callable[[Seite], Decimal | None],
    mit_gebuehr: bool,
) -> list[Paar]:
    """Umschichtungen, zu deren Ziel jetzt der Umsatz der anderen Seite da ist (Kap. 5.10,
    Nummer 23).

    ``wert`` ist der Betrag einer Seite in Euro, ohne Kurs ``None``. Zuerst zählt derselbe Beginn
    und Text, danach der Betrag. Verknüpft wird nur, was in beide Richtungen eindeutig ist.
    """
    gleichzeitige: list[Paar] = []
    passende: list[Paar] = []
    werte: dict[Platz, Decimal | None] = {}

    def in_euro(seite: Seite) -> Decimal | None:
        if seite.platz not in werte:
            werte[seite.platz] = wert(seite)
        return werte[seite.platz]

    for paar in _moegliche(seiten):
        ab, zu = paar.abgang, paar.zugang
        if paar.umtausch:
            von, nach = in_euro(ab), in_euro(zu)
            passt = (
                von is not None
                and nach is not None
                and abs(von - nach) * ABWEICHUNG_TEILER <= max(von, nach)
            )
        else:
            passt = ab.betrag == -zu.betrag
        if passt:
            passende.append(paar)
        gleichzeitig = ab.beginn is not None and (ab.beginn, ab.text) == (zu.beginn, zu.text)
        if gleichzeitig and (passt or paar.umtausch):
            gleichzeitige.append(paar)
    ergebnis = _eindeutige(gleichzeitige)
    vergeben = {s.platz for p in ergebnis for s in (p.abgang, p.zugang)}
    ergebnis += _eindeutige(p for p in passende if not {p.abgang.platz, p.zugang.platz} & vergeben)
    return [
        p
        for p in ergebnis
        if (p.abgang.neu or p.zugang.neu)
        and (
            _gebuehr_passt(p, moeglich=mit_gebuehr)
            if p.umtausch
            else not (p.abgang.gebuehr or p.zugang.gebuehr)
        )
    ]


def _moegliche(seiten: Sequence[Seite]) -> Iterable[Paar]:
    """Jede Umschichtung mit jedem Umsatz ihres Ziels in Gegenrichtung, höchstens fünf Tage
    auseinander. Nennen sich beide gegenseitig, steht das Paar nur einmal da."""
    je_konto: dict[Ort, list[Seite]] = defaultdict(list)
    for seite in sorted(seiten, key=lambda s: s.tag):
        je_konto[seite.konto].append(seite)
    rand = timedelta(days=HOECHSTENS_TAGE)
    for seite in seiten:
        if seite.ziel is None or seite.ziel == seite.konto:
            continue
        andere = je_konto.get(seite.ziel, [])
        for i in range(bisect_left(andere, seite.tag - rand, key=lambda s: s.tag), len(andere)):
            gegen = andere[i]
            if gegen.tag > seite.tag + rand:
                break
            if gegen.betrag * seite.betrag > 0 or gegen.ziel not in (None, seite.konto):
                continue
            if gegen.ziel is not None and seite.betrag > 0:
                continue
            yield Paar(seite, gegen) if seite.betrag < 0 else Paar(gegen, seite)


def _eindeutige(paare: Iterable[Paar]) -> list[Paar]:
    liste = list(paare)
    grad = Counter(s.platz for p in liste for s in (p.abgang, p.zugang))
    return [p for p in liste if grad[p.abgang.platz] == grad[p.zugang.platz] == 1]
