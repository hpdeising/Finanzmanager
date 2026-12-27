# SPDX-License-Identifier: AGPL-3.0-or-later
"""Buchungen des Moduls Konten (Fachkonzept Kap. 4.2, 4.3; E-68).

Das Bankkonto steht immer mit dem Betrag des Umsatzes in der Buchung: ein Eingang im Soll, ein
Ausgang im Haben. Buchungstexte bleiben leer, weil Gegenüber und Verwendungszweck nur
verschlüsselt gespeichert werden (Kap. 11.1). Alle Funktionen schreiben ohne Commit.
"""

import uuid
from datetime import date
from decimal import Decimal
from typing import Final

from sqlalchemy.orm import Session

from app.kern.ledger import (
    Buchung,
    Kontoart,
    PostingEingabe,
    buche,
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


def _gegenkonto(
    session: Session, konto: Bankkonto, angaben: tuple[str, Kontoart, str]
) -> uuid.UUID:
    """In der Währung des Bankkontos (E-77)."""
    rolle, kontoart, bezeichnung = angaben
    return haushaltskonto(
        session,
        haushalt_id=konto.haushalt_id,
        rolle=rolle,
        kontoart=kontoart,
        bezeichnung=bezeichnung,
        waehrung=konto.waehrung,
    ).id


def buche_gegen(
    session: Session,
    konto: Bankkonto,
    *,
    art: str,
    gegenkonto_id: uuid.UUID,
    tag: date,
    betrag: Decimal,
) -> Buchung:
    """Bankkonto mit ``betrag`` gegen ``gegenkonto_id``; Wertstellung ist ``tag``."""
    return buche(
        session,
        haushalt_id=konto.haushalt_id,
        art=art,
        wertstellung=tag,
        postings=[PostingEingabe(konto.konto_id, betrag), PostingEingabe(gegenkonto_id, -betrag)],
    )


def buche_anfang(session: Session, konto: Bankkonto, tag: date, betrag: Decimal) -> Buchung:
    gegen = _gegenkonto(session, konto, EROEFFNUNG)
    return buche_gegen(
        session, konto, art=ART_EROEFFNUNG, gegenkonto_id=gegen, tag=tag, betrag=betrag
    )


def buche_haushalt(session: Session, konto: Bankkonto, tag: date, betrag: Decimal) -> Buchung:
    """Umsatz als Einnahme oder Ausgabe, nach seiner Richtung (Kap. 4.3)."""
    eingang = betrag > 0
    return buche_gegen(
        session,
        konto,
        art=ART_EINNAHME if eingang else ART_AUSGABE,
        gegenkonto_id=_gegenkonto(session, konto, EINNAHMEN if eingang else AUSGABEN),
        tag=tag,
        betrag=betrag,
    )


def buche_umbuchung(session: Session, konto: Bankkonto, tag: date, betrag: Decimal) -> Buchung:
    """Eine Seite einer Umbuchung; „Umbuchungen“ gleicht sich mit der anderen aus (Kap. 4.2)."""
    gegen = _gegenkonto(session, konto, UMBUCHUNGEN)
    return buche_gegen(
        session, konto, art=ART_UMBUCHUNG, gegenkonto_id=gegen, tag=tag, betrag=betrag
    )


def buche_verknuepft(session: Session, konto: Bankkonto, tag: date, betrag: Decimal) -> Buchung:
    """Umsatz, der zu einer Buchung eines anderen Moduls gehört. Auch die geht gegen „Externe
    Mittel“, und beide gleichen sich dort aus (Kap. 4.2), in fremder Währung nicht (Kap. 5.9,
    Nummer 16)."""
    gegen = externe_mittel(session, konto.haushalt_id, konto.waehrung)
    return buche_gegen(
        session, konto, art=ART_VERKNUEPFT, gegenkonto_id=gegen.id, tag=tag, betrag=betrag
    )


def buche_umtausch(
    session: Session, konto: Bankkonto, tag: date, betrag: Decimal, gebuehr: Decimal
) -> Buchung:
    """Eine Seite eines Umtauschs in der Währung ihres Kontos (Kap. 5.9, Nummern 11 und 12).

    ``gebuehr`` ist null oder im Abgang enthalten; sie geht auf „Ausgaben“, der Rest auf
    „Umtausch“.
    """
    umtausch = _gegenkonto(session, konto, UMTAUSCH)
    postings = [
        PostingEingabe(konto.konto_id, betrag),
        PostingEingabe(umtausch, -betrag - gebuehr),
    ]
    if gebuehr:
        postings.append(PostingEingabe(_gegenkonto(session, konto, AUSGABEN), gebuehr))
    return buche(
        session,
        haushalt_id=konto.haushalt_id,
        art=ART_UMTAUSCH,
        wertstellung=tag,
        postings=postings,
    )
