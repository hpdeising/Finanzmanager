# SPDX-License-Identifier: AGPL-3.0-or-later
"""Buchungen des Moduls Depot (Fachkonzept Kap. 4.2, 4.3; E-71).

„Wertpapiere“ führt gezahlte und erlöste Beträge, nicht den Einstand; Bestand, Einstand, Gewinn
und Kurswert werden berechnet (Kap. 5.7). Buchungstexte bleiben leer, weil Namen nur
verschlüsselt gespeichert werden. Alle Funktionen schreiben ohne Commit.
"""

import uuid
from decimal import Decimal
from typing import Final

from sqlalchemy.orm import Session

from app.kern.ledger import (
    Kontoart,
    PostingEingabe,
    buche,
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


def buche_vorgang(session: Session, depot: DepotZeile, vorgang: DepotVorgang) -> uuid.UUID | None:
    """Buchung eines neuen Vorgangs nach Kap. 4.3; ``None``, wenn er kein Geld bewegt.

    Eine Teilung, eine Ausbuchung und eine Einbuchung ohne Einstand haben keine Buchung.
    """
    art = Vorgangsart(vorgang.art)
    buchungsart = BUCHUNGSART.get(art)
    if buchungsart is None:
        return None
    haushalt_id = depot.haushalt_id

    def konto(angaben: tuple[str, Kontoart, str]) -> uuid.UUID:
        rolle, kontoart, bezeichnung = angaben
        return haushaltskonto(
            session,
            haushalt_id=haushalt_id,
            rolle=rolle,
            kontoart=kontoart,
            bezeichnung=bezeichnung,
        ).id

    postings: list[tuple[uuid.UUID, Decimal]] = []
    if art is Vorgangsart.EINBUCHUNG:
        if not vorgang.einstand:
            return None
        postings = [
            (depot.konto_id, vorgang.einstand),
            (konto(EROEFFNUNG), -vorgang.einstand),
        ]
    else:
        betrag = vorgang.betrag or NULL
        fluss = geldfluss(art, betrag, vorgang.gebuehr, vorgang.steuer)
        if fluss:
            postings.append((externe_mittel(session, haushalt_id).id, fluss))
        if vorgang.gebuehr:
            postings.append((konto(GEBUEHREN), vorgang.gebuehr))
        if vorgang.steuer:
            postings.append((konto(STEUERN), vorgang.steuer))
        if art is Vorgangsart.KAUF:
            postings.append((depot.konto_id, betrag))
        elif art is Vorgangsart.VERKAUF:
            postings.append((depot.konto_id, -betrag))
        elif art is Vorgangsart.AUSSCHUETTUNG:
            postings.append((konto(AUSSCHUETTUNGEN), -betrag))
    return buche(
        session,
        haushalt_id=haushalt_id,
        art=buchungsart,
        wertstellung=vorgang.tag,
        postings=[PostingEingabe(k, b) for k, b in postings],
    ).id
