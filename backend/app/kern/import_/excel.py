# SPDX-License-Identifier: AGPL-3.0-or-later
"""Excel-Dateien (.xlsx) einlesen (Fachkonzept Kap. 8, 11.1; E-79).

Excel-Dateien sind nicht vertrauenswürdig. Gelesen werden sie nur in einem eigenen Prozess
(``excelprozess``), mit Grenzen für Zeit, Speicher, entpackte Größe, Zeilen, Spalten und Text. Die
Meldungen sind fest und nennen keinen Inhalt.
"""

import json
import threading
from collections.abc import Mapping
from dataclasses import dataclass, field
from enum import StrEnum
from pathlib import Path
from typing import Any, Final

from app.kern.import_.umsatz import ImportUngueltigError
from app.kern.import_.zeichensatz import wandle_zurueck
from app.kern.leseprozess import Abbruch, LeseprozessError, lies_im_prozess

_SKRIPT: Final = Path(__file__).with_name("excelprozess.py")
_ZIP: Final = b"PK\x03\x04"
_OLE: Final = b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1"
"""Anfang einer Datei .xls und einer .xlsx mit Passwort."""
_VERSCHLUESSELT: Final = "EncryptedPackage".encode("utf-16-le")
_AUSGABE_HOECHSTENS: Final = 100 * 1024 * 1024


@dataclass(frozen=True, slots=True)
class Excelgrenzen:
    """Produkteinstellungen aus Fachkonzept 11.1, keine Rechtsregeln."""

    sekunden: int = 20
    speicher: int = 512 * 1024 * 1024
    entpackt: int = 100 * 1024 * 1024
    eintraege: int = 1_000
    zeilen: int = 100_000
    spalten: int = 200
    zeichen: int = 20_000_000


GRENZEN: Final = Excelgrenzen()
# Zwei Dateien gleichzeitig genügen; mehr belegten nur Speicher.
_PLAETZE: Final = threading.BoundedSemaphore(2)


class Lesefehler(StrEnum):
    ALTES_FORMAT = "altes_format"
    PASSWORT = "passwort"
    MAKROS = "makros"
    KEINE_TABELLE = "keine_tabelle"
    LEER = "leer"
    GROSS = "gross"
    ZEIT = "zeit"
    SPEICHER = "speicher"
    UNLESBAR = "unlesbar"


_SPEICHERE: Final = "Öffne sie in Excel und speichere sie als „Excel-Arbeitsmappe (.xlsx)“"
_TEILE_AUF: Final = "Lade die Umsätze für einen kürzeren Zeitraum herunter."
MELDUNGEN: Final[Mapping[Lesefehler, str]] = {
    Lesefehler.ALTES_FORMAT: (
        f"Die Datei ist im alten Excel-Format (.xls) gespeichert. {_SPEICHERE}."
    ),
    Lesefehler.PASSWORT: f"Die Excel-Datei ist mit einem Passwort geschützt. {_SPEICHERE}, ohne"
    " Passwort.",
    Lesefehler.MAKROS: f"Die Excel-Datei enthält Makros. {_SPEICHERE}, ohne Makros.",
    Lesefehler.KEINE_TABELLE: (
        "Die Datei ist weder CSV noch Excel (.xlsx). Ist es ein Archiv, entpacke es und wähle die"
        " Datei darin."
    ),
    Lesefehler.LEER: (
        "Die Excel-Datei hat keine Zeilen. Prüfe, ob du die richtige Datei gewählt hast."
    ),
    Lesefehler.GROSS: f"Die Excel-Datei ist zu groß. {_TEILE_AUF}",
    Lesefehler.ZEIT: (
        f"Das Lesen der Excel-Datei hat zu lange gedauert und wurde abgebrochen. {_TEILE_AUF}"
    ),
    Lesefehler.SPEICHER: f"Die Excel-Datei ist zu groß. {_TEILE_AUF}",
    Lesefehler.UNLESBAR: (
        "Die Excel-Datei ist beschädigt oder lässt sich nicht lesen. Lade die Datei neu herunter."
    ),
}
_ABBRUCH: Final = {
    Abbruch.ZEIT: Lesefehler.ZEIT,
    Abbruch.SPEICHER: Lesefehler.SPEICHER,
    Abbruch.AUSGABE: Lesefehler.GROSS,
}


class ExcelNichtLesbarError(ImportUngueltigError):
    """Die Datei lässt sich nicht lesen; ``str()`` ist die feste Meldung für die Person."""

    def __init__(self, art: Lesefehler) -> None:
        super().__init__(MELDUNGEN[art])
        self.art = art


class Zellart(StrEnum):
    """Wie in ``excelprozess``."""

    TEXT = "t"
    ZAHL = "z"
    UNKLAR = "u"
    """Zahl, deren Format zeigt, dass Excel die Schreibweise umgedeutet hat, etwa mit
    Tausendertrennung und ohne Nachkommastellen."""
    DATUM = "d"
    FORMEL = "f"
    ANDERES = "x"
    """Wahrheitswert oder Fehlerwert."""


@dataclass(frozen=True, slots=True)
class Zelle:
    art: Zellart
    wert: str = field(repr=False)
    """Text oder der Rohwert der Zahl, wie er in der Datei steht."""


@dataclass(frozen=True, slots=True)
class Blatt:
    """Ein sichtbares Blatt mit Inhalt."""

    nummer: int
    """Platz in der Datei, ab 1, mit den ausgeblendeten."""
    name: str = field(repr=False)
    zeilen: Mapping[int, Mapping[int, Zelle]] = field(repr=False)
    """Zellen nach Nummer von Zeile und Spalte, ohne leere."""
    zeichen_eindeutig: bool
    """Falsch, wenn sich falsch gelesene Umlaute nicht alle zurückwandeln lassen."""


@dataclass(frozen=True, slots=True)
class Mappe:
    blaetter: tuple[Blatt, ...]
    ab_1904: bool
    """Ob Excel die Tage ab 1904 zählt statt ab 1900."""


def ist_excel(daten: bytes) -> bool:
    """Am Inhalt erkannt, gleich welcher Endung; auch Formate, die sich nicht lesen lassen."""
    return daten.startswith((_ZIP, _OLE))


def lies_mappe(daten: bytes, grenzen: Excelgrenzen = GRENZEN) -> Mappe:
    """Alle sichtbaren Blätter mit Inhalt; wartet, bis der Prozess fertig oder abgebrochen ist.

    Raises:
        ExcelNichtLesbarError: wenn eine Grenze erreicht oder die Datei nicht lesbar oder leer ist.
    """
    if daten.startswith(_OLE):
        passwort = _VERSCHLUESSELT in daten
        raise ExcelNichtLesbarError(Lesefehler.PASSWORT if passwort else Lesefehler.ALTES_FORMAT)
    try:
        with _PLAETZE:
            ausgabe = lies_im_prozess(
                _SKRIPT,
                daten,
                argumente=(
                    grenzen.speicher,
                    grenzen.sekunden,
                    grenzen.eintraege,
                    grenzen.entpackt,
                    grenzen.zeilen,
                    grenzen.spalten,
                    grenzen.zeichen,
                ),
                sekunden=grenzen.sekunden,
                ausgabe_hoechstens=_AUSGABE_HOECHSTENS,
            )
    except LeseprozessError as fehler:
        raise ExcelNichtLesbarError(_ABBRUCH[fehler.abbruch]) from None
    try:
        mappe = _baue(ausgabe)
    except ExcelNichtLesbarError:
        raise
    except (ValueError, KeyError, TypeError):
        raise ExcelNichtLesbarError(Lesefehler.UNLESBAR) from None
    if not mappe.blaetter:
        raise ExcelNichtLesbarError(Lesefehler.LEER)
    return mappe


def _baue(ausgabe: bytes) -> Mappe:
    """Raises:
    ExcelNichtLesbarError: mit dem Grund, den der Prozess nennt.
    ValueError, KeyError, TypeError: wenn die Ausgabe nicht vollständig ist.
    """
    *zeilen, letzte = ausgabe.splitlines()
    schluss: dict[str, Any] = json.loads(letzte)
    if "fehler" in schluss:
        raise ExcelNichtLesbarError(Lesefehler(schluss["fehler"]))
    blaetter: list[tuple[int, str, dict[int, dict[int, Zelle]]]] = []
    for zeile in zeilen:
        eintrag: dict[str, Any] = json.loads(zeile)
        if "blatt" in eintrag:
            nummer, name = eintrag["blatt"]
            blaetter.append((int(nummer), str(name), {}))
        else:
            blaetter[-1][2][int(eintrag["zeile"])] = {
                int(spalte): Zelle(Zellart(art), str(wert))
                for spalte, art, wert in eintrag["zellen"]
            }
    return Mappe(
        tuple(_blatt(nummer, name, inhalt) for nummer, name, inhalt in blaetter if inhalt),
        ab_1904=bool(schluss["ende"]),
    )


def _blatt(nummer: int, name: str, zeilen: dict[int, dict[int, Zelle]]) -> Blatt:
    texte = {z.wert for zeile in zeilen.values() for z in zeile.values() if z.art is Zellart.TEXT}
    neu, eindeutig = wandle_zurueck(texte)
    if neu:
        for zeile in zeilen.values():
            for spalte, zelle in zeile.items():
                if zelle.art is Zellart.TEXT and zelle.wert in neu:
                    zeile[spalte] = Zelle(Zellart.TEXT, neu[zelle.wert])
    return Blatt(nummer, name, zeilen, eindeutig)
