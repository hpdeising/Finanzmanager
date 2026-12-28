# SPDX-License-Identifier: AGPL-3.0-or-later
"""Migration 0060: mehrere eigene Namen von Hand (Fachkonzept Kap. 4.5, 8; E-80). Geprüft werden
der Bestand und der Rückweg. Alle Daten sind erfunden.
"""

import pytest
from alembic import command
from sqlalchemy import URL, Engine
from sqlalchemy.exc import DBAPIError
from sqlalchemy.orm import Session

from app.kern.db import erzeuge_engine
from tests.datenbank import (
    alembic_config,
    constraint_name,
    migriere,
    neue_testdatenbank,
    person,
    roh_haushalt,
    sqlstate,
)
from tests.migrations.test_0008_dokumente import katalog
from tests.migrations.test_0043_konten import TEXT, einfuegen

NAMEN = "SELECT id, herkunft FROM eigener_name ORDER BY id"


def _rueckweg(owner: Engine) -> None:
    with owner.begin() as verbindung:
        command.downgrade(alembic_config(verbindung), "0059")


def test_bestand_bleibt_und_rueckweg_nur_mit_einem_namen(admin_url: URL) -> None:
    with neue_testdatenbank(admin_url) as datenbank:
        owner = erzeuge_engine(datenbank.owner_url)
        try:
            _rueckweg(owner)
            with Session(owner) as sitzung:
                haushalt = roh_haushalt(sitzung)
                werte: dict[str, object] = {
                    "haushalt_id": haushalt,
                    "eigentuemer_id": person(sitzung, haushalt),
                    "name": TEXT,
                    "schluesselversion": 1,
                }
                for herkunft in ("auszug", "auszug", "hand"):
                    einfuegen(sitzung, "eigener_name", werte | {"herkunft": herkunft})
                sitzung.commit()
            vorher = katalog(owner, NAMEN)
            assert len(vorher) == 3
            migriere(datenbank.owner_url)
            assert katalog(owner, NAMEN) == vorher
            _rueckweg(owner)  # Mit einem Namen von Hand geht es zurück.
            assert katalog(owner, NAMEN) == vorher
            with Session(owner) as sitzung, pytest.raises(DBAPIError) as doppelt:
                einfuegen(sitzung, "eigener_name", werte | {"herkunft": "hand"})
            assert constraint_name(doppelt.value) == "uq_eigener_name_von_hand"
            migriere(datenbank.owner_url)
            with Session(owner) as sitzung:
                einfuegen(sitzung, "eigener_name", werte | {"herkunft": "hand"})
                sitzung.commit()
            with pytest.raises(DBAPIError) as fehler:
                _rueckweg(owner)
            assert sqlstate(fehler.value) == "55000"
            assert len(katalog(owner, NAMEN)) == 4
        finally:
            owner.dispose()
