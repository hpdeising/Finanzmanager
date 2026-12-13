# SPDX-License-Identifier: AGPL-3.0-or-later
"""Automatischer Abschluss offener Importläufe (Fachkonzept Kap. 8, Entscheidung vom 29.11.2026).

Ein offener Lauf wird 7 Tage nach ``angelegt_am`` abgeschlossen; seine offenen Zeilen werden
verworfen wie beim ausdrücklichen Abschluss. Ein neuer Lauf schließt ältere nicht ab.

Die Tests altern Läufe mit der Eigentümerrolle, weil die Laufzeitrolle ``angelegt_am`` nicht
ändern darf. Alle Daten sind erfunden.
"""

import uuid
from datetime import date, timedelta
from decimal import Decimal

import pytest
from sqlalchemy import func, select, text
from sqlalchemy.orm import Session

from app.kern.haushalt import lege_haushalt_an
from app.kern.import_ import (
    ABSCHLUSS_NACH,
    Format,
    ImportLauf,
    ImportZeile,
    LaufAbgeschlossenError,
    Richtung,
    Umsatz,
    importiere,
    kandidaten,
    laeufe,
    lauf,
    markiere_gebucht,
)
from app.kern.ledger import EXTERNE_MITTEL, PostingEingabe, buche, lege_konto_an
from tests.datenbank import person


def umsatz(zweck: str) -> Umsatz:
    return Umsatz(
        buchungstag=date(2025, 2, 3),
        valuta=None,
        betrag=Decimal("150.00"),
        richtung=Richtung.BELASTUNG,
        gegen_name="Muster Inkasso GmbH",
        gegen_iban="DE02120300000000202051",
        verwendungszweck=zweck,
    )


def neuer_lauf(session: Session, haushalt_id: uuid.UUID, *zwecke: str) -> ImportLauf:
    return importiere(
        session,
        haushalt_id=haushalt_id,
        benutzer_id=person(session, haushalt_id),
        umsaetze=[umsatz(z) for z in zwecke],
        dateiformat=Format.CAMT053,
        profil_name=None,
    )


def altere(session: Session, lauf_id: uuid.UUID, alter: timedelta) -> None:
    session.execute(
        text("UPDATE import_lauf SET angelegt_am = now() - :alter WHERE id = :id"),
        {"alter": alter, "id": lauf_id},
    )
    session.expire_all()


def buche_zeile(session: Session, haushalt_id: uuid.UUID, zeile_id: uuid.UUID) -> None:
    extern = lege_konto_an(
        session,
        haushalt_id=haushalt_id,
        kontoart="eigenkapital",
        rolle=EXTERNE_MITTEL,
        bezeichnung="Externe Mittel",
    ).id
    zahlungen = lege_konto_an(
        session, haushalt_id=haushalt_id, kontoart="passiv", rolle="test.z", bezeichnung="Z"
    ).id
    buchung = buche(
        session,
        haushalt_id=haushalt_id,
        art="test.zahlung",
        wertstellung=date(2025, 2, 3),
        postings=[
            PostingEingabe(zahlungen, Decimal("150.00")),
            PostingEingabe(extern, Decimal("-150.00")),
        ],
    )
    markiere_gebucht(session, haushalt_id=haushalt_id, zeile_id=zeile_id, buchung_ids=[buchung.id])


@pytest.fixture
def haushalt_id(owner_session: Session) -> uuid.UUID:
    return lege_haushalt_an(owner_session, betriebsart="einzel").id


def test_frist_sind_sieben_tage() -> None:
    """Produkteinstellung, keine Rechtsfrist und kein Stammdatum (29.11.2026)."""
    assert timedelta(days=7) == ABSCHLUSS_NACH


def test_vor_ablauf_bleibt_der_lauf_offen(owner_session: Session, haushalt_id: uuid.UUID) -> None:
    neu = neuer_lauf(owner_session, haushalt_id, "Rate 1")
    altere(owner_session, neu.id, ABSCHLUSS_NACH - timedelta(minutes=1))
    gefunden = lauf(owner_session, haushalt_id, neu.id)
    assert gefunden.abgeschlossen_am is None
    assert len(kandidaten(owner_session, gefunden)) == 1


def test_nach_sieben_tagen_abgeschlossen(owner_session: Session, haushalt_id: uuid.UUID) -> None:
    """Offene Zeilen werden verworfen, gebuchte bleiben; Abschluss genau 7 Tage nach Anlage."""
    neu = neuer_lauf(owner_session, haushalt_id, "Rate 1", "Rate 2")
    gebucht = kandidaten(owner_session, neu)[0].zeile.id
    buche_zeile(owner_session, haushalt_id, gebucht)
    altere(owner_session, neu.id, ABSCHLUSS_NACH)
    gefunden = lauf(owner_session, haushalt_id, neu.id)
    assert gefunden.abgeschlossen_am is not None
    assert gefunden.abgeschlossen_am == gefunden.angelegt_am + ABSCHLUSS_NACH
    assert [k.zeile.id for k in kandidaten(owner_session, gefunden)] == [gebucht]
    anzahl = owner_session.scalar(select(func.count()).select_from(ImportZeile))
    assert anzahl == 1


def test_auch_beim_auflisten(owner_session: Session, haushalt_id: uuid.UUID) -> None:
    alt = neuer_lauf(owner_session, haushalt_id, "Rate 1")
    altere(owner_session, alt.id, ABSCHLUSS_NACH + timedelta(days=3))
    assert [x.abgeschlossen_am is not None for x in laeufe(owner_session, haushalt_id)] == [True]


def test_neuer_lauf_schliesst_aeltere_nicht_ab(
    owner_session: Session, haushalt_id: uuid.UUID
) -> None:
    """Zwei Konten, zwei Dateien: Beide Läufe bleiben offen."""
    erster = neuer_lauf(owner_session, haushalt_id, "Konto 1")
    altere(owner_session, erster.id, timedelta(days=1))
    zweiter = neuer_lauf(owner_session, haushalt_id, "Konto 2")
    offen = {x.id for x in laeufe(owner_session, haushalt_id) if x.abgeschlossen_am is None}
    assert offen == {erster.id, zweiter.id}


def test_abgelaufener_lauf_nimmt_keine_buchung(
    owner_session: Session, haushalt_id: uuid.UUID
) -> None:
    """Auch wenn ihn noch niemand abgerufen hat: Eine Buchung prüft die Frist zuerst."""
    neu = neuer_lauf(owner_session, haushalt_id, "Rate 1", "Rate 2")
    gebucht = kandidaten(owner_session, neu)[0].zeile.id
    buche_zeile(owner_session, haushalt_id, gebucht)
    altere(owner_session, neu.id, ABSCHLUSS_NACH)
    with pytest.raises(LaufAbgeschlossenError):
        buche_zeile(owner_session, haushalt_id, gebucht)


def test_nur_der_eigene_haushalt(owner_session: Session, haushalt_id: uuid.UUID) -> None:
    alt = neuer_lauf(owner_session, haushalt_id, "Rate 1")
    altere(owner_session, alt.id, ABSCHLUSS_NACH)
    anderer = lege_haushalt_an(owner_session, betriebsart="einzel").id
    assert laeufe(owner_session, anderer) == []
    owner_session.expire_all()
    roh = owner_session.get(ImportLauf, alt.id)
    assert roh is not None
    assert roh.abgeschlossen_am is None
