# SPDX-License-Identifier: AGPL-3.0-or-later
"""Buchungen des Moduls Forderungen (Fachkonzept Kap. 4.2, 4.3; E-70).

Zinsen, Anrechnung und Verzicht werden berechnet, nicht gebucht. Buchungstexte und
Bezeichnungen der Konten nennen keine Texte des Nutzers. Alle Funktionen schreiben ohne Commit.
"""

import uuid
from datetime import date
from decimal import Decimal
from typing import Final

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.kern.ledger import (
    Buchung,
    Konto,
    PostingEingabe,
    buche,
    externe_mittel,
    haushaltskonto,
    lege_konto_an,
)
from app.module.forderungen.db import ForderungKonto, ForderungZeile

ART_ENTSTEHUNG: Final = "forderungen.entstehung"
ART_ZAHLUNG: Final = "forderungen.zahlung"
ROLLE_BESTANDTEIL: Final = "forderungen.bestandteil"
ROLLE_ZAHLUNGEN: Final = "forderungen.zahlungen"
ROLLE_EROEFFNUNG: Final = "forderungen.eroeffnung"


def _lege_forderungskonto_an(
    session: Session, forderung: ForderungZeile, rolle: str, bezeichnung: str
) -> uuid.UUID:
    konto = lege_konto_an(
        session,
        haushalt_id=forderung.haushalt_id,
        kontoart="aktiv",
        rolle=rolle,
        bezeichnung=bezeichnung,
    )
    session.add(ForderungKonto(forderung_id=forderung.id, konto_id=konto.id))
    session.flush()
    return konto.id


def lege_zahlungskonto_an(session: Session, forderung: ForderungZeile) -> None:
    _lege_forderungskonto_an(session, forderung, ROLLE_ZAHLUNGEN, "Zahlungseingänge")


def buche_entstehung(
    session: Session,
    forderung: ForderungZeile,
    *,
    kennung: str,
    betrag: Decimal,
    entstanden_am: date | None,
) -> tuple[uuid.UUID, uuid.UUID]:
    """Konto des Bestandteils anlegen und seinen Betrag buchen; liefert Konto und Buchung.

    Ohne Tag der Entstehung gilt der Tag der Eröffnung der Forderung (Kap. 4.3).
    """
    konto_id = _lege_forderungskonto_an(session, forderung, ROLLE_BESTANDTEIL, kennung)
    eroeffnung = haushaltskonto(
        session,
        haushalt_id=forderung.haushalt_id,
        rolle=ROLLE_EROEFFNUNG,
        kontoart="eigenkapital",
        bezeichnung="Eröffnung Forderungen",
    )
    buchung = buche(
        session,
        haushalt_id=forderung.haushalt_id,
        art=ART_ENTSTEHUNG,
        wertstellung=entstanden_am or forderung.eroeffnet_am,
        postings=[PostingEingabe(konto_id, betrag), PostingEingabe(eroeffnung.id, -betrag)],
    )
    return konto_id, buchung.id


def buche_zahlung(
    session: Session, forderung: ForderungZeile, *, datum: date, betrag: Decimal
) -> Buchung:
    """Zahlungseingang: Soll Externe Mittel, Haben Zahlungseingänge (Kap. 4.3)."""
    zahlungen = session.scalars(
        select(Konto.id)
        .join(ForderungKonto, ForderungKonto.konto_id == Konto.id)
        .where(ForderungKonto.forderung_id == forderung.id, Konto.rolle == ROLLE_ZAHLUNGEN)
    ).one()
    extern = externe_mittel(session, forderung.haushalt_id)
    return buche(
        session,
        haushalt_id=forderung.haushalt_id,
        art=ART_ZAHLUNG,
        wertstellung=datum,
        postings=[PostingEingabe(extern.id, betrag), PostingEingabe(zahlungen, -betrag)],
    )
