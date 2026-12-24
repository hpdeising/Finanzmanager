# SPDX-License-Identifier: AGPL-3.0-or-later
"""Was von einem Dokument an das Modell geht (Fachkonzept 11.1, E-67).

Hat ein PDF eine Textebene, liest sie der eigene Rechner aus, und nur der Text geht hinaus. Ein
Scan oder Foto geht als Datei, wenn der Anbieter das annimmt. Taugt die Textebene nichts, etwa bei
einem Scan mit einem Stempel als einzigem Text, kann die Person stattdessen die ganze Datei
freigeben. Der Name der Datei geht nie mit.
"""

import json
from dataclasses import dataclass, field
from typing import Final, Literal, cast

from app.kern.dokumente import MEDIENTYP, Dateiart, Dokument
from app.kern.dokumente.pdftext import lies_pdftext
from app.kern.mcp.ausfuehrung import KENNZEICHNUNG
from app.kern.sprachmodell import (
    PDF_ANBIETER,
    Anbieter,
    AnbieterError,
    Anlage,
    Fehlerart,
    PersonText,
)
from app.kern.sprachmodell.gespraech import Medientyp

Weise = Literal["text", "pdf", "bild"]

BEILAGE: Final = "Das Schreiben liegt dieser Nachricht als Datei bei."


@dataclass(frozen=True, slots=True)
class Eingang:
    """Ein Dokument, bereit zum Senden. ``texte`` ist je Seite, nur bei einer Textebene."""

    weise: Weise
    seiten: int
    ohne_text: tuple[int, ...]
    """Seiten eines PDF mit Textebene, die selbst keinen Text haben; sie gehen nicht mit."""
    texte: tuple[str, ...] = field(repr=False)
    datei: bytes = field(repr=False)
    medientyp: Medientyp = "application/pdf"

    @property
    def zeichen(self) -> int:
        """Umfang des Textes, der hinausgeht."""
        return sum(len(text.strip()) for text in self.texte)

    def beitrag(self) -> PersonText:
        """Nachricht an das Modell, gekennzeichnet als nicht vertrauenswürdig (S4)."""
        if self.weise != "text":
            daten = {"kennzeichnung": KENNZEICHNUNG, "hinweis": BEILAGE}
            return PersonText(
                json.dumps(daten, ensure_ascii=False), Anlage(self.medientyp, self.datei)
            )
        seiten = [
            {"seite": nummer, "text": text}
            for nummer, text in enumerate(self.texte, start=1)
            if text.strip()
        ]
        return PersonText(
            json.dumps({"kennzeichnung": KENNZEICHNUNG, "seiten": seiten}, ensure_ascii=False)
        )


def bereite_vor(dokument: Dokument, daten: bytes, *, ganze_datei: bool = False) -> Eingang:
    """Dokument auf dem eigenen Rechner lesen; ohne Verbindung nach außen.

    ``ganze_datei`` sendet ein PDF auch dann als Datei, wenn es eine Textebene hat. Belege lassen
    sich dann nicht prüfen: Wer so wählt, traut dem Text nicht.

    Raises:
        PdfNichtLesbarError: wenn sich ein PDF nicht lesen lässt.
    """
    art = Dateiart(dokument.art)
    medientyp = cast("Medientyp", MEDIENTYP[art])
    if art is not Dateiart.PDF:
        return Eingang("bild", 1, (), (), daten, medientyp)
    text = lies_pdftext(daten)
    if text.hat_textebene and not ganze_datei:
        return Eingang("text", len(text.seiten), text.ohne_text, text.seiten, b"")
    return Eingang("pdf", len(text.seiten), (), (), daten, medientyp)


def pruefe_anbieter(eingang: Eingang, anbieter: Anbieter) -> None:
    """Ob der Anbieter diese Art annimmt. Ob das Modell Bilder liest, zeigt erst der Aufruf.

    Raises:
        AnbieterError: bei einem PDF ohne Textebene an einen Anbieter, der PDFs nicht annimmt.
    """
    if eingang.weise == "pdf" and anbieter not in PDF_ANBIETER:
        raise AnbieterError(Fehlerart.PDF)
