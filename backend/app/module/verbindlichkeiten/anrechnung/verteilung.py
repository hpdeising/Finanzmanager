# SPDX-License-Identifier: AGPL-3.0-or-later
"""Anrechnung einer Zahlung und Verteilung eines Erlasses auf die offenen Posten (Fachkonzept
Kap. 5.2, 5.3)."""

from collections.abc import Sequence
from dataclasses import dataclass
from datetime import date
from decimal import Decimal

from app.module.verbindlichkeiten.domain import (
    P27,
    Erlass,
    Erlassumfang,
    Gruppe,
    Teilerlass,
    Zahlung,
)

Kontoschluessel = tuple[str, int | None]
"""Konto, auf das ein Teil der Anrechnung oder des Erlasses entfällt: die Kennung des
Bestandteils und ``None`` für sein Konto oder der Index der Zinsregel für deren Zinskonto
(Kap. 4.2)."""


@dataclass(slots=True)
class Posten:
    """Offener Betrag einer Gruppe eines Bestandteils, etwa die Zinsen eines Abschnitts.

    ``alter`` ordnet die Posten einer Gruppe: der kleinste zuerst (älteste Position zuerst,
    E-35). ``entstanden_am`` ist der Entstehungstag des Bestandteils; ohne ihn gilt der Posten
    als von Anfang an vorhanden. ``offen`` sinkt mit jeder Anrechnung. ``zinsregel`` ist bei
    berechneten Zinsen der Index ihrer Zinsregel im Bestandteil, sonst ``None``.
    """

    kennung: str
    gruppe: Gruppe
    alter: tuple[date, int]
    offen: Decimal
    entstanden_am: date | None = None
    zinsregel: int | None = None

    def besteht_am(self, tag: date) -> bool:
        return self.entstanden_am is None or self.entstanden_am <= tag

    @property
    def konto(self) -> Kontoschluessel:
        return (self.kennung, self.zinsregel)


@dataclass(frozen=True, slots=True)
class Anrechnungszeile:
    """Was eine Zahlung auf eine Gruppe eines Bestandteils anrechnet (Kap. 12, Anrechnung).

    ``gruppe`` und ``bestandteil`` sind leer bei einer Überzahlung, ebenso ``offen_danach``.
    """

    zahlung: Zahlung
    bestandteil: str | None
    gruppe: Gruppe | None
    angerechnet: Decimal
    offen_danach: Decimal | None


@dataclass(frozen=True, slots=True)
class Erlasszeile:
    """Was ein Erlass auf eine Gruppe eines Bestandteils erlässt (Kap. 12, Erlass)."""

    erlass: Erlass
    bestandteil: str
    gruppe: Gruppe
    erlassen: Decimal
    offen_danach: Decimal


Anteile = list[tuple[Kontoschluessel, Decimal]]
"""Die Beträge einer Anrechnung oder eines Erlasses je Konto, in der Reihenfolge der Verteilung."""


def verteile(
    zahlung: Zahlung, gruppenfolge: Sequence[Gruppe], posten: Sequence[Posten]
) -> tuple[list[Anrechnungszeile], Decimal, Anteile]:
    """Zahlung auf die Posten anrechnen; liefert die Zeilen, die Überzahlung und die Anteile je
    Konto.

    Die Gruppen kommen in der Folge der Anrechnungsregel (§ 367 Abs. 1 BGB, § 497 Abs. 3 BGB
    oder individuell), innerhalb einer Gruppe die älteste Position zuerst (E-35). Angerechnet
    wird nur auf Posten von Bestandteilen, die spätestens am Tag der Wertstellung entstanden
    sind (Kap. 5.3). Die Zahlung wird genau verteilt; was übrig bleibt, ist Überzahlung und bleibt
    es, auch wenn später Bestandteile entstehen (Prüfpunkt P-20 offen). Ändert ``offen`` der
    Posten.
    """
    summen, rest, anteile = _ziehe_ab(zahlung.betrag, zahlung.datum, gruppenfolge, posten, None)
    zeilen = [
        Anrechnungszeile(zahlung, kennung, gruppe, betrag, _offen(posten, kennung, gruppe))
        for (kennung, gruppe), betrag in summen.items()
    ]
    if rest > 0:
        zeilen.append(Anrechnungszeile(zahlung, None, None, rest, None))
    return zeilen, rest, anteile


def verteile_erlass(
    erlass: Erlass,
    gruppenfolge: Sequence[Gruppe],
    posten: Sequence[Posten],
    p27: Teilerlass = P27,
) -> tuple[list[Erlasszeile], Anteile]:
    """Erlass auf die Posten verteilen; liefert die Zeilen und die Anteile je Konto (Kap. 5.2,
    E-58).

    Er wird verteilt wie eine Zahlung am Tag des Erlasses nach der Anrechnungsregel der Akte
    (§ 367 Abs. 1 BGB, § 497 Abs. 3 BGB oder individuell, Kap. 5.3), nur auf Posten von
    Bestandteilen, die an diesem Tag schon entstanden sind. Bei ``rest`` wird alles erlassen, was
    dann offen ist. Bei ``betrag`` höchstens der Betrag; was nicht offen ist, wird nicht erlassen,
    eine Überzahlung entsteht nicht. Nennt der Erlass Bestandteile, wird nur auf diese verteilt, in
    der Reihenfolge der Anrechnungsregel (P-27). ``p27`` ist die Variante zu P-27; bis zur
    Entscheidung gibt es nur die Voreinstellung aus dem Fachkonzept. Ändert ``offen`` der Posten.
    """
    del p27  # nur die Voreinstellung; eine andere Variante kommt mit der Entscheidung zu P-27
    nur = frozenset(erlass.bestandteile) or None
    if erlass.umfang is Erlassumfang.REST or erlass.betrag is None:
        betrag = sum(
            (p.offen for p in posten if p.besteht_am(erlass.datum) and p.offen > 0), Decimal(0)
        )
    else:
        betrag = erlass.betrag
    summen, _, anteile = _ziehe_ab(betrag, erlass.datum, gruppenfolge, posten, nur)
    zeilen = [
        Erlasszeile(erlass, kennung, gruppe, erlassen, _offen(posten, kennung, gruppe))
        for (kennung, gruppe), erlassen in summen.items()
    ]
    return zeilen, anteile


def _ziehe_ab(
    betrag: Decimal,
    tag: date,
    gruppenfolge: Sequence[Gruppe],
    posten: Sequence[Posten],
    nur: frozenset[str] | None,
) -> tuple[dict[tuple[str, Gruppe], Decimal], Decimal, Anteile]:
    """``betrag`` in der Gruppenfolge auf die Posten verteilen, die am ``tag`` bestehen und, wenn
    ``nur`` gesetzt ist, zu diesen Bestandteilen gehören; älteste Position zuerst (E-35).

    Liefert die Summen je Bestandteil und Gruppe, den Rest und die Anteile je Konto.
    """
    rest = betrag
    summen: dict[tuple[str, Gruppe], Decimal] = {}
    anteile: Anteile = []
    for gruppe in gruppenfolge:
        passend = (
            p
            for p in posten
            if p.gruppe is gruppe and p.besteht_am(tag) and (nur is None or p.kennung in nur)
        )
        for p in sorted(passend, key=lambda p: p.alter):
            teil = min(rest, p.offen)
            if teil <= 0:
                continue
            p.offen -= teil
            rest -= teil
            schluessel = (p.kennung, gruppe)
            summen[schluessel] = summen.get(schluessel, Decimal(0)) + teil
            anteile.append((p.konto, teil))
    return summen, rest, anteile


def _offen(posten: Sequence[Posten], kennung: str, gruppe: Gruppe) -> Decimal:
    return sum((p.offen for p in posten if p.kennung == kennung and p.gruppe is gruppe), Decimal(0))
