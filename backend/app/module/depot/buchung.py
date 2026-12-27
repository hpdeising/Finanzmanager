# SPDX-License-Identifier: AGPL-3.0-or-later
"""Buchungen des Moduls Depot (Fachkonzept Kap. 4.2, 4.3; E-71).

„Wertpapiere“ führt gezahlte und erlöste Beträge, nicht den Einstand; Bestand, Einstand, Gewinn
und Kurswert werden berechnet (Kap. 5.7). Buchungstexte bleiben leer, weil Namen nur
verschlüsselt gespeichert werden. Alle Funktionen schreiben ohne Commit.
"""

import uuid
from collections.abc import Iterable
from decimal import Decimal
from typing import Final

from sqlalchemy.orm import Session

from app.kern.ledger import (
    EXTERNE_MITTEL,
    Buchungsentwurf,
    Kontoart,
    PostingEingabe,
    buche_alle,
    externe_mittel,
    haushaltskonto,
    lege_konto_an,
)
from app.module.depot.bestand import NULL, Vorgangsart
from app.module.depot.db import DepotVorgang, DepotZeile

ROLLE_WERTPAPIERE: Final = "depot.wertpapiere"
# Konten je Haushalt (Kap. 4.2): Rolle, Kontoart, Bezeichnung.
EROEFFNUNG: Final[tuple[str, Kontoart, str]] = (
    "depot.eroeffnung",
    "eigenkapital",
    "Eröffnung Depot",
)
AUSSCHUETTUNGEN: Final[tuple[str, Kontoart, str]] = (
    "depot.ausschuettungen",
    "ertrag",
    "Ausschüttungen",
)
GEBUEHREN: Final[tuple[str, Kontoart, str]] = ("depot.gebuehren", "aufwand", "Gebühren Depot")
STEUERN: Final[tuple[str, Kontoart, str]] = (
    "depot.steuern",
    "aufwand",
    "Steuern laut Abrechnung",
)

BUCHUNGSART: Final = {
    Vorgangsart.KAUF: "depot.kauf",
    Vorgangsart.VERKAUF: "depot.verkauf",
    Vorgangsart.AUSSCHUETTUNG: "depot.ausschuettung",
    Vorgangsart.GEBUEHR: "depot.kosten",
    Vorgangsart.STEUER: "depot.kosten",
    Vorgangsart.EINBUCHUNG: "depot.einbuchung",
}


def lege_wertpapierkonto_an(session: Session, haushalt_id: uuid.UUID) -> uuid.UUID:
    """Konto „Wertpapiere“ für ein neues Depot; seine Bezeichnung nennt nicht dessen Namen."""
    return lege_konto_an(
        session,
        haushalt_id=haushalt_id,
        kontoart="aktiv",
        rolle=ROLLE_WERTPAPIERE,
        bezeichnung="Wertpapiere",
    ).id


def geldfluss(art: Vorgangsart, betrag: Decimal, gebuehr: Decimal, steuer: Decimal) -> Decimal:
    """Was der Vorgang auf dem Bankkonto bewegt: positiv ein Eingang, negativ ein Ausgang."""
    if art is Vorgangsart.KAUF:
        return -(betrag + gebuehr + steuer)
    return betrag - gebuehr - steuer


def buche_vorgaenge(
    session: Session, depot: DepotZeile, vorgaenge: Iterable[DepotVorgang]
) -> list[uuid.UUID | None]:
    """Buchungen neuer Vorgänge nach Kap. 4.3; ``None``, wenn einer kein Geld bewegt.

    Eine Teilung, eine Ausbuchung und eine Einbuchung ohne Einstand haben keine Buchung.
    """
    konten = _Konten(session, depot)
    entwuerfe = [_entwurf(konten, vorgang) for vorgang in vorgaenge]
    buchungen = iter(
        buche_alle(
            session,
            haushalt_id=depot.haushalt_id,
            entwuerfe=[entwurf for entwurf in entwuerfe if entwurf is not None],
        )
    )
    return [None if entwurf is None else next(buchungen).id for entwurf in entwuerfe]


class _Konten:
    """Konten des Haushalts für das Depot; jedes wird höchstens einmal gesucht."""

    def __init__(self, session: Session, depot: DepotZeile) -> None:
        self._session = session
        self._haushalt_id = depot.haushalt_id
        self.wertpapiere = depot.konto_id
        self._gefunden: dict[str, uuid.UUID] = {}

    def konto(self, angaben: tuple[str, Kontoart, str]) -> uuid.UUID:
        rolle, kontoart, bezeichnung = angaben
        if rolle not in self._gefunden:
            self._gefunden[rolle] = haushaltskonto(
                self._session,
                haushalt_id=self._haushalt_id,
                rolle=rolle,
                kontoart=kontoart,
                bezeichnung=bezeichnung,
            ).id
        return self._gefunden[rolle]

    def extern(self) -> uuid.UUID:
        if EXTERNE_MITTEL not in self._gefunden:
            self._gefunden[EXTERNE_MITTEL] = externe_mittel(self._session, self._haushalt_id).id
        return self._gefunden[EXTERNE_MITTEL]


def _entwurf(konten: _Konten, vorgang: DepotVorgang) -> Buchungsentwurf | None:
    art = Vorgangsart(vorgang.art)
    buchungsart = BUCHUNGSART.get(art)
    if buchungsart is None:
        return None
    postings: list[tuple[uuid.UUID, Decimal]] = []
    if art is Vorgangsart.EINBUCHUNG:
        if not vorgang.einstand:
            return None
        postings = [
            (konten.wertpapiere, vorgang.einstand),
            (konten.konto(EROEFFNUNG), -vorgang.einstand),
        ]
    else:
        betrag = vorgang.betrag or NULL
        fluss = geldfluss(art, betrag, vorgang.gebuehr, vorgang.steuer)
        if fluss:
            postings.append((konten.extern(), fluss))
        if vorgang.gebuehr:
            postings.append((konten.konto(GEBUEHREN), vorgang.gebuehr))
        if vorgang.steuer:
            postings.append((konten.konto(STEUERN), vorgang.steuer))
        if art is Vorgangsart.KAUF:
            postings.append((konten.wertpapiere, betrag))
        elif art is Vorgangsart.VERKAUF:
            postings.append((konten.wertpapiere, -betrag))
        elif art is Vorgangsart.AUSSCHUETTUNG:
            postings.append((konten.konto(AUSSCHUETTUNGEN), -betrag))
    return Buchungsentwurf(buchungsart, vorgang.tag, [PostingEingabe(k, b) for k, b in postings])
