# SPDX-License-Identifier: AGPL-3.0-or-later
"""Fixtures für Sicherung und Sicherungsdienst gegen echtes PostgreSQL 18 (Kap. 11.1, E-44).

``pg_dump`` und ``pg_restore`` (ab Version 18) kommen aus ``FINANZMANAGER_TEST_PG_BIN``;
fehlt die Variable, schlagen die Tests fehl, statt übersprungen zu werden (CLAUDE.md).
"""

import os
from collections.abc import Iterator
from pathlib import Path

import pytest
from sqlalchemy import URL
from sqlalchemy.orm import Session

from app.kern.audit import handle_als
from app.kern.db import erzeuge_engine
from app.kern.dokumente import Ablage, lege_dokument_an
from app.kern.haushalt import lege_haushalt_an
from app.kern.ledger import storniere
from app.kern.sicherheit import lege_benutzer_an, lege_schluessel_an, starte_sitzung
from app.kern.sicherung import PG_BIN_VARIABLE, stelle_sicherungsschluessel_sicher
from app.kern.sicherung.erstellen import MARKIERUNG
from tests.anmeldung import ANMELDENAME, GUENSTIG, PASSWORT
from tests.datenbank import neue_testdatenbank
from tests.kern.dokumente.beispiele import JPEG, PDF
from tests.kern.sicherung.instanz import T0, TEST_PG_BIN_VARIABLE, Instanz, buche_einmal


@pytest.fixture
def pg_bin(monkeypatch: pytest.MonkeyPatch) -> str:
    verzeichnis = os.environ.get(TEST_PG_BIN_VARIABLE)
    if not verzeichnis:
        pytest.fail(
            f"{TEST_PG_BIN_VARIABLE} fehlt: Verzeichnis mit pg_dump und pg_restore ab Version 18"
            " (CONTRIBUTING.md, Abschnitt „Test-Datenbank“). Nicht übersprungen (CLAUDE.md).",
            pytrace=False,
        )
    monkeypatch.setenv(PG_BIN_VARIABLE, verzeichnis)
    return verzeichnis


@pytest.fixture
def instanz(pg_bin: str, admin_url: URL, tmp_path: Path) -> Iterator[Instanz]:
    with neue_testdatenbank(admin_url) as datenbank:
        ablage = tmp_path / "dokumente"
        ablage.mkdir(mode=0o700)
        ziel = tmp_path / "sicherungen"
        ziel.mkdir()
        # Wie nach install.sh oder ausprobieren: Das Ziel trägt die Markierung.
        (ziel / MARKIERUNG).write_text("Ziel der Sicherungen\n", encoding="utf-8")
        app = erzeuge_engine(datenbank.app_url)
        try:
            with Session(app) as session:
                haushalt = lege_haushalt_an(session, betriebsart="einzel", bundesland="SH")
                benutzer = lege_benutzer_an(
                    session,
                    haushalt_id=haushalt.id,
                    anmeldename=ANMELDENAME,
                    passwort=PASSWORT,
                    hasher=GUENSTIG,
                )
                # Wie die Einrichtung: Die erste Person handelt fürs Audit-Log (E-55).
                handle_als(session, benutzer.id)
                zugang = lege_schluessel_an(
                    session, benutzer=benutzer, passwort=PASSWORT, hasher=GUENSTIG, zeitpunkt=T0
                )
                assert zugang.wiederherstellungsschluessel is not None
                stelle_sicherungsschluessel_sicher(session, haushalt_id=haushalt.id, dek=zugang.dek)
                starte_sitzung(
                    session,
                    benutzer_id=benutzer.id,
                    dek=zugang.dek,
                    schluesselversion=zugang.schluesselversion,
                    zeitpunkt=T0,
                )
                original = buche_einmal(session, haushalt.id, "123.45")
                storniere(session, buchung_id=original)
                for name, daten in (("Titel.pdf", PDF), ("Brief.jpg", JPEG)):
                    lege_dokument_an(
                        session,
                        Ablage(ablage),
                        haushalt_id=haushalt.id,
                        dek=zugang.dek,
                        dateiname=name,
                        daten=daten,
                    )
                session.commit()
                ids = (haushalt.id, benutzer.id)
            yield Instanz(
                datenbank=datenbank,
                admin_url=admin_url,
                ablage=ablage,
                ziel=ziel,
                app=app,
                haushalt_id=ids[0],
                benutzer_id=ids[1],
                dek=zugang.dek,
                wiederherstellungsschluessel=zugang.wiederherstellungsschluessel,
            )
        finally:
            app.dispose()
