# SPDX-License-Identifier: AGPL-3.0-or-later
"""Buchungen des Moduls Konten (Fachkonzept Kap. 4.2, 4.3; E-68, E-77, E-78).

Das Bankkonto steht immer mit dem Betrag des Umsatzes in der Buchung: ein Eingang im Soll, ein
Ausgang im Haben. Buchungstexte bleiben leer, weil Gegenüber und Verwendungszweck nur
verschlüsselt gespeichert werden (Kap. 11.1). Alle Funktionen schreiben ohne Commit.
"""

import uuid
from datetime import date
from decimal import Decimal
from enum import StrEnum
from typing import Final

from sqlalchemy.orm import Session

from app.kern.ledger import (
    EXTERNE_MITTEL,
    Buchungsentwurf,
    Kontoart,
    PostingEingabe,
    externe_mittel,
    haushaltskonto,
    lege_konto_an,
)
from app.module.konten.db import Bankkonto, Kontotyp

ART_EROEFFNUNG: Final = "konten.eroeffnung"
ART_EINNAHME: Final = "konten.einnahme"
ART_AUSGABE: Final = "konten.ausgabe"
ART_UMBUCHUNG: Final = "konten.umbuchung"
ART_VERKNUEPFT: Final = "konten.verknuepft"
ART_UMTAUSCH: Final = "konten.umtausch"
ART_UMSCHICHTUNG: Final = "konten.umschichtung"

# Konten je Haushalt und Währung (Kap. 4.2, E-77): Rolle, Kontoart, Bezeichnung.
EROEFFNUNG: Final[tuple[str, Kontoart, str]] = (
    "konten.eroeffnung",
    "eigenkapital",
    "Eröffnung Konten",
)
EINNAHMEN: Final[tuple[str, Kontoart, str]] = ("konten.einnahmen", "ertrag", "Einnahmen")
AUSGABEN: Final[tuple[str, Kontoart, str]] = ("konten.ausgaben", "aufwand", "Ausgaben")
UMBUCHUNGEN: Final[tuple[str, Kontoart, str]] = ("konten.umbuchung", "aktiv", "Umbuchungen")
UMTAUSCH: Final[tuple[str, Kontoart, str]] = ("konten.umtausch", "aktiv", "Umtausch")
UMSCHICHTUNGEN: Final[tuple[str, Kontoart, str]] = (
    "konten.umschichtung",
    "eigenkapital",
    "Umschichtungen",
)


def lege_ledgerkonto_an(
    session: Session, haushalt_id: uuid.UUID, art: Kontotyp, waehrung: str
) -> uuid.UUID:
    """Konto im Buchungskern für ein neues Bankkonto. Seine Bezeichnung nennt nicht den Namen,
    den die Person vergibt; der steht nur verschlüsselt am Bankkonto."""
    karte = art is Kontotyp.KREDITKARTE
    return lege_konto_an(
        session,
        haushalt_id=haushalt_id,
        kontoart="passiv" if karte else "aktiv",
        rolle="konten.kreditkarte" if karte else "konten.bankkonto",
        bezeichnung="Kreditkarte" if karte else "Bankkonto",
        waehrung=waehrung,
    ).id


class Weise(StrEnum):
    """Wogegen ein Umsatz gebucht wird (Kap. 4.3)."""

    HAUSHALT = "haushalt"
    UMBUCHUNG = "umbuchung"
    UMTAUSCH = "umtausch"
    UMSCHICHTUNG = "umschichtung"
    VERKNUEPFT = "verknuepft"


_ZIEL: Final = {
    Weise.UMBUCHUNG: (ART_UMBUCHUNG, UMBUCHUNGEN),
    Weise.UMTAUSCH: (ART_UMTAUSCH, UMTAUSCH),
    Weise.UMSCHICHTUNG: (ART_UMSCHICHTUNG, UMSCHICHTUNGEN),
}


class Entwerfer:
    """Entwirft Buchungen für Umsätze. Jedes Gegenkonto schlägt er nur einmal nach, damit viele
    Umsätze auf einmal schnell gehen."""

    def __init__(self, session: Session) -> None:
        self._session = session
        self._konten: dict[tuple[uuid.UUID, str, str], uuid.UUID] = {}

    def _gegen(self, konto: Bankkonto, angaben: tuple[str, Kontoart, str] | None) -> uuid.UUID:
        """In der Währung des Bankkontos (E-77); ohne ``angaben`` „Externe Mittel“."""
        rolle = EXTERNE_MITTEL if angaben is None else angaben[0]
        schluessel = (konto.haushalt_id, rolle, konto.waehrung)
        if schluessel not in self._konten:
            if angaben is None:
                gegen = externe_mittel(self._session, konto.haushalt_id, konto.waehrung)
            else:
                gegen = haushaltskonto(
                    self._session,
                    haushalt_id=konto.haushalt_id,
                    rolle=rolle,
                    kontoart=angaben[1],
                    bezeichnung=angaben[2],
                    waehrung=konto.waehrung,
                )
            self._konten[schluessel] = gegen.id
        return self._konten[schluessel]

    def entwirf(
        self,
        konto: Bankkonto,
        weise: Weise,
        tag: date,
        betrag: Decimal,
        gebuehr: Decimal | None = None,
    ) -> Buchungsentwurf:
        """Bankkonto mit ``betrag`` gegen das Konto der Weise; Wertstellung ist ``tag``.

        Haushalt: Einnahme oder Ausgabe nach der Richtung. Umbuchung: „Umbuchungen“ gleicht sich
        mit der anderen Seite aus. Verknüpft: Auch die Buchung des anderen Moduls geht gegen
        „Externe Mittel“, und beide gleichen sich dort aus, in fremder Währung nicht (Kap. 5.9,
        Nummer 16). Umtausch: eine Seite in der Währung ihres Kontos; ``gebuehr`` ist im Abgang
        enthalten und geht auf „Ausgaben“ (Kap. 5.9, Nummern 11 und 12).
        """
        if weise is Weise.VERKNUEPFT:
            art, gegen = ART_VERKNUEPFT, self._gegen(konto, None)
        elif weise is Weise.HAUSHALT:
            art = ART_EINNAHME if betrag > 0 else ART_AUSGABE
            gegen = self._gegen(konto, EINNAHMEN if betrag > 0 else AUSGABEN)
        else:
            art, angaben = _ZIEL[weise]
            gegen = self._gegen(konto, angaben)
        postings = [
            PostingEingabe(konto.konto_id, betrag),
            PostingEingabe(gegen, -betrag - (gebuehr or Decimal(0))),
        ]
        if gebuehr:
            postings.append(PostingEingabe(self._gegen(konto, AUSGABEN), gebuehr))
        return Buchungsentwurf(art, tag, postings)

    def entwirf_anfang(self, konto: Bankkonto, tag: date, betrag: Decimal) -> Buchungsentwurf:
        gegen = self._gegen(konto, EROEFFNUNG)
        return Buchungsentwurf(
            ART_EROEFFNUNG,
            tag,
            [PostingEingabe(konto.konto_id, betrag), PostingEingabe(gegen, -betrag)],
        )
