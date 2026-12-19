# SPDX-License-Identifier: AGPL-3.0-or-later
"""Was einer mit Stand übernommenen Akte noch fehlt (Fachkonzept Kap. 6, 8; E-65).

Eine Akte mit Stand wird 1:1 übernommen; fehlende Angaben sind keine Bedingung der Übernahme,
sie werden danach Akte für Akte ergänzt. Das Programm berechnet die Liste aus den Eingaben der
Akte, gespeichert wird sie nie. Erfunden wird nichts: Fehlt ein Datum, bleibt das Feld leer, und
was davon abhängt, wird nicht berechnet.
"""

import uuid
from dataclasses import dataclass
from enum import StrEnum

from app.module.verbindlichkeiten.akten.laden import Akteninhalt
from app.module.verbindlichkeiten.domain import Bestandteilart, Ereignistyp


class Fehlangabe(StrEnum):
    """Eine Angabe, die einer übernommenen Akte fehlt (E-65)."""

    AUFTEILUNG = "aufteilung"
    """Eine Nebenforderung liegt nur als Summe vor."""
    ZINSREGEL = "zinsregel"
    """Die Hauptforderung hat keine Zinsregel."""
    ENTSTEHUNG = "entstehung"
    """Ein Bestandteil hat keinen Tag der Entstehung."""
    FAELLIGKEIT = "faelligkeit"
    """Ein Bestandteil hat keinen Tag der Fälligkeit."""
    TITEL_STELLE = "titel_stelle"
    """Ein Titel nennt keine Stelle."""
    TITEL_AKTENZEICHEN = "titel_aktenzeichen"
    """Ein Titel nennt kein Aktenzeichen."""
    ZUSTELLUNG = "zustellung"
    """Eine Zustellung hat kein Datum."""


@dataclass(frozen=True, slots=True)
class FehlendeAngabe:
    """Was fehlt, mit dem Bestandteil (Kennung), Titel oder Ereignis, dem es fehlt."""

    angabe: Fehlangabe
    bestandteil: str | None = None
    titel_id: uuid.UUID | None = None
    ereignis_id: uuid.UUID | None = None


_ZUSTELLUNGEN = frozenset(
    {
        Ereignistyp.ZUSTELLUNG_MAHNBESCHEID,
        Ereignistyp.ZUSTELLUNG_VOLLSTRECKUNGSBESCHEID,
        Ereignistyp.ZUSTELLUNG_URTEIL,
        Ereignistyp.ZUSTELLUNG_KOSTENFESTSETZUNGSBESCHLUSS,
    }
)


def fehlende_angaben(inhalt: Akteninhalt) -> tuple[FehlendeAngabe, ...]:
    """Die Liste, was der Akte fehlt: Aufteilung der Nebenforderung, Zinsregel, Daten und
    Titelangaben (E-65); in der Reihenfolge Bestandteile, Titel, Ereignisse."""
    liste: list[FehlendeAngabe] = []
    for b in inhalt.bestandteile:
        if b.art is Bestandteilart.NEBENFORDERUNG_UNAUFGETEILT:
            # Daten der Teile kommen mit der Aufteilung; vorher fehlt nur sie.
            liste.append(FehlendeAngabe(Fehlangabe.AUFTEILUNG, bestandteil=b.kennung))
            continue
        if b.art is Bestandteilart.HAUPTFORDERUNG and not b.zinsregeln:
            liste.append(FehlendeAngabe(Fehlangabe.ZINSREGEL, bestandteil=b.kennung))
        if b.entstanden_am is None:
            liste.append(FehlendeAngabe(Fehlangabe.ENTSTEHUNG, bestandteil=b.kennung))
        if b.faellig_am is None:
            liste.append(FehlendeAngabe(Fehlangabe.FAELLIGKEIT, bestandteil=b.kennung))
    for t in inhalt.titel:
        if t.stelle is None:
            liste.append(FehlendeAngabe(Fehlangabe.TITEL_STELLE, titel_id=t.id))
        if t.aktenzeichen is None:
            liste.append(FehlendeAngabe(Fehlangabe.TITEL_AKTENZEICHEN, titel_id=t.id))
    liste.extend(
        FehlendeAngabe(Fehlangabe.ZUSTELLUNG, ereignis_id=e.id)
        for e in inhalt.erfasst
        if e.ereignis.typ in _ZUSTELLUNGEN and e.ereignis.datum is None and not e.storniert
    )
    return tuple(liste)
