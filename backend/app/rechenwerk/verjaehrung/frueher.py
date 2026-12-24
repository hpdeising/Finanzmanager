# SPDX-License-Identifier: AGPL-3.0-or-later
"""Früheres Ende der Verjährung für eigene Forderungen (Fachkonzept Kap. 5.5, E-70).

Der Nutzer ist hier Gläubiger; eine zu spät angezeigte Verjährung schadet ihm. Wo ein Prüfpunkt
offen ist, rechnet das Programm deshalb jede zulässige Variante, auch in Kombination, und nennt
je Gegenstand das früheste Ende mit dem Grund. Entschieden wird damit kein Prüfpunkt.
"""

from collections.abc import Sequence
from dataclasses import dataclass
from datetime import date
from enum import StrEnum
from itertools import combinations, product
from typing import Final

from app.kern.stammdaten import Feiertagskalender, StammdatenFehlenError
from app.rechenwerk.anrechnung import Anrechnungszeile
from app.rechenwerk.berechnung import Abschnitt
from app.rechenwerk.eingaben import Bestandteil, Ereignis
from app.rechenwerk.verjaehrung.berechnung import (
    NeubeginnUmfang,
    Verjaehrung,
    Verjaehrungseinstellungen,
    verjaehrung_berechnen,
)


class Werktagswahl(StrEnum):
    """P-01: Verschiebt § 193 BGB das Ende der Verjährung auf den nächsten Werktag?"""

    FRUEHERES_ENDE = "frueheres_ende"
    VERSCHIEBEN = "verschieben"
    NICHT_VERSCHIEBEN = "nicht_verschieben"


class Neubeginnwahl(StrEnum):
    """P-02: Wirkt der Neubeginn durch Zahlung für alle Bestandteile oder nur für angerechnete?"""

    FRUEHERES_ENDE = "frueheres_ende"
    ALLE = "alle"
    ANGERECHNETE = "angerechnete"


class Ruecklastschriftwahl(StrEnum):
    """P-17: Lässt eine zurückgegebene Zahlung die Verjährung neu beginnen?"""

    FRUEHERES_ENDE = "frueheres_ende"
    NEUBEGINN = "neubeginn"
    KEIN_NEUBEGINN = "kein_neubeginn"


@dataclass(frozen=True, slots=True)
class Pruefpunkte:
    """Wahl je Forderung; ohne Wahl gilt das frühere Ende (Kap. 5.5, E-70)."""

    p01: Werktagswahl = Werktagswahl.FRUEHERES_ENDE
    p02: Neubeginnwahl = Neubeginnwahl.FRUEHERES_ENDE
    p17: Ruecklastschriftwahl = Ruecklastschriftwahl.FRUEHERES_ENDE


@dataclass(frozen=True, slots=True)
class FruehesteVerjaehrung:
    """``eintrag`` mit dem frühesten Ende; ``gruende`` nennt die offenen Fragen, von denen es
    abhängt. Ohne Gründe führen alle zulässigen Varianten zu diesem Ende."""

    eintrag: Verjaehrung
    gruende: tuple[str, ...] = ()


# Eine Variante: Werktagsregel, Neubeginn für alle Bestandteile, Neubeginn durch zurückgegebene
# Zahlungen, Neubeginn vor dem Anfang der Frist.
_Variante = tuple[bool, bool, bool, bool]

_GRUND: Final[tuple[dict[bool, str], ...]] = (
    {
        False: "Ob sich das Ende von einem Wochenende oder Feiertag auf den nächsten Werktag "
        "verschiebt, ist ungeklärt. Hier zählt der Tag ohne Verschiebung.",
        True: "Ob sich das Ende von einem Wochenende oder Feiertag auf den nächsten Werktag "
        "verschiebt, ist ungeklärt. Hier zählt der Tag mit Verschiebung.",
    },
    {
        False: "Ob eine Teilzahlung die Frist für alle Bestandteile neu beginnen lässt, ist "
        "ungeklärt. Hier zählt sie nur für den Bestandteil, auf den sie angerechnet ist.",
        True: "Ob eine Teilzahlung die Frist für alle Bestandteile neu beginnen lässt, ist "
        "ungeklärt. Hier zählt sie für alle.",
    },
    {
        False: "Ob eine zurückgegebene Zahlung die Frist neu beginnen lässt, ist ungeklärt. Hier "
        "zählt sie nicht.",
        True: "Ob eine zurückgegebene Zahlung die Frist neu beginnen lässt, ist ungeklärt. Hier "
        "zählt sie.",
    },
    {
        False: "Ungeklärt ist, ob ein Neubeginn vor dem Anfang der regelmäßigen Frist möglich "
        "ist. Hier zählt er nicht.",
        True: "Ungeklärt ist, ob ein Neubeginn vor dem Anfang der regelmäßigen Frist möglich "
        "ist. Hier läuft die Frist schon ab diesem Ereignis.",
    },
)


def _zulaessig(punkte: Pruefpunkte) -> tuple[tuple[bool, ...], ...]:
    """Zulässige Werte je Stelle der Variante, die zurückhaltende zuerst."""
    offen = (False, True)
    return (
        {
            Werktagswahl.FRUEHERES_ENDE: offen,
            Werktagswahl.VERSCHIEBEN: (True,),
            Werktagswahl.NICHT_VERSCHIEBEN: (False,),
        }[punkte.p01],
        {
            Neubeginnwahl.FRUEHERES_ENDE: offen,
            Neubeginnwahl.ALLE: (True,),
            Neubeginnwahl.ANGERECHNETE: (False,),
        }[punkte.p02],
        {
            Ruecklastschriftwahl.FRUEHERES_ENDE: offen,
            Ruecklastschriftwahl.NEUBEGINN: (True,),
            Ruecklastschriftwahl.KEIN_NEUBEGINN: (False,),
        }[punkte.p17],
        offen,
    )


def _gruende(beste: _Variante, enden: dict[_Variante, date | None]) -> tuple[str, ...]:
    """Die offenen Fragen, deren andere Antwort das Ende ändert.

    Ändert keine Frage allein etwas, nennt der Grund die kleinste Gruppe, die es gemeinsam tut.
    """
    stellen = range(len(beste))
    for anzahl in range(1, len(beste) + 1):
        beteiligt: set[int] = set()
        for gruppe in combinations(stellen, anzahl):
            w01, w02, w17, vor = (beste[i] != (i in gruppe) for i in stellen)
            andere = (w01, w02, w17, vor)
            if andere in enden and enden[andere] != enden[beste]:
                beteiligt.update(gruppe)
        if beteiligt:
            return tuple(_GRUND[i][beste[i]] for i in sorted(beteiligt))
    return ()


def frueheste_verjaehrung(
    bestandteile: Sequence[Bestandteil],
    ereignisse: Sequence[Ereignis],
    stichtag: date,
    kalender: Feiertagskalender,
    haushalt_land: str,
    punkte: Pruefpunkte,
    *,
    abschnitte: Sequence[Abschnitt],
    anrechnungen: Sequence[Anrechnungszeile],
) -> tuple[tuple[FruehesteVerjaehrung, ...], tuple[str, ...]]:
    """Je Gegenstand das früheste Ende der zulässigen Varianten, dazu die Warnungen (Kap. 5.5).

    Gerechnet wird jede Variante nach den Regeln aus Kap. 5.5 (§§ 195, 197, 199, 201, 204, 209,
    212 BGB); eine eigene Norm gibt es nicht. Reicht der Feiertagskalender für die Verschiebung
    nach § 193 BGB nicht, entfällt diese Variante, solange P-01 offen ist: Sie kann das Ende nur
    nach hinten schieben, das früheste bleibt gleich.

    Raises:
        StammdatenFehlenError: wenn der Feiertagskalender für eine fest gewählte Verschiebung
            oder für eine nötige Einspruchsfrist nichts weiß.
    """
    ergebnisse: dict[_Variante, tuple[Verjaehrung, ...]] = {}
    warnungen: tuple[str, ...] = ()
    werte = _zulaessig(punkte)
    for w01, w02, w17, vor in product(*werte):
        einstellungen = Verjaehrungseinstellungen(
            p01_193_bgb=w01,
            p17_ruecklastschrift_neubeginn=w17,
            p02_neubeginn=NeubeginnUmfang.ALLE if w02 else NeubeginnUmfang.ANGERECHNETE,
            neubeginn_vor_beginn=vor,
        )
        try:
            ergebnis = verjaehrung_berechnen(
                bestandteile,
                ereignisse,
                stichtag,
                kalender,
                haushalt_land,
                einstellungen=einstellungen,
                abschnitte=abschnitte,
                anrechnungen=anrechnungen,
            )
        except StammdatenFehlenError:
            if w01 and punkte.p01 is Werktagswahl.FRUEHERES_ENDE:
                continue
            raise
        ergebnisse[w01, w02, w17, vor] = ergebnis.eintraege
        warnungen = ergebnis.warnungen
    anzahl = len(next(iter(ergebnisse.values())))
    fertig: list[FruehesteVerjaehrung] = []
    for stelle in range(anzahl):
        enden = {variante: eintraege[stelle].ende for variante, eintraege in ergebnisse.items()}
        beste = min(enden, key=lambda v: (enden[v] or date.max, v))
        fertig.append(FruehesteVerjaehrung(ergebnisse[beste][stelle], _gruende(beste, enden)))
    return tuple(fertig), warnungen
