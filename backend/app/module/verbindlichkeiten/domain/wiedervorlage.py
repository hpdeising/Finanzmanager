# SPDX-License-Identifier: AGPL-3.0-or-later
"""Wiedervorlagen (Fachkonzept Kap. 4.5, 5.4, 10; E-57, E-62).

Eine Wiedervorlage ist ein Termin, den der Nutzer einträgt, mit Betreff, Kategorie, fällig am,
erledigt am und Notiz. Sie hat keine Norm und ist keine Frist im Sinne von Kap. 5.4; berechnete
Fristen werden nie gespeichert. Sie warnt 7 Tage vorher und am Tag selbst (E-57). Sie wird
erledigt statt gelöscht; löschen lässt sich nur ein falsch angelegter Eintrag.

Der Betreff bleibt lesbar, damit Listen und Sortierung ohne Umweg funktionieren; die Notiz wird
mit dem DEK verschlüsselt (E-62). Meldungen nennen nie den Wert.
"""

import re
from dataclasses import dataclass
from datetime import date
from enum import StrEnum
from typing import Final

from app.module.verbindlichkeiten.domain.begriffe import Wiedervorlagekategorie
from app.module.verbindlichkeiten.domain.fehler import EingabeUngueltigError

VORLAUF_WIEDERVORLAGE: Final = 7
"""So viele Tage vor dem Fälligkeitstag beginnt die Warnung (E-57)."""

BETREFF_LAENGE: Final = 300
"""Höchstlänge des Betreffs in Zeichen, eine Zeile (Kap. 4.5)."""

NOTIZ_WIEDERVORLAGE: Final = 20_000
"""Höchstlänge der Notiz in Zeichen (Kap. 4.5)."""

_STEUERZEICHEN: Final = re.compile(r"[\x00-\x1f\x7f]")


class Wiedervorlagestand(StrEnum):
    """Stand einer Wiedervorlage an einem Tag (E-57).

    ``bald``: fällig in höchstens ``VORLAUF_WIEDERVORLAGE`` Tagen; ``heute``: am Fälligkeitstag;
    ``ueberfaellig``: danach, solange sie nicht erledigt ist. ``bald``, ``heute`` und
    ``ueberfaellig`` warnen.
    """

    OFFEN = "offen"
    BALD = "bald"
    HEUTE = "heute"
    UEBERFAELLIG = "ueberfaellig"
    ERLEDIGT = "erledigt"


@dataclass(frozen=True, slots=True)
class Wiedervorlage:
    """Was der Nutzer an einer Wiedervorlage angibt (Kap. 4.5, E-57).

    Der Betreff ist Pflicht, eine Zeile bis ``BETREFF_LAENGE`` Zeichen; sein Rand fällt weg.
    Eine Notiz nur aus Leerraum ist keine; sonst bleibt sie, wie eingegeben.
    """

    betreff: str
    kategorie: Wiedervorlagekategorie
    faellig_am: date
    erledigt_am: date | None = None
    notiz: str | None = None

    def __post_init__(self) -> None:
        betreff = self.betreff.strip()
        if not betreff:
            msg = "Eine Wiedervorlage braucht einen Betreff."
            raise EingabeUngueltigError(msg)
        if _STEUERZEICHEN.search(betreff):
            msg = "Der Betreff steht in einer Zeile, ohne Zeilenumbruch."
            raise EingabeUngueltigError(msg)
        if len(betreff) > BETREFF_LAENGE:
            msg = f"Der Betreff hat höchstens {BETREFF_LAENGE} Zeichen."
            raise EingabeUngueltigError(msg)
        object.__setattr__(self, "betreff", betreff)
        if self.notiz is not None and not self.notiz.strip():
            object.__setattr__(self, "notiz", None)
        elif self.notiz is not None and len(self.notiz) > NOTIZ_WIEDERVORLAGE:
            msg = f"Die Notiz hat höchstens {NOTIZ_WIEDERVORLAGE:_} Zeichen.".replace("_", ".")
            raise EingabeUngueltigError(msg)


def stand_der_wiedervorlage(
    faellig_am: date, erledigt_am: date | None, heute: date
) -> Wiedervorlagestand:
    """Stand einer Wiedervorlage am Tag ``heute``: Sie warnt 7 Tage vorher und am Tag selbst
    und ist danach überfällig, bis sie erledigt ist (E-57). Keine Norm, keine Frist im Sinne
    von Kap. 5.4."""
    if erledigt_am is not None:
        return Wiedervorlagestand.ERLEDIGT
    tage = (faellig_am - heute).days
    if tage < 0:
        return Wiedervorlagestand.UEBERFAELLIG
    if tage == 0:
        return Wiedervorlagestand.HEUTE
    if tage <= VORLAUF_WIEDERVORLAGE:
        return Wiedervorlagestand.BALD
    return Wiedervorlagestand.OFFEN
