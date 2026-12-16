# SPDX-License-Identifier: AGPL-3.0-or-later
"""Anmeldung verschlüsselter Texte beim Kern (Fachkonzept 11.1, E-62; CLAUDE.md, Modulgrenzen).

Jedes Modul meldet die Tabellen an, in denen es Texte mit dem DEK verschlüsselt, mit den
Spalten dieser Texte. Der Schlüsselwechsel (E-52) und die Stichprobe der Wiederherstellung
(E-44) gehen diese Liste durch; der Kern kennt die Tabellen sonst nicht.

Regeln für eine angemeldete Tabelle:

- Jede Zeile trägt eine Schlüsselversion für alle ihre Texte. Wer einen Text der Zeile schreibt,
  schreibt alle Texte der Zeile mit der aktuellen Version neu; so passt die Version immer zu
  jedem Text der Zeile.
- Die Zeile hat einen Primärschlüssel aus einer Spalte; er steht in den Zusatzdaten und ändert
  sich nie. Hat die Tabelle einen zusammengesetzten Primärschlüssel, nennt ``zeilenspalte``
  eine Spalte, die für sich eindeutig ist und sich nie ändert; sie tritt an seine Stelle.
- ``haushalt`` liefert die Bedingung, unter der eine Zeile zu einem Haushalt gehört.
- ``altes_format`` nennt, nur für Bestand aus der Zeit vor E-62, den Zweck der Zusatzdaten, mit
  dem diese Zeilen verschlüsselt sind (beim gemerkten Absender). Gelesen wird beides;
  geschrieben wird nur das neue Format.
- ``nachtrag`` verschlüsselt Altbestand, den eine Migration nicht verschlüsseln konnte, weil sie
  den DEK nicht kennt. Der Kern ruft ihn bei jedem Zugang mit dem DEK auf (Anmeldung,
  Einrichtung, Passwort vergessen, Einladung), in derselben Transaktion und für den Benutzer,
  der sich anmeldet. Ohne Altbestand tut er nichts.
"""

import re
import uuid
from collections.abc import Callable
from dataclasses import dataclass
from typing import Final, cast

from sqlalchemy import ColumnElement, LargeBinary, Table, UniqueConstraint, inspect
from sqlalchemy.orm import DeclarativeBase, Session

from app.kern.sicherheit.schluesselbund import Schluesselbund

KENNUNG: Final = re.compile(r"[a-z_]+\.[a-z0-9_]+")

Haushaltsbedingung = Callable[[uuid.UUID], ColumnElement[bool]]
"""Haushalt → Bedingung auf der Tabelle, etwa ``Akte.haushalt_id == haushalt_id``."""

AltesFormat = Callable[[str, int], str]
"""(Zeile, Schlüsselversion) → Zweck der Zusatzdaten im Format vor E-62."""

Nachtrag = Callable[[Session, uuid.UUID, Schluesselbund], None]
"""(Sitzung, Haushalt, Schlüsselbund) → Altbestand des Haushalts verschlüsseln, ohne Commit."""


def _eindeutig(tabelle: Table, name: str) -> bool:
    """Die Spalte ist für sich eindeutig: einziger Primärschlüssel, ``unique`` oder einzige
    Spalte einer Eindeutigkeitsbedingung."""
    if name not in tabelle.c:
        return False
    spalte = tabelle.c[name]
    if spalte.unique or [c.name for c in tabelle.primary_key.columns] == [name]:
        return True
    return any(
        isinstance(bedingung, UniqueConstraint) and [c.name for c in bedingung.columns] == [name]
        for bedingung in tabelle.constraints
    )


@dataclass(frozen=True, slots=True)
class Texttabelle:
    """Eine Tabelle mit verschlüsselten Texten; ``kennung`` hat die Form ``<modul>.<name>``."""

    kennung: str
    modell: type[DeclarativeBase]
    spalten: tuple[str, ...]
    haushalt: Haushaltsbedingung
    schluesselversion: str = "schluesselversion"
    altes_format: AltesFormat | None = None
    nachtrag: Nachtrag | None = None
    zeilenspalte: str | None = None
    """Statt des Primärschlüssels: eine eindeutige Spalte, die die Zeile kennzeichnet."""

    def __post_init__(self) -> None:
        if KENNUNG.fullmatch(self.kennung) is None:
            msg = "Kennung muss die Form <modul>.<name> haben (Kleinbuchstaben, Ziffern, _)."
            raise ValueError(msg)
        tabelle = self.tabelle
        schluessel = list(tabelle.primary_key.columns)
        if self.zeilenspalte is not None:
            if not _eindeutig(tabelle, self.zeilenspalte):
                msg = f"{tabelle.name}.{self.zeilenspalte} ist keine eindeutige Spalte."
                raise ValueError(msg)
        elif len(schluessel) != 1:
            msg = f"Die Tabelle {tabelle.name} braucht einen Primärschlüssel aus einer Spalte."
            raise ValueError(msg)
        if not self.spalten:
            msg = f"Für die Tabelle {tabelle.name} ist keine Textspalte angegeben."
            raise ValueError(msg)
        for name in self.spalten:
            if name not in tabelle.c or not isinstance(tabelle.c[name].type, LargeBinary):
                msg = f"{tabelle.name}.{name} ist keine Spalte für Bytes."
                raise ValueError(msg)
        if self.schluesselversion not in tabelle.c:
            msg = f"Der Tabelle {tabelle.name} fehlt die Spalte {self.schluesselversion}."
            raise ValueError(msg)

    @property
    def tabelle(self) -> Table:
        return cast("Table", inspect(self.modell).local_table)

    @property
    def name(self) -> str:
        return self.tabelle.name

    @property
    def zeile(self) -> str:
        """Name der Spalte, die die Zeile kennzeichnet: ``zeilenspalte`` oder der
        Primärschlüssel."""
        if self.zeilenspalte is not None:
            return self.zeilenspalte
        return next(iter(self.tabelle.primary_key.columns)).name


class Textregister:
    """Angemeldete Tabellen; dieselbe Anmeldung zweimal ist harmlos, eine andere ein Fehler."""

    def __init__(self) -> None:
        self._tabellen: dict[str, Texttabelle] = {}

    def melde_an(self, eintrag: Texttabelle) -> None:
        vorhanden = self._tabellen.get(eintrag.kennung)
        if vorhanden is not None and vorhanden != eintrag:
            msg = f"Unter {eintrag.kennung} ist schon eine andere Tabelle angemeldet."
            raise ValueError(msg)
        andere = [t for t in self._tabellen.values() if t.name == eintrag.name and t != eintrag]
        if andere:
            msg = f"Die Tabelle {eintrag.name} ist schon unter {andere[0].kennung} angemeldet."
            raise ValueError(msg)
        self._tabellen[eintrag.kennung] = eintrag

    def kennungen(self) -> tuple[str, ...]:
        return tuple(sorted(self._tabellen))

    def tabellen(self) -> tuple[Texttabelle, ...]:
        return tuple(self._tabellen[k] for k in sorted(self._tabellen))


# Das Register der laufenden Anwendung; Module melden sich beim Import an. Befehle des Kerns,
# die Module brauchen, laden sie vorher (``app.kern.module``).
REGISTER: Final = Textregister()
