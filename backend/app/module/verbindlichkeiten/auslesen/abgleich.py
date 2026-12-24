# SPDX-License-Identifier: AGPL-3.0-or-later
"""Gefundene Werte neben den Werten der Akte (Fachkonzept 11.1, E-67).

Reine Rechnung ohne Datenbank: Je Wert steht dort, was die Akte dazu enthält, ob er neu, gleich,
abweichend oder eine mögliche Dublette ist, und womit das Formular vorbelegt wird. Was das
Schreiben nicht sagt, bleibt in der Vorbelegung leer, etwa die Art von Kosten; das wählt die Person.
"""

from collections.abc import Iterable, Sequence
from dataclasses import dataclass
from datetime import date, timedelta
from decimal import Decimal
from enum import StrEnum
from typing import Final, Literal

from app.kern.geld import als_euro_text
from app.kern.zeit import datum_text
from app.module.verbindlichkeiten.auslesen.ablage import Ergebnis
from app.module.verbindlichkeiten.auslesen.antwort import (
    Absenderfund,
    Auslesung,
    Beleg,
    Betragsfund,
    Fristfund,
    Postenfund,
    Satzfund,
    Tagesfund,
    Zahlungsfund,
    Zeichenfund,
)
from app.module.verbindlichkeiten.domain import (
    Bestandteil,
    Bestandteilart,
    Stelle,
    Wiedervorlagekategorie,
    Zahlung,
    Zinsregel,
    Zinsregeltyp,
)
from app.module.verbindlichkeiten.zuordnung.vorschlag import kompakt
from app.rechenwerk.zinsen.satz import aufschlag_der_regel

# Wie beim Abgleich von Umsätzen mit schon erfassten Zahlungen (Fachkonzept Kap. 8).
TAGE_ABSTAND: Final = timedelta(days=5)
KOSTENARTEN: Final = frozenset(
    {
        Bestandteilart.KOSTEN_VORGERICHTLICH,
        Bestandteilart.KOSTEN_VERFAHREN,
        Bestandteilart.KOSTEN_VOLLSTRECKUNG,
        Bestandteilart.NEBENFORDERUNG_UNAUFGETEILT,
    }
)

Gruppe = Literal[
    "absender",
    "aktenzeichen",
    "datum",
    "hauptforderung",
    "kosten",
    "zinsbetrag",
    "zinssatz",
    "zahlung",
    "frist",
    "gesamtsumme",
]
Eintragsart = Literal[
    "bestandteil", "zinsregel", "aktenzeichen", "zahlung", "wiedervorlage", "datum_schreiben"
]


class Stand(StrEnum):
    """Verhältnis eines gefundenen Werts zur Akte."""

    NEU = "neu"
    GLEICH = "gleich"
    ABWEICHEND = "abweichend"
    DUBLETTE = "moegliche_dublette"


@dataclass(frozen=True, slots=True)
class Vorbelegung:
    """Womit das Formular beginnt; ``None`` heißt, die Person ergänzt es."""

    art: Eintragsart
    kennung: str | None = None
    bestandteilart: Bestandteilart | None = None
    betrag: Decimal | None = None
    tag: date | None = None
    zinsregeltyp: Zinsregeltyp | None = None
    satz: Decimal | None = None
    ab: date | None = None
    bis: date | None = None
    stelle: Stelle | None = None
    aktenzeichen: str | None = None
    kategorie: Wiedervorlagekategorie | None = None
    betreff: str | None = None
    notiz: str | None = None


@dataclass(frozen=True, slots=True)
class Pruefwert:
    """Ein gefundener Wert in der Prüfansicht."""

    gruppe: Gruppe
    wert: str
    zusatz: str | None
    seite: int
    fundstelle: str
    beleg: Beleg
    stand: Stand
    in_akte: tuple[str, ...]
    vorbelegung: Vorbelegung | None


@dataclass(frozen=True, slots=True)
class Summenpruefung:
    """Ergeben die Teile die genannte Summe, mit oder ohne die genannten Zahlungen?"""

    teile: Decimal
    zahlungen: Decimal
    genannt: Decimal

    @property
    def stimmt(self) -> bool:
        """Manche Aufstellungen ziehen genannte Zahlungen in der Summe ab, andere schon in den
        Teilen; beides stimmt."""
        return self.genannt in {self.teile, self.teile - self.zahlungen}

    @property
    def differenz(self) -> Decimal:
        """Genannte Summe abzüglich der Teile, nach Abzug der Zahlungen."""
        return self.genannt - (self.teile - self.zahlungen)


@dataclass(frozen=True, slots=True)
class Aktenstand:
    """Was der Abgleich aus der Akte braucht."""

    glaeubiger: str
    vertreter: Sequence[str]
    aktenzeichen: Sequence[str]
    datum_schreiben: date | None
    bestandteile: Sequence[Bestandteil]
    zahlungen: Sequence[Zahlung]
    wiedervorlagen: Sequence[date]
    restschuld: Decimal | None
    """Restschuld am Tag des Schreibens; ``None`` ohne diesen Tag oder ohne Berechnung."""


def pruefe_summe(auslesung: Auslesung) -> Summenpruefung | None:
    """``None``, wenn das Schreiben keine Gesamtsumme oder keine Teile nennt."""
    teile = [*auslesung.hauptforderungen, *auslesung.kosten, *auslesung.zinsbetraege]
    if auslesung.gesamtsumme is None or not teile:
        return None
    return Summenpruefung(
        teile=sum((t.betrag for t in teile), Decimal(0)),
        zahlungen=sum((z.betrag for z in auslesung.zahlungen), Decimal(0)),
        genannt=auslesung.gesamtsumme.betrag,
    )


def gleiche_ab(ergebnis: Ergebnis, akte: Aktenstand) -> list[Pruefwert]:
    """Alle Werte in der Reihenfolge der Auslesung."""
    return _Abgleich(ergebnis, akte).werte()


class _Abgleich:
    def __init__(self, ergebnis: Ergebnis, akte: Aktenstand) -> None:
        self._auslesung = ergebnis.auslesung
        self._belege = iter(ergebnis.belege)
        self._akte = akte
        self._kennungen = {b.kennung for b in akte.bestandteile}
        self._gesehen: set[tuple[object, ...]] = set()

    def werte(self) -> list[Pruefwert]:
        a = self._auslesung
        ergebnis: list[Pruefwert] = []
        if a.absender is not None:
            ergebnis.append(self._absender(a.absender))
        ergebnis += [self._zeichen(z) for z in a.aktenzeichen]
        if a.datum is not None:
            ergebnis.append(self._datum(a.datum))
        haupt = frozenset({Bestandteilart.HAUPTFORDERUNG})
        zinsen = frozenset({Bestandteilart.ZINSEN})
        for posten in a.hauptforderungen:
            ergebnis.append(
                self._posten("hauptforderung", posten, haupt, Bestandteilart.HAUPTFORDERUNG)
            )
        ergebnis += [self._posten("kosten", posten, KOSTENARTEN, None) for posten in a.kosten]
        for posten in a.zinsbetraege:
            ergebnis.append(self._posten("zinsbetrag", posten, zinsen, Bestandteilart.ZINSEN))
        ergebnis += [self._zinssatz(z) for z in a.zinssaetze]
        ergebnis += [self._zahlung(z) for z in a.zahlungen]
        ergebnis += [self._frist(f) for f in a.fristen]
        if a.gesamtsumme is not None:
            ergebnis.append(self._gesamtsumme(a.gesamtsumme))
        return ergebnis

    def _wert(
        self,
        gruppe: Gruppe,
        wert: str,
        fund: Betragsfund | Tagesfund | Absenderfund | Zeichenfund | Satzfund,
        stand: Stand,
        in_akte: Iterable[str],
        vorbelegung: Vorbelegung | None,
        zusatz: str | None = None,
    ) -> Pruefwert:
        return Pruefwert(
            gruppe=gruppe,
            wert=wert,
            zusatz=zusatz,
            seite=fund.seite,
            fundstelle=fund.fundstelle,
            beleg=next(self._belege),
            stand=stand,
            in_akte=tuple(dict.fromkeys(in_akte)),
            vorbelegung=vorbelegung,
        )

    def _mehrfach(self, *merkmale: object) -> bool:
        """Ob derselbe Wert in diesem Schreiben schon vorkam."""
        if merkmale in self._gesehen:
            return True
        self._gesehen.add(merkmale)
        return False

    def _absender(self, fund: Absenderfund) -> Pruefwert:
        name = kompakt(fund.name)
        bekannt = [
            n
            for n in (self._akte.glaeubiger, *self._akte.vertreter)
            if kompakt(n) in name or name in kompakt(n)
        ]
        stand = Stand.GLEICH if bekannt else Stand.ABWEICHEND
        return self._wert(
            "absender", fund.name, fund, stand, bekannt or [self._akte.glaeubiger], None
        )

    def _zeichen(self, fund: Zeichenfund) -> Pruefwert:
        vorhanden = self._akte.aktenzeichen
        gleich = [z for z in vorhanden if kompakt(z) == kompakt(fund.zeichen)]
        return self._wert(
            "aktenzeichen",
            fund.zeichen,
            fund,
            Stand.GLEICH if gleich else Stand.NEU,
            gleich or vorhanden,
            Vorbelegung("aktenzeichen", stelle=Stelle(fund.stelle), aktenzeichen=fund.zeichen),
        )

    def _datum(self, fund: Tagesfund) -> Pruefwert:
        vorhanden = self._akte.datum_schreiben
        stand = Stand.NEU
        if vorhanden is not None:
            stand = Stand.GLEICH if vorhanden == fund.tag else Stand.ABWEICHEND
        return self._wert(
            "datum",
            datum_text(fund.tag),
            fund,
            stand,
            [] if vorhanden is None else [datum_text(vorhanden)],
            Vorbelegung("datum_schreiben", tag=fund.tag),
        )

    def _kennung(self, bezeichnung: str) -> str:
        """Bezeichnung, die es in der Akte und in dieser Auswahl noch nicht gibt."""
        kennung, nummer = bezeichnung, 2
        while kennung in self._kennungen:
            kennung, nummer = f"{bezeichnung} ({nummer})", nummer + 1
        self._kennungen.add(kennung)
        return kennung

    def _posten(
        self,
        gruppe: Gruppe,
        fund: Postenfund,
        arten: frozenset[Bestandteilart],
        art: Bestandteilart | None,
    ) -> Pruefwert:
        vorhanden = [b for b in self._akte.bestandteile if b.art in arten]
        gleich = [b for b in vorhanden if b.betrag == fund.betrag]
        if gleich:
            stand = Stand.GLEICH if gruppe == "hauptforderung" else Stand.DUBLETTE
        elif self._mehrfach(gruppe, fund.betrag):
            stand = Stand.DUBLETTE
        elif vorhanden and gruppe == "hauptforderung":
            stand = Stand.ABWEICHEND
        else:
            stand = Stand.NEU
        return self._wert(
            gruppe,
            als_euro_text(fund.betrag),
            fund,
            stand,
            [f"{b.kennung}: {als_euro_text(b.betrag)}" for b in gleich or vorhanden],
            Vorbelegung(
                "bestandteil",
                kennung=self._kennung(fund.bezeichnung),
                bestandteilart=art,
                betrag=fund.betrag,
            ),
            fund.bezeichnung,
        )

    def _zinssatz(self, fund: Satzfund) -> Pruefwert:
        typ = Zinsregeltyp.BASISZINS_PLUS if fund.ueber_basiszins else Zinsregeltyp.FEST
        regeln = [
            (b.kennung, r)
            for b in self._akte.bestandteile
            for r in b.zinsregeln
            if r.typ.verzinslich
        ]
        gleich = [
            (kennung, r)
            for kennung, r in regeln
            if r.typ.basiszinsabhaengig is fund.ueber_basiszins
            and _satz(r) == fund.satz
            and r.ab == fund.ab
        ]
        stand = Stand.NEU
        if gleich:
            stand = Stand.GLEICH
        elif regeln:
            stand = Stand.ABWEICHEND
        haupt = [b for b in self._akte.bestandteile if b.art is Bestandteilart.HAUPTFORDERUNG]
        return self._wert(
            "zinssatz",
            _satztext(fund.satz, ueber_basiszins=fund.ueber_basiszins),
            fund,
            stand,
            [f"{kennung}: {_regeltext(r)}" for kennung, r in gleich or regeln],
            Vorbelegung(
                "zinsregel",
                kennung=haupt[0].kennung if len(haupt) == 1 else None,
                zinsregeltyp=typ,
                satz=fund.satz,
                ab=fund.ab,
                bis=fund.bis,
            ),
            _zeitraum(fund.ab, fund.bis),
        )

    def _zahlung(self, fund: Zahlungsfund) -> Pruefwert:
        gleicher_betrag = [z for z in self._akte.zahlungen if z.betrag == fund.betrag]
        am_tag = [z for z in gleicher_betrag if z.datum == fund.tag]
        nah = [
            z
            for z in gleicher_betrag
            if fund.tag is None or abs(z.datum - fund.tag) <= TAGE_ABSTAND
        ]
        if am_tag:
            stand = Stand.GLEICH
        elif nah or self._mehrfach("zahlung", fund.betrag, fund.tag):
            stand = Stand.DUBLETTE
        else:
            stand = Stand.NEU
        return self._wert(
            "zahlung",
            als_euro_text(fund.betrag),
            fund,
            stand,
            [f"{datum_text(z.datum)}: {als_euro_text(z.betrag)}" for z in am_tag or nah],
            Vorbelegung("zahlung", betrag=fund.betrag, tag=fund.tag),
            None if fund.tag is None else datum_text(fund.tag),
        )

    def _frist(self, fund: Fristfund) -> Pruefwert:
        vorhanden = fund.tag in self._akte.wiedervorlagen
        doppelt = vorhanden or self._mehrfach("frist", fund.tag)
        datum = self._auslesung.datum
        betreff = "Frist aus einem Schreiben"
        if datum is not None:
            betreff = f"Frist aus dem Schreiben vom {datum_text(datum.tag)}"
        return self._wert(
            "frist",
            datum_text(fund.tag),
            fund,
            Stand.DUBLETTE if doppelt else Stand.NEU,
            [f"Wiedervorlage am {datum_text(fund.tag)}"] if vorhanden else [],
            Vorbelegung(
                "wiedervorlage",
                tag=fund.tag,
                kategorie=Wiedervorlagekategorie.FRIST_GEGENSEITE,
                betreff=betreff,
                notiz=f"{fund.bezeichnung}\n\nSeite {fund.seite}: {fund.fundstelle}",
            ),
            fund.bezeichnung,
        )

    def _gesamtsumme(self, fund: Betragsfund) -> Pruefwert:
        rest, datum = self._akte.restschuld, self._auslesung.datum
        stand, in_akte = Stand.NEU, list[str]()
        if rest is not None and datum is not None:
            stand = Stand.GLEICH if rest == fund.betrag else Stand.ABWEICHEND
            in_akte = [f"Restschuld am {datum_text(datum.tag)}: {als_euro_text(rest)}"]
        return self._wert("gesamtsumme", als_euro_text(fund.betrag), fund, stand, in_akte, None)


def _prozent(wert: Decimal) -> str:
    return f"{wert:f}".replace(".", ",")


def _satztext(satz: Decimal, *, ueber_basiszins: bool) -> str:
    if ueber_basiszins:
        return f"{_prozent(satz)} Prozentpunkte über dem Basiszinssatz"
    return f"{_prozent(satz)} %"


def _satz(regel: Zinsregel) -> Decimal:
    """Fester Satz oder Aufschlag auf den Basiszinssatz einer verzinslichen Regel."""
    return regel.satz if regel.satz is not None else aufschlag_der_regel(regel)


def _zeitraum(ab: date | None, bis: date | None) -> str | None:
    teile = [f"ab {datum_text(ab)}"] if ab is not None else []
    if bis is not None:
        teile.append(f"bis {datum_text(bis)}")
    return " ".join(teile) or None


def _regeltext(regel: Zinsregel) -> str:
    text = _satztext(_satz(regel), ueber_basiszins=regel.typ.basiszinsabhaengig)
    zeitraum = _zeitraum(regel.ab, regel.bis)
    return text if zeitraum is None else f"{text} {zeitraum}"
