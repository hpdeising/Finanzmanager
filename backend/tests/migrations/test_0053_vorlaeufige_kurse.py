# SPDX-License-Identifier: AGPL-3.0-or-later
"""Migration 0053: vorläufige Kurse im Depot (Fachkonzept Kap. 4.5, 5.7; E-73).

Geprüft werden die Regel der Spalte, der Weg vorhandener Kurse und der Rückweg; die Rechte der
Laufzeitrolle prüft ``test_0048_depot``. Alle Daten sind erfunden.
"""

import pytest
from alembic import command
from sqlalchemy import URL, Engine, text
from sqlalchemy.exc import DBAPIError
from sqlalchemy.orm import Session

from app.kern.db import erzeuge_engine
from tests.datenbank import (
    HEAD,
    alembic_config,
    constraint_name,
    migriere,
    neue_testdatenbank,
    sqlstate,
)
from tests.migrations.test_0008_dokumente import katalog
from tests.migrations.test_0048_depot import Anlage


def _kurs(anlage: Anlage, herkunft: str | None, abgerufen: int | None = None) -> None:
    anlage.sitzung.execute(
        text(
            "INSERT INTO kurs (wertpapier_id, tag, kurs, herkunft, abgerufen)"
            " VALUES (:papier, '2025-01-02', 1, :herkunft, :abgerufen)"
        ),
        {"papier": anlage.papier, "herkunft": herkunft, "abgerufen": abgerufen},
    )


@pytest.mark.parametrize(
    ("herkunft", "abgerufen", "erlaubt"),
    [
        ("quelle", None, True),
        ("hand", 2, True),
        (None, 2, True),
        ("hand", None, False),
        ("datei", None, False),
        (None, None, False),
    ],
)
def test_vorlaeufig_ist_nur_ein_kurs_der_quelle(
    owner_engine: Engine, herkunft: str | None, abgerufen: int | None, erlaubt: bool
) -> None:
    with Session(owner_engine) as sitzung:
        _kurs(Anlage(sitzung), herkunft, abgerufen)
        befehl = text("UPDATE kurs SET vorlaeufig = true")
        if erlaubt:
            sitzung.execute(befehl)
        else:
            with pytest.raises(DBAPIError) as fehler:
                sitzung.execute(befehl)
            assert constraint_name(fehler.value) == "ck_kurs_vorlaeufig"
        sitzung.rollback()


def _rueckweg(owner: Engine) -> None:
    with owner.begin() as verbindung:
        command.downgrade(alembic_config(verbindung), "0052")


def test_vorhandene_kurse_und_rueckweg(admin_url: URL) -> None:
    """Alte Kurse gelten als endgültig; mit einem vorläufigen bricht der Rückweg ab."""
    with neue_testdatenbank(admin_url) as datenbank:
        owner = erzeuge_engine(datenbank.owner_url)
        try:
            _rueckweg(owner)
            with Session(owner) as sitzung:
                _kurs(Anlage(sitzung), "quelle")
                sitzung.commit()
                migriere(datenbank.owner_url)
                assert katalog(owner, "SELECT vorlaeufig FROM kurs") == [(False,)]
                _rueckweg(owner)
                migriere(datenbank.owner_url)
                sitzung.execute(text("UPDATE kurs SET vorlaeufig = true"))
                sitzung.commit()
            with pytest.raises(DBAPIError) as fehler:
                _rueckweg(owner)
            assert sqlstate(fehler.value) == "55000"
            assert katalog(owner, "SELECT version_num FROM alembic_version") == [(HEAD,)]
        finally:
            owner.dispose()
