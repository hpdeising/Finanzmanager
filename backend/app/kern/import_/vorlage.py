# SPDX-License-Identifier: AGPL-3.0-or-later
"""Gemeinsames für Dateien, die das Programm ohne CSV-Profil an ihrer Kopfzeile erkennt
(Fachkonzept Kap. 5.7, 8; E-74, E-78).

Was die Spalten bedeuten, weiß die Vorlage im jeweiligen Modul. Meldungen nennen Zeile und Spalte,
nie den Wert.
"""

import json
from collections import Counter
from collections.abc import Callable, Iterable, Sequence
from dataclasses import dataclass
from typing import Any, Final, cast

from app.kern.import_.tabelle import (
    Dateiinhalt,
    KodierungError,
    Tabellenzeile,
    hat_ueberschriften,
    lies_tabelle,
    oeffne,
)
from app.kern.import_.umsatz import ImportUngueltigError

NEU_GESPEICHERT: Final = (
    "Ein anderes Programm hat die CSV-Datei mit anderen Trennzeichen neu gespeichert. Dabei können"
    " Stellen verloren gehen. Lade den Auszug neu herunter."
)


@dataclass(frozen=True, slots=True)
class Fehlerzeile:
    """Zeile, die sich nicht lesen lässt, und warum."""

    nummer: int
    fehler: str


def lies_vorlagentabelle(
    daten: Dateiinhalt,
    *,
    kopf: Sequence[str],
    bank: str,
    zeilen_hoechstens: int,
    bereite_vor: Callable[[str], str] | None = None,
) -> list[Tabellenzeile]:
    """Zeilen einer CSV-Datei in UTF-8 mit Komma oder einer Excel-Datei mit genau diesen
    Überschriften. ``bereite_vor`` siehe ``lies_tabelle``.

    Raises:
        ImportUngueltigError: wenn die Datei kein solcher Auszug, beschädigt, leer oder zu lang ist.
    """
    datei = oeffne(daten)
    if not hat_ueberschriften(datei, kopf):
        if datei.mappe is None and any(hat_ueberschriften(datei, kopf, t) for t in ";\t"):
            raise ImportUngueltigError(NEU_GESPEICHERT)
        msg = (
            f"Die Überschriften passen nicht zu einem Auszug von {bank}. Prüfe, ob du die "
            "richtige Datei gewählt hast."
        )
        raise ImportUngueltigError(msg)
    try:
        _, tabelle = lies_tabelle(
            datei, kodierung="utf-8", trennzeichen=",", erwartet=kopf, bereite_vor=bereite_vor
        )
    except KodierungError:
        msg = "Die Datei ist beschädigt. Bitte lade den Auszug neu herunter."
        raise ImportUngueltigError(msg) from None
    if not tabelle:
        msg = (
            "Die Datei hat keine Zeilen unter den Überschriften. Wähle beim Export einen "
            "längeren Zeitraum."
        )
        raise ImportUngueltigError(msg)
    if len(tabelle) > zeilen_hoechstens:
        zahl = f"{zeilen_hoechstens:_}".replace("_", ".")
        msg = (
            f"Die Datei hat mehr als {zahl} Zeilen. Lade den Auszug für einen kürzeren Zeitraum"
            " herunter."
        )
        raise ImportUngueltigError(msg)
    return tabelle


def pruefe_spaltenzahl(zeile: Tabellenzeile) -> None:
    """Raises:
    ImportUngueltigError: wenn die Zeile mehr Spalten hat als die Überschriften.
    """
    if zeile.ueberzaehlig:
        msg = "Die Zeile hat mehr Spalten als die Überschriften."
        raise ImportUngueltigError(msg)


# --- Merkmal ------------------------------------------------------------------------------------


def baue_merkmal(vorlage: str, angaben: Iterable[str], nummer: int) -> str:
    """Woran eine übernommene Zeile in einem anderen Auszug wiederzuerkennen ist. Es wird nur
    verschlüsselt gespeichert, nie als Hash (Kap. 11.1)."""
    return json.dumps([vorlage, *angaben, nummer], ensure_ascii=False, separators=(",", ":"))


def lies_merkmal(vorlage: str, merkmal: str) -> tuple[str, ...] | None:
    """Die Angaben, aus denen ``baue_merkmal`` das Merkmal gebildet hat; ``None`` bei einer
    anderen Vorlage."""
    name, *angaben, _ = json.loads(merkmal)
    return tuple(angaben) if name == vorlage else None


def baue_merkmale(vorlage: str, zeilen: Iterable[tuple[str, ...]]) -> list[str]:
    """Ein Merkmal je Zeile; gleiche Zeilen einer Datei werden durchgezählt."""
    gesehen: Counter[tuple[str, ...]] = Counter()
    ergebnis: list[str] = []
    for angaben in zeilen:
        gesehen[angaben] += 1
        ergebnis.append(baue_merkmal(vorlage, angaben, gesehen[angaben]))
    return ergebnis


def merkmalsangabe(merkmal: str, stelle: int) -> str:
    """Eine Angabe aus dem Merkmal; die Vorlage steht an Stelle 0."""
    return str(cast("list[Any]", json.loads(merkmal))[stelle])
