# SPDX-License-Identifier: AGPL-3.0-or-later
"""Zuordnungsvorschlag für eine importierte Zahlung (Fachkonzept Kap. 8, Schritt 4; Kap. 5.3).

Zuordnungsregeln nach Kap. 8: Gegen-IBAN des Gläubigers und Aktenzeichen im
Verwendungszweck. Die dritte Regel, der Betrag der vereinbarten Rate, fehlt, solange das
Datenmodell keine vereinbarte Rate kennt.

Ein Vorschlag bucht nichts; erst die Bestätigung des Nutzers (Schritt 5) führt zur Buchung.
"""

import uuid
from collections.abc import Sequence
from dataclasses import dataclass
from enum import StrEnum

from app.kern.import_ import iban_normiert


class Grund(StrEnum):
    """Warum eine Akte zur Zeile passt (Kap. 8, Zuordnungsregeln)."""

    GEGEN_IBAN = "gegen_iban"
    AKTENZEICHEN = "aktenzeichen"


@dataclass(frozen=True, slots=True)
class AktenMerkmal:
    """Was von einer Akte für die Zuordnung zählt."""

    akte_id: uuid.UUID
    glaeubiger_iban: str | None
    aktenzeichen: str | None


@dataclass(frozen=True, slots=True)
class Treffer:
    akte_id: uuid.UUID
    gruende: tuple[Grund, ...]


@dataclass(frozen=True, slots=True)
class Vorschlag:
    """Vorgeschlagene Akte oder ``None`` (manuelle Zuordnung) und alle passenden Akten."""

    akte_id: uuid.UUID | None
    treffer: tuple[Treffer, ...]


def kompakt(text: str) -> str:
    """Text ohne Leerraum und ohne Unterschied von Groß- und Kleinschreibung.

    Banken teilen den Verwendungszweck auf mehrere Felder auf; beim Zusammensetzen entstehen
    Leerzeichen mitten im Aktenzeichen (Hinweis vom 26.11.2026).
    """
    return "".join(text.split()).casefold()


def schlage_vor(
    gegen_iban: str | None, verwendungszweck: str, akten: Sequence[AktenMerkmal]
) -> Vorschlag:
    """Akte für eine Zahlung vorschlagen (Kap. 8, Schritt 4).

    § 366 Abs. 1 BGB (Kap. 5.3): Bestimmt der Schuldner die Akte, etwa mit dem Aktenzeichen
    im Verwendungszweck, gilt sie, auch wenn die Gegen-IBAN zu einer anderen Akte passt.
    Enthält ein gefundenes Aktenzeichen ein anderes gefundenes („AZ-12“ enthält „AZ-1“),
    zählt nur das längere. Ohne Bestimmung wird die Akte vorgeschlagen, deren Gläubiger als
    einziger die Gegen-IBAN hat. Bleiben mehrere Akten, legt Release 1 die Zahlung zur
    manuellen Zuordnung vor (Kap. 5.3); dann ist ``akte_id`` ``None``.
    """
    zweck = kompakt(verwendungszweck)
    iban = iban_normiert(gegen_iban)
    zeichen = {
        a.akte_id: kompakt(a.aktenzeichen)
        for a in akten
        if a.aktenzeichen and kompakt(a.aktenzeichen) and kompakt(a.aktenzeichen) in zweck
    }
    bestimmt = {
        akte_id
        for akte_id, z in zeichen.items()
        if not any(z != anderes and z in anderes for anderes in zeichen.values())
    }
    treffer: list[Treffer] = []
    per_iban: list[uuid.UUID] = []
    for akte in akten:
        gruende: list[Grund] = []
        if iban is not None and iban_normiert(akte.glaeubiger_iban) == iban:
            gruende.append(Grund.GEGEN_IBAN)
            per_iban.append(akte.akte_id)
        if akte.akte_id in bestimmt:
            gruende.append(Grund.AKTENZEICHEN)
        if gruende:
            treffer.append(Treffer(akte.akte_id, tuple(gruende)))
    if len(bestimmt) == 1:
        vorgeschlagen = next(iter(bestimmt))
    elif not bestimmt and len(per_iban) == 1:
        vorgeschlagen = per_iban[0]
    else:
        vorgeschlagen = None
    return Vorschlag(vorgeschlagen, tuple(treffer))
