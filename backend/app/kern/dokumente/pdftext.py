# SPDX-License-Identifier: AGPL-3.0-or-later
"""Textebene eines PDF auf dem eigenen Rechner auslesen (Fachkonzept 11.1, E-67).

PDFs sind nicht vertrauenswürdig. Gelesen werden sie deshalb nur in einem eigenen Prozess
(``pdfprozess``) ohne Umgebungsvariablen und Schlüssel, mit Grenzen für Zeit, Speicher, Seiten
und Text. Was der Prozess an Fehlern ausgibt, wird verworfen; die Meldungen hier sind fest und
nennen keinen Inhalt.
"""

import json
import threading
from dataclasses import dataclass, field
from enum import StrEnum
from pathlib import Path
from typing import Any, Final, cast

from app.kern.leseprozess import Abbruch, LeseprozessError, lies_im_prozess

_SKRIPT: Final = Path(__file__).with_name("pdfprozess.py")


@dataclass(frozen=True, slots=True)
class Lesegrenzen:
    """Produkteinstellungen aus Fachkonzept 11.1, keine Rechtsregeln."""

    sekunden: int = 20
    speicher: int = 512 * 1024 * 1024
    seiten: int = 50
    zeichen: int = 400_000


GRENZEN: Final = Lesegrenzen()
# Zwei Dokumente gleichzeitig genügen; mehr belegten nur Speicher.
_PLAETZE: Final = threading.BoundedSemaphore(2)


class Lesefehler(StrEnum):
    VERSCHLUESSELT = "verschluesselt"
    SEITEN = "seiten"
    ZEICHEN = "zeichen"
    ZEIT = "zeit"
    SPEICHER = "speicher"
    UNLESBAR = "unlesbar"


MELDUNGEN: Final[dict[Lesefehler, str]] = {
    Lesefehler.VERSCHLUESSELT: "Das PDF ist mit einem Passwort geschützt.",
    Lesefehler.SEITEN: "Das PDF hat zu viele Seiten; auslesen lassen sich höchstens 50.",
    Lesefehler.ZEICHEN: "Das PDF enthält zu viel Text zum Auslesen.",
    Lesefehler.ZEIT: "Das Lesen des PDF hat zu lange gedauert und wurde abgebrochen.",
    Lesefehler.SPEICHER: "Das PDF ist zu aufwendig zum Auslesen und wurde abgebrochen.",
    Lesefehler.UNLESBAR: "Das PDF ist beschädigt oder lässt sich nicht lesen.",
}
_ABBRUCH: Final = {
    Abbruch.ZEIT: Lesefehler.ZEIT,
    Abbruch.SPEICHER: Lesefehler.SPEICHER,
    Abbruch.AUSGABE: Lesefehler.ZEICHEN,
}


class PdfNichtLesbarError(Exception):
    """Das PDF lässt sich nicht auslesen; ``str()`` ist die feste Meldung für die Person."""

    def __init__(self, art: Lesefehler) -> None:
        super().__init__(MELDUNGEN[art])
        self.art = art


@dataclass(frozen=True, slots=True)
class PdfText:
    """Text je Seite; eine Seite ohne Textebene ist leer."""

    seiten: tuple[str, ...] = field(repr=False)

    @property
    def ohne_text(self) -> tuple[int, ...]:
        """Nummern der Seiten ohne Text, ab 1."""
        return tuple(n for n, text in enumerate(self.seiten, start=1) if not text.strip())

    @property
    def hat_textebene(self) -> bool:
        return len(self.ohne_text) < len(self.seiten)


def lies_pdftext(daten: bytes, grenzen: Lesegrenzen = GRENZEN) -> PdfText:
    """Text je Seite; wartet, bis der Prozess fertig oder abgebrochen ist.

    Raises:
        PdfNichtLesbarError: wenn eine Grenze erreicht oder das PDF nicht lesbar ist.
    """
    with _PLAETZE:
        ausgabe = _lies_im_prozess(daten, grenzen)
    try:
        antwort: object = json.loads(ausgabe)
    except ValueError:
        raise PdfNichtLesbarError(Lesefehler.UNLESBAR) from None
    felder = cast("dict[str, Any]", antwort) if isinstance(antwort, dict) else {}
    if felder.get("fehler") in set(Lesefehler):
        raise PdfNichtLesbarError(Lesefehler(felder["fehler"]))
    seiten = felder.get("seiten")
    if not isinstance(seiten, list) or not seiten:
        raise PdfNichtLesbarError(Lesefehler.UNLESBAR)
    texte = cast("list[object]", seiten)
    if len(texte) > grenzen.seiten or not all(isinstance(t, str) for t in texte):
        raise PdfNichtLesbarError(Lesefehler.UNLESBAR)
    return PdfText(tuple(_ohne_steuerzeichen(str(t)) for t in texte))


def _ohne_steuerzeichen(text: str) -> str:
    """Zeilenumbrüche bleiben; andere Steuerzeichen und halbe Ersatzpaare werden Leerzeichen."""
    return "".join(
        z if z == "\n" or (z.isprintable() and not "\ud800" <= z <= "\udfff") else " " for z in text
    )


def _lies_im_prozess(daten: bytes, grenzen: Lesegrenzen) -> bytes:
    try:
        return lies_im_prozess(
            _SKRIPT,
            daten,
            argumente=(grenzen.speicher, grenzen.sekunden, grenzen.seiten, grenzen.zeichen),
            sekunden=grenzen.sekunden,
            # JSON schreibt ein Zeichen mit höchstens zwölf Byte.
            ausgabe_hoechstens=grenzen.zeichen * 12 + grenzen.seiten * 8 + 100,
        )
    except LeseprozessError as fehler:
        raise PdfNichtLesbarError(_ABBRUCH[fehler.abbruch]) from None
