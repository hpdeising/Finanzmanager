# SPDX-License-Identifier: AGPL-3.0-or-later
"""Schriftverkehr einer Akte (Fachkonzept Kap. 4.5, E-57, E-62).

Ein Schriftverkehr ist ein Ereignis ``schriftverkehr`` mit Richtung, optionaler Art, Text und
optionaler Uhrzeit. Er wirkt auf nichts, was das Programm berechnet: nicht auf Zinsen,
Anrechnung, Fristen, Verjährung, Status und Merkmale. Er ist weder ein Anerkenntnis noch eine
letzte Verfahrenshandlung; wer das meint, erfasst es zusätzlich. Eine Norm setzt das nicht um.

Die Suche (E-62) läuft nur im Speicher über die entschlüsselten Texte, ohne Suchindex.
"""

from dataclasses import dataclass
from datetime import date, time
from typing import Final

from app.module.verbindlichkeiten.domain.begriffe import Ereignistyp, Schriftrichtung
from app.module.verbindlichkeiten.domain.eingaben import Ereignis
from app.module.verbindlichkeiten.domain.fehler import EingabeUngueltigError

TEXT_SCHRIFTVERKEHR: Final = 10_000
"""Höchstlänge des Textes in Zeichen (E-57)."""

SUCHE_LAENGE: Final = 200
"""Höchstlänge der Suchbegriffe in Zeichen; keine Rechtsregel."""

OHNE_WIRKUNG: Final = frozenset({Ereignistyp.SCHRIFTVERKEHR})
"""Ereignistypen, die in keine Berechnung eingehen (E-57)."""


@dataclass(frozen=True, slots=True)
class Schriftverkehr:
    """Ein Schriftverkehr, wie der Nutzer ihn erfasst oder ändert (E-57).

    Pflicht sind Datum, Richtung und ein Text, der nicht nur aus Leerraum besteht; der Text hat
    höchstens ``TEXT_SCHRIFTVERKEHR`` Zeichen. Art und Uhrzeit prüft ``Ereignis``.
    """

    datum: date
    richtung: Schriftrichtung
    text: str
    art: str | None = None
    uhrzeit: time | None = None

    def __post_init__(self) -> None:
        if not self.text.strip():
            msg = "Der Text des Schriftverkehrs ist leer."
            raise EingabeUngueltigError(msg)
        if len(self.text) > TEXT_SCHRIFTVERKEHR:
            msg = f"Der Text hat höchstens {TEXT_SCHRIFTVERKEHR:_} Zeichen.".replace("_", ".")
            raise EingabeUngueltigError(msg)
        _ = self.ereignis  # prüft Art und Uhrzeit

    @property
    def ereignis(self) -> Ereignis:
        """Das Ereignis ohne Text; der Text steht verschlüsselt in eigener Spalte (E-62)."""
        return Ereignis(
            Ereignistyp.SCHRIFTVERKEHR,
            self.datum,
            uhrzeit=self.uhrzeit,
            richtung=self.richtung,
            art=self.art,
        )


def passt_zur_suche(suche: str, *felder: str | None) -> bool:
    """Ob jedes Wort der Suche in einem der Felder steht, ohne Rücksicht auf Groß- und
    Kleinschreibung. Eine leere Suche passt immer."""
    woerter = suche.casefold().split()
    inhalte = [f.casefold() for f in felder if f]
    return all(any(wort in inhalt for inhalt in inhalte) for wort in woerter)
