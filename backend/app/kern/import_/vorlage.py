# SPDX-License-Identifier: AGPL-3.0-or-later
"""Gemeinsames für Dateien, die das Programm ohne CSV-Profil an ihrer Kopfzeile erkennt
(Fachkonzept Kap. 5.7, 8; E-74, E-78).

Was die Spalten bedeuten, weiß die Vorlage im jeweiligen Modul. Meldungen nennen Zeile und Spalte,
nie den Wert.
"""

import csv
import json
from collections import Counter
from collections.abc import Iterable, Sequence
from dataclasses import dataclass
from typing import Any, Final, cast

from app.kern.import_.csv_profil import lies_tabelle
from app.kern.import_.umsatz import ImportUngueltigError

# Anfang einer Datei .xlsx (ZIP) und einer Datei .xls (OLE).
_EXCEL: Final = (b"PK\x03\x04", b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1")
AUS_EXCEL: Final = (
    "Die Datei wurde in Excel gespeichert. Bitte lade den Auszug neu herunter und öffne ihn nicht."
)

type Tabellenzeile = dict[str, str | None]


@dataclass(frozen=True, slots=True)
class Fehlerzeile:
    """Zeile, die sich nicht lesen lässt, und warum."""

    nummer: int
    fehler: str


def pruefe_kein_excel(daten: bytes) -> None:
    """Raises:
    ImportUngueltigError: bei einer Excel-Datei, gleich welcher Endung.
    """
    if daten.startswith(_EXCEL):
        raise ImportUngueltigError(AUS_EXCEL)


def hat_kopf(daten: bytes, kopf: Sequence[str]) -> bool:
    """Ob die erste Zeile genau diese Überschriften nennt, in beliebiger Reihenfolge."""
    try:
        erste = daten.split(b"\n", 1)[0].decode("utf-8-sig")
    except UnicodeDecodeError:
        return False
    return _nennt(erste, kopf, ",")


def _nennt(zeile: str, kopf: Sequence[str], trennzeichen: str) -> bool:
    spalten = [s for z in csv.reader([zeile.strip()], delimiter=trennzeichen) for s in z]
    return sorted(s.strip() for s in spalten) == sorted(kopf)


def lies_vorlagentabelle(
    daten: bytes, *, kopf: Sequence[str], bank: str, zeilen_hoechstens: int
) -> list[tuple[int, Tabellenzeile]]:
    """Zeilen einer CSV-Datei in UTF-8 mit Komma und genau diesen Überschriften, je mit ihrer
    Nummer.

    Raises:
        ImportUngueltigError: wenn die Datei kein solcher Auszug, beschädigt, leer oder zu lang ist.
    """
    pruefe_kein_excel(daten)
    if not hat_kopf(daten, kopf):
        erste = daten.split(b"\n", 1)[0].decode("utf-8-sig", "replace")
        if _nennt(erste, kopf, ";") or _nennt(erste, kopf, "\t"):
            raise ImportUngueltigError(AUS_EXCEL)
        msg = (
            f"Die Überschriften passen nicht zu einem Auszug von {bank}. Prüfe, ob du die "
            "richtige Datei gewählt hast."
        )
        raise ImportUngueltigError(msg)
    try:
        _, tabelle = lies_tabelle(daten, kodierung="utf-8", trennzeichen=",")
    except (ImportUngueltigError, csv.Error):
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


def pruefe_spaltenzahl(zeile: Tabellenzeile, kopf: Sequence[str]) -> None:
    """Raises:
    ImportUngueltigError: wenn die Zeile mehr Spalten hat als die Überschriften.
    """
    if len(zeile) > len(kopf):  # csv.DictReader sammelt überzählige Spalten.
        msg = "Die Zeile hat mehr Spalten als die Überschriften."
        raise ImportUngueltigError(msg)


# --- Merkmal ------------------------------------------------------------------------------------


def baue_merkmal(vorlage: str, angaben: Iterable[str], nummer: int) -> str:
    """Woran eine übernommene Zeile in einem anderen Auszug wiederzuerkennen ist. Es wird nur
    verschlüsselt gespeichert, nie als Hash (Kap. 11.1)."""
    return json.dumps([vorlage, *angaben, nummer], ensure_ascii=False, separators=(",", ":"))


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
