# SPDX-License-Identifier: AGPL-3.0-or-later
"""Zinsen und Anrechnung einer Akte zu einem Stichtag (Fachkonzept Kap. 5.1 bis 5.3).

Zinsen und Anrechnung hängen voneinander ab: Eine Zahlung wird auf die gerundeten Zinsen der
Abschnitte vor ihrer Grenze angerechnet, und der Abschnitt ab der Grenze verzinst den Betrag
nach der Anrechnung (E-30, Kap. 5.2 Schritt 3). Deshalb läuft die Berechnung durch die Zeit:
An jedem Tag, an dem ein Abschnitt beginnt oder eine Zahlung wirkt, wird zuerst die Zahlung
angerechnet, dann ein Erlass desselben Tags verteilt (E-58) und dann der Abschnitt verzinst.

Berechnet wird bei jeder Abfrage neu, ohne Datenbank (E-21). Gleiche Eingaben ergeben dasselbe
Ergebnis (Kap. 5.1).
"""

from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from datetime import date, timedelta
from decimal import Decimal

from app.kern.geld import runde_auf_cent, teile
from app.kern.stammdaten import Basiszinsreihe
from app.module.verbindlichkeiten.anrechnung import (
    Anrechnungszeile,
    Anteile,
    Erlasszeile,
    Kontoschluessel,
    Posten,
    verteile,
    verteile_erlass,
)
from app.module.verbindlichkeiten.domain import (
    P27,
    Aktenparameter,
    Bestandteil,
    EingabeUngueltigError,
    Erlass,
    Grund,
    Gruppe,
    Teilerlass,
    Zahltag,
    Zahlung,
    pruefe_regel,
)
from app.module.verbindlichkeiten.zinsen import jahressatz, tagesbasis, zinstage
from app.module.verbindlichkeiten.zinsen.abschnitte import Abschnittsrahmen, abschnittsrahmen

__all__ = [
    "Abschnitt",
    "Anrechnungszeile",
    "Ergebnis",
    "Erlasswirkung",
    "Erlasszeile",
    "Kontoschluessel",
    "berechne",
]

HUNDERT = Decimal(100)


@dataclass(frozen=True, slots=True)
class Abschnitt:
    """Eine Zeile des Rechenwegs (Kap. 12): Basis, Satz und Tagesbasis bleiben gleich."""

    bestandteil: str
    von: date
    bis: date
    gruende: tuple[Grund, ...]
    tage: int
    tagesbasis: int
    basis: Decimal
    basiszins: Decimal | None
    satz: Decimal
    zins_exakt: Decimal
    zins: Decimal
    zinsregel: int = 0
    """Index der Zinsregel des Abschnitts im Bestandteil; ihr Zinskonto nimmt die Zinsen auf."""


@dataclass(frozen=True, slots=True)
class Erlasswirkung:
    """Was ein Erlass insgesamt erlassen hat und welche Restschuld danach blieb (Kap. 6, E-58).

    ``restschuld_danach`` zählt nur Bestandteile, die am Tag des Erlasses schon entstanden sind.
    """

    erlass: Erlass
    erlassen: Decimal
    restschuld_danach: Decimal


@dataclass(frozen=True, slots=True)
class Ergebnis:
    """Rechenweg, Anrechnung, Erlass und offene Beträge zum Stichtag.

    ``zinsen`` enthält für einen angebrochenen Abschnitt den bis zum Stichtag berechneten und
    gerundeten Betrag (Kap. 5.2 Schritt 7). ``ueberzahlung`` ist ein Rechenergebnis, kein Saldo
    (Kap. 5.3). ``angerechnet_je_konto`` und ``erlassen_je_konto`` summieren Anrechnung und
    Erlass bis zum Stichtag je Konto; die Festschreibung bucht daraus (Kap. 5.2 Schritt 7).
    """

    abschnitte: tuple[Abschnitt, ...]
    anrechnungen: tuple[Anrechnungszeile, ...]
    hauptforderung: Decimal
    zinsen: Decimal
    kosten: Decimal
    ueberzahlung: Decimal
    erlasse: tuple[Erlasszeile, ...] = ()
    erlasswirkungen: tuple[Erlasswirkung, ...] = ()
    angerechnet_je_konto: Mapping[Kontoschluessel, Decimal] = field(
        default_factory=dict[Kontoschluessel, Decimal]
    )
    erlassen_je_konto: Mapping[Kontoschluessel, Decimal] = field(
        default_factory=dict[Kontoschluessel, Decimal]
    )
    nebenforderung: Decimal = Decimal(0)
    """Offener Betrag nicht aufgeteilter Nebenforderungen (E-65); weder Kosten noch Zinsen."""

    @property
    def gesamt(self) -> Decimal:
        """Restschuld: Summe der offenen Beträge (Kap. 3)."""
        return self.hauptforderung + self.zinsen + self.kosten + self.nebenforderung


def berechne(
    parameter: Aktenparameter,
    bestandteile: Sequence[Bestandteil],
    zahlungen: Sequence[Zahlung],
    stichtag: date,
    reihe: Basiszinsreihe,
    erlasse_der_akte: Sequence[Erlass] = (),
    p27: Teilerlass = P27,
) -> Ergebnis:
    """Zinsen, Anrechnung und Erlass bis einschließlich ``stichtag``.

    - Zinsen je Abschnitt = Basis x Jahressatz x Tage / Tagesbasis, ohne Zwischenrundung,
      kaufmännisch auf Cent gerundet (Kap. 5.2 Schritt 4, E-33). Basis ist der offene Betrag des
      Bestandteils zu Beginn des Abschnitts, nie seine Zinsen (§ 289 S. 1 BGB).
    - Ist der offene Betrag eines Bestandteils null, entstehen keine Zinsen mehr; solche
      Abschnitte erscheinen nicht im Rechenweg.
    - Zahlungen nach dem Stichtag zählen nicht. Jede andere wird an ihrer Grenze angerechnet
      (E-30), in der Gruppenfolge der Akte (§ 367 Abs. 1 BGB, § 497 Abs. 3 BGB oder individuell),
      nur auf Bestandteile, die am Tag ihrer Wertstellung schon entstanden sind (Kap. 5.3).
    - Bestandteile, die erst nach dem Stichtag entstehen, gehören zum Stichtag nicht zur Akte:
      keine Abschnitte, nicht in der Restschuld (Kap. 5.3).
    - Ein Erlass bis zum Stichtag wirkt wie eine Zahlung mit dem Tag des Erlasses als Wertstellung,
      nach den Zahlungen desselben Tags: Er teilt den Abschnitt und mindert die Zinsbasis nach
      ``zahltag`` (E-30). Verteilt wird er wie eine Zahlung, ohne Überzahlung; nennt er
      Bestandteile, nur auf diese (P-27, Voreinstellung ``p27``). Er ist keine Zahlung (Kap. 5.2,
      E-58).

    - Eine nicht aufgeteilte Nebenforderung (E-65) trägt bis zur Aufteilung keine Zinsen, weil
      ihre Zusammensetzung unbekannt ist, und wird bei ``bgb_367`` vor Kosten, Zinsen und
      Hauptforderung angerechnet (``anrechnungsfolge``).

    Raises:
        EingabeUngueltigError: wenn zwei Bestandteile dieselbe Kennung haben oder eine nicht
            aufgeteilte Nebenforderung mit ``bgb_497`` zusammentrifft.
        StammdatenFehlenError: wenn für einen verzinsten Tag kein Basiszinssatz vorliegt.
    """
    kennungen = [b.kennung for b in bestandteile]
    if len(set(kennungen)) != len(kennungen):
        msg = "Zwei Bestandteile haben dieselbe Kennung."
        raise EingabeUngueltigError(msg)
    pruefe_regel(parameter, bestandteile)

    gezahlt = sorted((z for z in zahlungen if z.datum <= stichtag), key=lambda z: z.datum)
    erlassen = sorted((e for e in erlasse_der_akte if e.datum <= stichtag), key=lambda e: e.datum)
    verschiebung = timedelta(days=1 if parameter.zahltag is Zahltag.ALTER_BETRAG else 0)
    grenzen = {z.datum + verschiebung for z in gezahlt}
    erlassgrenzen = {e.datum + verschiebung for e in erlassen}

    kapital: dict[str, Posten] = {}
    posten: list[Posten] = []
    rahmen: list[tuple[int, Bestandteil, Abschnittsrahmen]] = []
    for index, b in enumerate(bestandteile):
        if b.entstanden_am is not None and b.entstanden_am > stichtag:
            continue
        alter = (b.entstanden_am or date.min, index)
        p = Posten(b.kennung, b.art.gruppe, alter, b.betrag, b.entstanden_am)
        posten.append(p)
        if b.art.verzinslich:
            kapital[b.kennung] = p
            for r in abschnittsrahmen(b, parameter, grenzen, stichtag, reihe, erlassgrenzen):
                rahmen.append((index, b, r))

    abschnitte: list[tuple[int, Abschnitt]] = []
    zeilen: list[Anrechnungszeile] = []
    erlasszeilen: list[Erlasszeile] = []
    wirkungen: list[Erlasswirkung] = []
    angerechnet: dict[Kontoschluessel, Decimal] = {}
    erlassen_je_konto: dict[Kontoschluessel, Decimal] = {}
    ueberzahlung = Decimal(0)
    tage = sorted({r.von for _, _, r in rahmen} | grenzen | erlassgrenzen)
    for tag in tage:
        for zahlung in (z for z in gezahlt if z.datum + verschiebung == tag):
            neu, rest, anteile = verteile(zahlung, parameter.anrechnungsfolge, posten)
            zeilen.extend(neu)
            ueberzahlung += rest
            _summiere(angerechnet, anteile)
        for erlass in (e for e in erlassen if e.datum + verschiebung == tag):
            neu_erlassen, anteile = verteile_erlass(erlass, parameter.anrechnungsfolge, posten, p27)
            erlasszeilen.extend(neu_erlassen)
            _summiere(erlassen_je_konto, anteile)
            restschuld = sum((p.offen for p in posten if p.besteht_am(erlass.datum)), Decimal(0))
            summe = sum((z.erlassen for z in neu_erlassen), Decimal(0))
            wirkungen.append(Erlasswirkung(erlass, summe, restschuld))
        for index, b, r in rahmen:
            if r.von != tag:
                continue
            basis = kapital[b.kennung].offen
            if basis <= 0:
                continue
            abschnitt = _verzinse(b, r, basis, parameter, reihe)
            abschnitte.append((index, abschnitt))
            posten.append(
                Posten(
                    b.kennung,
                    Gruppe.ZINSEN,
                    (r.bis, index),
                    abschnitt.zins,
                    b.entstanden_am,
                    abschnitt.zinsregel,
                )
            )

    abschnitte.sort(key=lambda eintrag: (eintrag[0], eintrag[1].von))
    return Ergebnis(
        abschnitte=tuple(a for _, a in abschnitte),
        anrechnungen=tuple(zeilen),
        hauptforderung=_offen(posten, Gruppe.HAUPTFORDERUNG),
        zinsen=_offen(posten, Gruppe.ZINSEN),
        kosten=_offen(posten, Gruppe.KOSTEN),
        nebenforderung=_offen(posten, Gruppe.NEBENFORDERUNG),
        ueberzahlung=ueberzahlung,
        erlasse=tuple(erlasszeilen),
        erlasswirkungen=tuple(wirkungen),
        angerechnet_je_konto=angerechnet,
        erlassen_je_konto=erlassen_je_konto,
    )


def _summiere(summen: dict[Kontoschluessel, Decimal], anteile: Anteile) -> None:
    for konto, betrag in anteile:
        summen[konto] = summen.get(konto, Decimal(0)) + betrag


def _verzinse(
    bestandteil: Bestandteil,
    r: Abschnittsrahmen,
    basis: Decimal,
    parameter: Aktenparameter,
    reihe: Basiszinsreihe,
) -> Abschnitt:
    """Zinsen eines Abschnitts (Kap. 5.2 Schritt 4; Satz nach § 288 BGB u. a., siehe jahressatz)."""
    satz = jahressatz(r.regel, r.von, reihe)
    tage = zinstage(r.von, r.bis, parameter.tageszaehlung, r.vortag_verzinst)
    basis_tage = tagesbasis(parameter.tageszaehlung, r.von)
    exakt = teile(basis * satz.satz * tage, HUNDERT * basis_tage)
    return Abschnitt(
        bestandteil.kennung,
        r.von,
        r.bis,
        r.gruende,
        tage,
        basis_tage,
        basis,
        satz.basiszins,
        satz.satz,
        exakt,
        runde_auf_cent(exakt),
        bestandteil.zinsregeln.index(r.regel),
    )


def _offen(posten: Sequence[Posten], gruppe: Gruppe) -> Decimal:
    return sum((p.offen for p in posten if p.gruppe is gruppe), Decimal(0))
