# SPDX-License-Identifier: AGPL-3.0-or-later
"""Welche Datei wie gelesen wird (Fachkonzept Kap. 8; E-68, E-78).

Eine weitere Bank bekommt einen Wert in ``Auszugsformat``, eine Umsetzung von ``Kontovorlage`` und
einen Eintrag in ``VORLAGEN``.
"""

from collections.abc import Mapping
from datetime import datetime
from typing import Final

from app.kern.import_ import CsvProfil, Dateiinhalt, Format, oeffne
from app.module.konten.auszug import geldmarkt, revolut
from app.module.konten.auszug.datei import (
    Auszugsdatei,
    Gegenkonto,
    Kontovorlage,
    lies_ohne_vorlage,
)
from app.module.konten.db import Auszugsformat, Kontotyp
from app.module.konten.fehler import EingabeUngueltigError

VORLAGEN: Final[Mapping[Auszugsformat, Kontovorlage]] = {
    Auszugsformat.REVOLUT: revolut.VORLAGE,
    Auszugsformat.REVOLUT_GELDMARKT: geldmarkt.VORLAGE,
}


def erkenne_format(daten: Dateiinhalt) -> Auszugsformat:
    """Vorlage an der Kopfzeile, CAMT.053 am ersten Zeichen, sonst CSV, auch bei Excel.

    Raises:
        ImportUngueltigError: bei einer Excel-Datei, die sich nicht lesen lässt.
    """
    datei = oeffne(daten)
    for name, vorlage in VORLAGEN.items():
        if vorlage.passt(datei):
            return name
    anfang = datei.daten[:1000].removeprefix(b"\xef\xbb\xbf").lstrip()
    return Auszugsformat.CAMT053 if anfang.startswith(b"<") else Auszugsformat.CSV


def lies_auszug(daten: Dateiinhalt, profil: CsvProfil | None) -> Auszugsdatei:
    """Datei lesen, nur im Speicher; ein CSV-Profil zählt nur bei CSV ohne Vorlage.

    Raises:
        ImportUngueltigError: wenn sich die Datei nicht lesen lässt.
        EingabeUngueltigError: wenn sie ein CSV-Profil braucht und keins gewählt ist.
    """
    datei = oeffne(daten)
    dateiformat = erkenne_format(datei)
    if dateiformat in VORLAGEN:
        return VORLAGEN[dateiformat].lies(datei)
    if dateiformat is Auszugsformat.CAMT053:
        return lies_ohne_vorlage(datei, Format.CAMT053, None)
    if profil is None:
        msg = "Für diese Datei gibt es keine Vorlage. Wähle ein CSV-Profil."
        raise EingabeUngueltigError(msg)
    return lies_ohne_vorlage(datei, Format.CSV, profil)


def topfname(texte: tuple[str | None, ...]) -> str | None:
    """Name eines Topfs in den Texten eines Umsatzes, wie ihn eine der Vorlagen kennt."""
    return next(
        (
            name
            for text in texte
            if text is not None
            for vorlage in VORLAGEN.values()
            if (name := vorlage.topfname(text)) is not None
        ),
        None,
    )


def gegenkonto(text: str, waehrung: str, art: Kontotyp) -> tuple[Auszugsformat, Gegenkonto] | None:
    """Eigenes Konto, das ein fester Text einer der Vorlagen als andere Seite nennt (E-80)."""
    for name, vorlage in VORLAGEN.items():
        gefunden = vorlage.gegenkonto(text, waehrung, art)
        if gefunden is not None:
            return name, gefunden
    return None


def vorlage_von(merkmal: str) -> Auszugsformat | None:
    """Vorlage, aus deren Datei die Zeile mit diesem Merkmal stammt."""
    return next((n for n, v in VORLAGEN.items() if v.beginn(merkmal) is not None), None)


def beginn(merkmal: str) -> datetime | None:
    """Zeitpunkt des Beginns aus dem Merkmal einer Zeile, wenn ihre Vorlage ihn nennt."""
    zeitpunkte = (vorlage.beginn(merkmal) for vorlage in VORLAGEN.values())
    return next((z for z in zeitpunkte if z is not None), None)
