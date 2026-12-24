# SPDX-License-Identifier: AGPL-3.0-or-later
"""Welche Teile einer Forderung am Stichtag nicht mehr offen sind (Fachkonzept Kap. 5.5, E-70).

Das Rechenwerk nennt die Verjährung aller Gegenstände, auch der bezahlten. Für die Anzeige zählt
nur, wovon noch etwas offen ist: bei einem Bestandteil der Betrag abzüglich Anrechnung und
Verzicht, bei Zinsen je Kalenderjahr gelten die ältesten als zuerst getilgt, wie in der
Anrechnung (Kap. 5.3).
"""

from collections.abc import Mapping, Sequence
from datetime import date
from decimal import Decimal
from enum import StrEnum

from app.kern.geld import runde_auf_cent
from app.rechenwerk import Bestandteil, Gruppe, Tageszaehlung
from app.rechenwerk.berechnung import Abschnitt, Ergebnis
from app.rechenwerk.verjaehrung import FruehesteVerjaehrung
from app.rechenwerk.zinsen import zinstage

NULL = Decimal(0)


class Erledigung(StrEnum):
    BEZAHLT = "bezahlt"
    ERLEDIGT = "erledigt"
    """Ganz oder zum Teil durch einen Verzicht."""


Abzug = tuple[Decimal, bool]
"""Betrag und ob er ein Verzicht ist."""


def _abzuege(ergebnis: Ergebnis, kennung: str, gruppe: Gruppe) -> list[Abzug]:
    """Anrechnungen und Verzichte in der Reihenfolge ihrer Wirkung; am selben Tag zuerst die
    Zahlung (Kap. 5.2, E-58)."""
    zeilen = [
        (z.zahlung.datum, False, z.angerechnet)
        for z in ergebnis.anrechnungen
        if z.bestandteil == kennung and z.gruppe is gruppe
    ] + [
        (z.erlass.datum, True, z.erlassen)
        for z in ergebnis.erlasse
        if z.bestandteil == kennung and z.gruppe is gruppe
    ]
    return [(betrag, verzicht) for _, verzicht, betrag in sorted(zeilen, key=lambda z: z[:2])]


def _erledigung(von: Decimal, bis: Decimal, abzuege: Sequence[Abzug]) -> Erledigung | None:
    """Ob die Abzüge den Bereich zwischen ``von`` und ``bis`` der Summe ganz decken."""
    if sum((betrag for betrag, _ in abzuege), NULL) < bis:
        return None
    stand = NULL
    for betrag, verzicht in abzuege:
        if verzicht and stand < bis and stand + betrag > von:
            return Erledigung.ERLEDIGT
        stand += betrag
    return Erledigung.BEZAHLT


def _zinsen_bis(abschnitt: Abschnitt, tag: date, zaehlung: Tageszaehlung) -> Decimal:
    """Zinsen des Abschnitts bis einschließlich ``tag``, nach seinen Zinstagen geteilt."""
    if tag >= abschnitt.bis:
        return abschnitt.zins
    if tag < abschnitt.von or abschnitt.tage == 0:
        return NULL
    vortag = zinstage(abschnitt.von, abschnitt.bis, zaehlung, True) == abschnitt.tage
    tage = zinstage(abschnitt.von, tag, zaehlung, vortag)
    return runde_auf_cent(abschnitt.zins_exakt * tage / abschnitt.tage)


def erledigt(
    verjaehrung: Sequence[FruehesteVerjaehrung],
    bestandteile: Sequence[Bestandteil],
    ergebnis: Ergebnis,
    zaehlung: Tageszaehlung,
) -> Mapping[str, Erledigung]:
    """Gegenstände der Verjährung, von denen nichts mehr offen ist, und wodurch."""
    fertig: dict[str, Erledigung] = {}
    for b in bestandteile:
        eigene = [v.eintrag for v in verjaehrung if v.eintrag.bestandteil == b.kennung]
        zinsen = _abzuege(ergebnis, b.kennung, Gruppe.ZINSEN)
        davor = NULL
        for eintrag in sorted(eigene, key=lambda e: e.zinsen_bis or date.min):
            if eintrag.zinsen_bis is None:
                betraege = _abzuege(ergebnis, b.kennung, b.art.gruppe)
                wie = _erledigung(NULL, b.betrag, betraege)
            else:
                summe = sum(
                    (
                        _zinsen_bis(a, eintrag.zinsen_bis, zaehlung)
                        for a in ergebnis.abschnitte
                        if a.bestandteil == b.kennung
                    ),
                    NULL,
                )
                wie = _erledigung(davor, summe, zinsen)
                davor = summe
            if wie is not None:
                fertig[eintrag.gegenstand] = wie
    return fertig
