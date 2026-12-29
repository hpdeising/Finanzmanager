# SPDX-License-Identifier: AGPL-3.0-or-later
"""Woran eigene Konten zu erkennen sind, die nur als Gegenseite vorkommen (Fachkonzept Kap. 5.10,
Nummern 18 und 19, Kap. 8; E-80).

Es gibt genau zwei Hinweise: den festen Text einer Bank und den ganzen eigenen Namen als
Gegenüber. Häufigkeit, Betrag und Regelmäßigkeit sind keine; sonst würden Vermieter und Freunde zu
Konten. Reine Rechnung ohne Datenbank; nichts davon steht in einem Protokoll.
"""

import json
import uuid
from collections import defaultdict
from collections.abc import Callable, Collection, Iterable, Mapping, Sequence
from dataclasses import dataclass, field
from datetime import date, datetime
from decimal import Decimal
from enum import StrEnum
from typing import Final

from app.kern.geld import EURO
from app.kern.import_ import Kontokennung, iban_normiert
from app.module.konten.auszug.datei import Ort
from app.module.konten.auszug.revolut import GELDMARKT, UMTAUSCH
from app.module.konten.auszug.vorlagen import VORLAGEN, gegenkonto
from app.module.konten.db import Auszugsformat, Kontotyp
from app.module.konten.fehler import EingabeUngueltigError
from app.module.konten.konten import Fluss, fluesse

HOECHSTENS_TEXTE: Final = 10
"""So viele verschiedene Schreibweisen nennt ein Vorschlag."""


class Hinweisgrund(StrEnum):
    TEXT = "text"
    NAME = "name"


def vergleichbar(text: str) -> str:
    """Ohne Groß- und Kleinschreibung und mehrfache Leerzeichen."""
    return " ".join(text.split()).casefold()


def geprueft_name(name: str) -> str:
    """Raises:
    EingabeUngueltigError: wenn es nur ein Teil eines Namens ist.
    """
    ordentlich = " ".join(name.split())
    if len(ordentlich.split()) < 2:
        msg = (
            "Gib den ganzen Namen an, wie er auf deinen Kontoauszügen steht, etwa Vor- und"
            " Nachname."
        )
        raise EingabeUngueltigError(msg)
    return ordentlich


def nennt_geldmarkt(kennung: str) -> bool:
    """Ob die Gegenseite nach einem festen Text der Bank ein Geldmarktfonds ist (E-84)."""
    grund, _, schluessel, *_ = json.loads(kennung)
    return grund == Hinweisgrund.TEXT.value and schluessel in GELDMARKT


@dataclass(frozen=True, slots=True)
class Hinweis:
    """Ein vermutetes eigenes Konto. ``kennung`` ist für alle Umsätze mit ihm dieselbe."""

    kennung: str = field(repr=False)
    grund: Hinweisgrund
    text: str = field(repr=False)
    """Wie er im Umsatz steht."""
    art: Kontotyp
    waehrung: str | None
    """``None``, wenn die andere Seite unbekannt ist; die Person wählt sie."""
    name: str = field(repr=False)
    """Vorschlag für ein neues Konto."""
    bank: str | None = field(default=None, repr=False)
    iban: str | None = field(default=None, repr=False)
    dateikonto: Kontokennung | None = field(default=None, repr=False)
    """Wie die Vorlage dieses Konto in seiner eigenen Datei nennt."""
    eigener_name: str | None = field(default=None, repr=False)
    """Bei ``NAME`` nur der Name, ohne Vorsilbe."""
    waehrung_vermutet: bool = False
    """Die Währung ist nur die des Kontos, auf dem der Umsatz steht."""
    umtausch: bool = False
    fruehere_kennung: str | None = field(default=None, repr=False)
    """Darunter stehen Antworten aus der Zeit vor der jetzigen Kennung."""

    @property
    def gemeinsam(self) -> str:
        """Was auch die andere Seite derselben Bewegung nennt."""
        return vergleichbar(self.eigener_name or self.text)


def _kennung(*angaben: str | None) -> str:
    return json.dumps(angaben, ensure_ascii=False, separators=(",", ":"))


def nennen_dasselbe(eine: str, andere: str) -> bool:
    """Ob sich zwei Kennungen nur in der Währung des Kontos unterscheiden, auf dem der Umsatz
    steht. Das gilt nur für Hinweise mit vermuteter Währung."""
    [teile, weitere] = (json.loads(kennung) for kennung in (eine, andere))
    stelle = 3  # beim festen Text und beim Namen dieselbe
    return (teile[:stelle], teile[stelle + 1 :]) == (weitere[:stelle], weitere[stelle + 1 :])


class Hinweisgeber:
    """Sucht in Umsätzen einer Person; ``namen`` sind ihre eigenen."""

    def __init__(self, namen: Iterable[str]) -> None:
        self._namen = {vergleichbar(n) for n in namen}
        self._mit_vorsilbe = {
            nummer: {
                f"{vergleichbar(vorsilbe)} {name}": name
                for vorsilbe in vorlage.namensvorsilben
                for name in self._namen
            }
            for nummer, vorlage in VORLAGEN.items()
        }

    def finde(
        self,
        gegenueber: str | None,
        zweck: str | None,
        iban: str | None,
        waehrung: str,
        vorlagen: Iterable[Auszugsformat] = (),
        art: Kontotyp = Kontotyp.GIRO,
    ) -> Hinweis | None:
        """``waehrung`` und ``art`` sind die des Kontos, auf dem der Umsatz steht. Der Zweck zählt
        nur ohne Gegenüber, etwa wenn ein CSV-Profil dafür keine Spalte nennt. ``vorlagen``: aus
        welcher der Umsatz stammt; nur deren Vorsilben dürfen vor dem eigenen Namen stehen."""
        text = gegenueber or zweck
        if not text:
            return None
        gefunden = gegenkonto(text, waehrung, art)
        if gefunden is not None:
            vorlage, konto = gefunden
            return Hinweis(
                # Ohne genannte Währung trennt die des eigenen Kontos.
                kennung=_kennung(
                    Hinweisgrund.TEXT.value,
                    vorlage.value,
                    konto.schluessel,
                    konto.waehrung,
                    None if konto.waehrung else waehrung,
                ),
                grund=Hinweisgrund.TEXT,
                text=text,
                art=konto.art,
                waehrung=konto.waehrung,
                name=konto.name,
                bank=VORLAGEN[vorlage].bank,
                dateikonto=konto.kennung,
                waehrung_vermutet=konto.waehrung_vermutet,
                umtausch=konto.schluessel == UMTAUSCH,
                fruehere_kennung=None
                if konto.frueher is None
                else _kennung(Hinweisgrund.TEXT.value, vorlage.value, *konto.frueher, None),
            )
        eigener, vorlage = vergleichbar(text), None
        if gegenueber is None or eigener not in self._namen:
            ohne = self._ohne_vorsilbe(eigener, vorlagen)
            if ohne is None:
                return None
            eigener, vorlage = ohne
        iban = iban_normiert(iban)
        name = "Weiteres Konto" if iban is None else f"Konto …{iban[-4:]}"
        return Hinweis(
            # Mit Vorsilbe getrennt, damit eine Antwort nie mehr erfasst, als gefragt war.
            kennung=_kennung(
                Hinweisgrund.NAME.value,
                eigener,
                iban,
                waehrung,
                *(() if vorlage is None else (vorlage.value,)),
            ),
            grund=Hinweisgrund.NAME,
            text=text,
            art=Kontotyp.GIRO,
            waehrung=waehrung,
            name=name if waehrung == EURO else f"{name} {waehrung}",
            iban=iban,
            eigener_name=eigener,
            waehrung_vermutet=True,
        )

    def _ohne_vorsilbe(
        self, text: str, vorlagen: Iterable[Auszugsformat]
    ) -> tuple[str, Auszugsformat] | None:
        """Der ganze eigene Name hinter einer Vorsilbe, die eine dieser Vorlagen nennt."""
        for vorlage in vorlagen:
            name = self._mit_vorsilbe.get(vorlage, {}).get(text)
            if name is not None:
                return name, vorlage
        return None


@dataclass(frozen=True, slots=True)
class Fund:
    """Ein gebuchter oder gerade gelesener Umsatz mit einem Hinweis, ohne Umbuchung."""

    hinweis: Hinweis
    konto: Ort
    """Konto, dessen Stand die Bank nennt, auch wenn der Umsatz in einem Topf steht."""
    waehrung: str
    tag: date
    betrag: Decimal = field(repr=False)
    beginn: datetime | None = None
    umgeschichtet: bool = False
    zugeordnet: bool = False
    """Hat eine Kategorie oder gehört zu einer Zahlung eines anderen Moduls."""


@dataclass(frozen=True, slots=True)
class Vorschlag:
    hinweis: Hinweis
    texte: tuple[str, ...] = field(repr=False)
    anzahl: int
    fluesse: tuple[Fluss, ...]
    von: date
    bis: date
    hauptkonto: Ort | None
    zugeordnet: int
    umgeschichtet: int
    passende_konten: tuple[uuid.UUID, ...] = ()
    """Eigene Konten, die es wirklich schon sein können."""


def ohne_andere_seite[F: Fund](funde: Iterable[F]) -> list[F]:
    """Umsätze, deren andere Seite fehlt: Eine Zeile mit demselben Beginn und Text in Gegenrichtung
    auf einem anderen Konto ist sie, auch wenn mehrere infrage kommen (Kap. 8). Vor dem eigenen
    Namen darf eine andere Vorsilbe stehen."""
    gleichzeitige: dict[tuple[datetime, str], set[tuple[Ort, bool]]] = defaultdict(set)
    alle = list(funde)
    for f in alle:
        if f.beginn is not None:
            gleichzeitige[f.beginn, f.hinweis.gemeinsam].add((f.konto, f.betrag > 0))
    return [
        f
        for f in alle
        if f.beginn is None
        or not any(
            konto != f.konto and eingang != (f.betrag > 0)
            for konto, eingang in gleichzeitige[f.beginn, f.hinweis.gemeinsam]
        )
    ]


def fasse_zusammen(
    funde: Iterable[Fund],
    hauptkonto_von: Callable[[Ort], Ort],
    passende_zu: Callable[[Hinweis], Iterable[uuid.UUID]] = lambda _: (),
) -> tuple[Vorschlag, ...]:
    """Ein Vorschlag je Kennung, der mit den meisten Umsätzen zuerst. ``passende_zu`` nennt eigene
    Konten, die es schon sein könnten; die der Umsätze selbst sind es nie."""
    je_kennung: dict[str, list[Fund]] = defaultdict(list)
    for f in funde:
        je_kennung[f.hinweis.kennung].append(f)
    vorschlaege = [
        _vorschlag(gruppe, hauptkonto_von, passende_zu) for gruppe in je_kennung.values()
    ]
    return tuple(sorted(vorschlaege, key=lambda v: (-v.anzahl, v.hinweis.kennung)))


def _vorschlag(
    funde: Sequence[Fund],
    hauptkonto_von: Callable[[Ort], Ort],
    passende_zu: Callable[[Hinweis], Iterable[uuid.UUID]],
) -> Vorschlag:
    hinweis = funde[0].hinweis
    haupt = (
        {hauptkonto_von(f.konto) for f in funde}
        if hinweis.grund is Hinweisgrund.TEXT
        else set[Ort]()
    )
    eigene = {f.konto for f in funde}
    texte = {vergleichbar(f.hinweis.text): f.hinweis.text for f in reversed(funde)}
    return Vorschlag(
        hinweis=hinweis,
        texte=tuple(sorted(texte.values()))[:HOECHSTENS_TEXTE],
        anzahl=len(funde),
        fluesse=fluesse((f.waehrung, f.betrag) for f in funde),
        von=min(f.tag for f in funde),
        bis=max(f.tag for f in funde),
        hauptkonto=haupt.pop() if len(haupt) == 1 else None,
        zugeordnet=sum(f.zugeordnet for f in funde),
        umgeschichtet=sum(f.umgeschichtet for f in funde),
        passende_konten=tuple(k for k in passende_zu(hinweis) if k not in eigene),
    )


def ist_frage(hinweis: Hinweis, beantwortet: Mapping[str, object], ibans: Collection[str]) -> bool:
    """Ob die Person noch gefragt wird. Mit der IBAN eines Kontos im Programm ist es eine Umbuchung
    dorthin (Nummer 18)."""
    return hinweis.kennung not in beantwortet and (
        hinweis.iban is None or hinweis.iban not in ibans
    )
