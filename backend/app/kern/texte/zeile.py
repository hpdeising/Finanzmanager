# SPDX-License-Identifier: AGPL-3.0-or-later
"""Alle verschlüsselten Texte einer Zeile lesen und schreiben (Fachkonzept 11.1, E-62).

Eine Zeile hat eine Schlüsselversion für alle ihre Texte. Trägt sie noch eine ältere, werden
beim Schreiben alle Texte neu verschlüsselt. Ein unveränderter Text der aktuellen Version behält
sein Chiffrat, damit das Audit-Log nur nennt, was sich geändert hat (E-55).
"""

from collections.abc import Mapping
from typing import Any

from app.kern.sicherheit.schluesselbund import Schluesselbund
from app.kern.texte.register import Texttabelle
from app.kern.texte.verschluesselung import (
    NICHT_LESBAR,
    Gelesen,
    lies_text,
    verschluessele_text,
)


class TextNichtLesbarError(ValueError):
    """Ein vorhandener Text lässt sich nicht öffnen und ginge beim Schreiben verloren."""


def lies_texte(bund: Schluesselbund, eintrag: Texttabelle, zeile: Any) -> dict[str, Gelesen]:
    """Alle Texte der Zeile, je Spalte."""
    version: int | None = getattr(zeile, eintrag.schluesselversion)
    if version is None:
        return dict.fromkeys(eintrag.spalten)
    return {
        spalte: lies_text(bund, eintrag, spalte, zeile.id, version, getattr(zeile, spalte))
        for spalte in eintrag.spalten
    }


def setze_texte(
    bund: Schluesselbund, eintrag: Texttabelle, zeile: Any, texte: Mapping[str, str | None]
) -> None:
    """Die genannten Texte setzen; ``None`` oder nur Leerraum leert, die übrigen bleiben.

    Die ID der Zeile muss schon feststehen, sie steht in den Zusatzdaten.

    Raises:
        TextNichtLesbarError: wenn ein übriger Text neu zu verschlüsseln wäre, sich aber nicht
            öffnen lässt.
    """
    version: int | None = getattr(zeile, eintrag.schluesselversion)
    alt = lies_texte(bund, eintrag, zeile)
    neu: dict[str, Gelesen] = dict(alt)
    neu |= {spalte: text if text and text.strip() else None for spalte, text in texte.items()}
    aktuell = version == bund.version
    for spalte, text in neu.items():
        if aktuell and text == alt[spalte]:
            continue
        if text is NICHT_LESBAR:
            msg = "Ein Text der Zeile lässt sich nicht öffnen."
            raise TextNichtLesbarError(msg)
        inhalt = (
            None
            if text is None
            else verschluessele_text(bund.dek, eintrag, spalte, zeile.id, bund.version, text)
        )
        setattr(zeile, spalte, inhalt)
    leer = all(text is None for text in neu.values())
    setattr(zeile, eintrag.schluesselversion, None if leer else bund.version)
