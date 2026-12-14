# SPDX-License-Identifier: AGPL-3.0-or-later
"""Eine frisch eingerichtete Installation für Tests von Sicherung und Sicherungsdienst.

Haushalt, Benutzer mit Schlüsseln, Sicherungsschlüssel, eine Buchung mit Storno und zwei
Dokumente. Die Fixtures dazu stehen in ``conftest.py``. Alle Daten sind erfunden.
"""

import uuid
from dataclasses import dataclass
from datetime import UTC, date, datetime
from decimal import Decimal
from pathlib import Path
from typing import Any

from sqlalchemy import URL, Engine, text
from sqlalchemy.orm import Session

from app.kern.audit import handle_als
from app.kern.ledger import PostingEingabe, buche, lege_konto_an
from app.kern.sicherheit import Benutzer, lade_ein, nimm_an
from app.kern.sicherung import Bericht, stelle_wieder_her
from app.kern.sicherung.wiederherstellen import Zustimmung
from tests.anmeldung import GUENSTIG, PASSWORT
from tests.datenbank import Sitzungsdatenbank

TEST_PG_BIN_VARIABLE = "FINANZMANAGER_TEST_PG_BIN"
T0 = datetime(2026, 12, 8, 12, 0, tzinfo=UTC)
NEUES_PASSWORT = "Bratkartoffeln-mit-Ei"
ZWEITE_PERSON = "jonas"
ZWEITES_PASSWORT = "Kartoffelsalat-mit-Senf"


@dataclass
class Instanz:
    datenbank: Sitzungsdatenbank
    admin_url: URL
    ablage: Path
    ziel: Path
    app: Engine
    haushalt_id: uuid.UUID
    benutzer_id: uuid.UUID
    dek: bytes
    wiederherstellungsschluessel: str

    def sitzung(self) -> Session:
        """Sitzung der Laufzeitrolle, die wie nach der Anmeldung für den Benutzer handelt.

        Ohne Handelnden lehnt das Audit-Log Änderungen ab (E-55); gilt bis zum ersten Commit.
        """
        session = Session(self.app)
        handle_als(session, self.benutzer_id)
        return session

    def zeilen(self, sql: str) -> list[Any]:
        with self.app.connect() as verbindung:
            return list(verbindung.execute(text(sql)).all())

    def dateien(self) -> dict[str, bytes]:
        return {p.name: p.read_bytes() for p in self.ablage.iterdir() if p.is_file()}

    def neu_verbinden(self) -> None:
        """Nach dem Umschalten sind die alten Verbindungen beendet."""
        self.app.dispose()


def buche_einmal(session: Session, haushalt_id: uuid.UUID, betrag: str) -> uuid.UUID:
    a = lege_konto_an(
        session, haushalt_id=haushalt_id, kontoart="passiv", rolle="test.a", bezeichnung="A"
    )
    b = lege_konto_an(
        session, haushalt_id=haushalt_id, kontoart="aktiv", rolle="test.b", bezeichnung="B"
    )
    return buche(
        session,
        haushalt_id=haushalt_id,
        art="test.buchung",
        wertstellung=date(2026, 3, 2),
        postings=[
            PostingEingabe(konto_id=a.id, betrag=Decimal(betrag)),
            PostingEingabe(konto_id=b.id, betrag=-Decimal(betrag)),
        ],
    ).id


def stelle_her(
    instanz: Instanz,
    datei: Path,
    geheimnis: str = PASSWORT,
    *,
    zustimmung: Zustimmung | None = None,
    nur_pruefen: bool = False,
) -> Bericht:
    instanz.neu_verbinden()
    try:
        return stelle_wieder_her(
            datei,
            geheimnis,
            admin_url=instanz.admin_url,
            owner_url=instanz.datenbank.owner_url,
            ablage=instanz.ablage,
            zustimmung=zustimmung,
            nur_pruefen=nur_pruefen,
        )
    finally:
        instanz.neu_verbinden()


def lade_zweite_person_ein(instanz: Instanz) -> uuid.UUID:
    """Zweite Person über Einladung und Annahme, wie in der Oberfläche (E-51); gibt ihre ID."""
    with instanz.sitzung() as session:
        _, code = lade_ein(
            session,
            verwalter=session.get_one(Benutzer, instanz.benutzer_id),
            dek=instanz.dek,
            betriebsart="haushalt_gemeinsam",
            hasher=GUENSTIG,
            zeitpunkt=T0,
        )
        session.commit()
    with Session(instanz.app) as session:
        benutzer, _ = nimm_an(
            session,
            code=code,
            anmeldename=ZWEITE_PERSON,
            passwort=ZWEITES_PASSWORT,
            hasher=GUENSTIG,
            zeitpunkt=T0,
        )
        handle_als(session, benutzer.id)
        session.commit()
        return benutzer.id
