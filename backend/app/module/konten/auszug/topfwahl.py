# SPDX-License-Identifier: AGPL-3.0-or-later
"""Zu welchem Topf eine Auszahlung ohne Namen gehört (Fachkonzept Kap. 5.10, Nummern 11 bis 13;
E-78).

Reine Rechnung ohne Datenbank. Je Topf rechnet sie mit, was er höchstens enthalten kann. Eindeutig
ist eine Auszahlung nur, wenn genau ein Topf sie decken kann; geraten wird nicht.
"""

from collections.abc import Hashable, Iterable, Mapping
from dataclasses import dataclass, field
from decimal import Decimal

NULL = Decimal(0)


@dataclass(frozen=True, slots=True)
class Bewegung[Topf: Hashable]:
    """Ein Umsatz des Kontos samt seinen Töpfen, in zeitlicher Reihenfolge."""

    betrag: Decimal = field(repr=False)
    topf: Topf | None = None
    offen: Hashable = None
    """Kennung einer Zeile, für die ein Topf gesucht wird; sonst steht die Zuordnung fest."""
    stand_vorher: Decimal | None = field(default=None, repr=False)
    """Kontostand der Bank vor diesem Umsatz, wenn die Datei ihn nennt."""
    nur_vorschlag: bool = False
    """Nie eindeutig, weil sich der Anfangsbestand eines Topfs danach richtet (Nummer 9)."""


@dataclass(frozen=True, slots=True)
class Topfwahl[Topf: Hashable]:
    """``topf`` steht nur da, wenn er eindeutig ist; sonst nennt ``moeglich`` die Vorschläge."""

    topf: Topf | None
    moeglich: tuple[Topf, ...]


def waehle_toepfe[Topf: Hashable](
    bewegungen: Iterable[Bewegung[Topf]],
    *,
    anfaenge: Mapping[Topf, Decimal],
    ohne_topf: Decimal | None,
) -> dict[Hashable, Topfwahl[Topf]]:
    """``anfaenge`` nennt alle Töpfe mit ihrem Anfangsbestand, ``ohne_topf`` den Teil des Anfangs,
    der zu keinem gehört; ist er unbekannt, ist keine Auszahlung eindeutig. Liefert je offener
    Zeile die Wahl."""
    stand = dict(anfaenge)
    unklar = Decimal("Infinity") if ohne_topf is None else max(ohne_topf, NULL)
    ergebnis: dict[Hashable, Topfwahl[Topf]] = {}

    def nimm(topf: Topf, betrag: Decimal) -> None:
        """Was ein Topf mehr hergibt, als er nachweislich hat, stammt aus dem Unklaren."""
        nonlocal unklar
        rest = stand.get(topf, NULL) + betrag
        if rest < 0:
            unklar = max(unklar + rest, NULL)
            rest = NULL
        stand[topf] = rest

    for b in bewegungen:
        if b.topf is not None:
            nimm(b.topf, b.betrag)
            continue
        if b.betrag > 0:
            unklar += b.betrag
            if b.offen is not None:
                ergebnis[b.offen] = Topfwahl(None, tuple(stand))
            continue
        if b.offen is None:
            continue
        noetig = -b.betrag
        deckung = b.stand_vorher is None or noetig <= b.stand_vorher
        moeglich = tuple(t for t, s in stand.items() if deckung and noetig <= s + unklar)
        eindeutig = (
            moeglich[0] if len(moeglich) == 1 and noetig > unklar and not b.nur_vorschlag else None
        )
        ergebnis[b.offen] = Topfwahl(eindeutig, moeglich)
        if eindeutig is not None:
            nimm(eindeutig, b.betrag)
    return ergebnis
