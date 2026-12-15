# SPDX-License-Identifier: AGPL-3.0-or-later
"""Texte mit dem DEK ver- und entschlüsseln (Fachkonzept 11.1, E-62).

AES-256-GCM über ``app.kern.sicherheit.daten``, keine eigene Kryptografie (CLAUDE.md). In der
Datenbank stehen Nonce, Geheimtext und Tag hintereinander, daneben in der Zeile die
Schlüsselversion. Die Zusatzdaten nennen Tabelle, Spalte, Zeile und Schlüsselversion: Ein Text,
der in eine andere Zeile oder Spalte kopiert wird, öffnet sich dort nicht.

Lässt sich ein Text nicht öffnen, liefert ``lies_text`` ``NICHT_LESBAR``; die Oberfläche zeigt
dann „nicht lesbar“, statt die Seite abzubrechen. Texte stehen nie in Protokollen oder
Fehlermeldungen; Meldungen nennen nur Tabelle, Spalte und Zeile.
"""

import enum
from typing import Final, Literal

from app.kern.sicherheit.daten import entschluessele_daten, verschluessele_daten
from app.kern.sicherheit.schluesselbund import Schluesselbund
from app.kern.texte.register import Texttabelle


class _NichtLesbar(enum.Enum):
    NICHT_LESBAR = "nicht lesbar"


NICHT_LESBAR: Final = _NichtLesbar.NICHT_LESBAR
"""Der Text ist da, öffnet sich aber nicht (falscher Schlüssel, fremde Zeile, beschädigt)."""

Gelesen = str | Literal[_NichtLesbar.NICHT_LESBAR] | None
"""Ein gelesener Text; ``None`` heißt: kein Text gespeichert."""


def zweck(tabelle: str, spalte: str, zeile: str, version: int) -> str:
    """Zweck in den Zusatzdaten: Tabelle, Spalte, Zeile und Schlüsselversion."""
    return f"text/{tabelle}/{spalte}/{zeile}/{version}"


def verschluessele_text(
    dek: bytes, eintrag: Texttabelle, spalte: str, zeile: object, version: int, text: str
) -> bytes:
    """Text der Spalte ``spalte`` in Zeile ``zeile`` mit dem DEK der Version ``version``."""
    _pruefe_spalte(eintrag, spalte)
    zusatz = zweck(eintrag.name, spalte, str(zeile), version)
    return verschluessele_daten(dek, zusatz, text.encode())


def oeffne_text(
    dek: bytes, eintrag: Texttabelle, spalte: str, zeile: object, version: int, inhalt: bytes
) -> str | None:
    """Klartext; ``None``, wenn Schlüssel, Zeile, Spalte, Version oder Inhalt nicht passen.

    Für Bestand aus der Zeit vor E-62 gilt auch das alte Format der Tabelle.
    """
    _pruefe_spalte(eintrag, spalte)
    zeichen = str(zeile)
    klartext = entschluessele_daten(dek, zweck(eintrag.name, spalte, zeichen, version), inhalt)
    if klartext is None and eintrag.altes_format is not None:
        klartext = entschluessele_daten(dek, eintrag.altes_format(zeichen, version), inhalt)
    if klartext is None:
        return None
    try:
        return klartext.decode()
    except UnicodeDecodeError:
        return None


def lies_text(
    bund: Schluesselbund,
    eintrag: Texttabelle,
    spalte: str,
    zeile: object,
    version: int,
    inhalt: bytes | None,
) -> Gelesen:
    """Text einer Zeile mit dem Schlüsselbund der Sitzung, auch während eines Wechsels."""
    if inhalt is None:
        return None
    dek = bund.dek_fuer(version)
    text = None if dek is None else oeffne_text(dek, eintrag, spalte, zeile, version, inhalt)
    return NICHT_LESBAR if text is None else text


def _pruefe_spalte(eintrag: Texttabelle, spalte: str) -> None:
    if spalte not in eintrag.spalten:
        msg = f"{eintrag.name}.{spalte} ist nicht als verschlüsselter Text angemeldet."
        raise ValueError(msg)
