# SPDX-License-Identifier: AGPL-3.0-or-later
"""Migration 0046: Bestandteil berichtigen (Fachkonzept Kap. 4.1, 4.3).

Die Laufzeitrolle darf den Ursprungsbetrag ändern, Konto, Art und Kennung weiter nicht; der
Rückweg nimmt das Recht zurück und lässt die Daten, wie sie sind.
"""

from alembic import command
from sqlalchemy import URL, Connection, text

from app.kern.db import erzeuge_engine
from app.kern.db.bootstrap import APP_ROLE
from tests.datenbank import HEAD, alembic_config, neue_testdatenbank


def aenderbar(verbindung: Connection) -> set[str]:
    """Spalten von ``bestandteil``, die die Laufzeitrolle ändern darf."""
    return set(
        verbindung.scalars(
            text(
                "SELECT attname FROM pg_attribute WHERE attrelid = 'public.bestandteil'::regclass"
                " AND attnum > 0 AND NOT attisdropped"
                " AND has_column_privilege(:rolle, attrelid, attnum, 'UPDATE')"
            ),
            {"rolle": APP_ROLE},
        )
    )


def test_recht_und_rueckweg(admin_url: URL) -> None:
    tage = {"entstanden_am", "faellig_am", "kenntnis_am"}
    with neue_testdatenbank(admin_url) as datenbank:
        owner = erzeuge_engine(datenbank.owner_url)
        try:
            with owner.connect() as verbindung:
                assert aenderbar(verbindung) == tage | {"ursprungsbetrag"}
            with owner.begin() as verbindung:
                command.downgrade(alembic_config(verbindung), "0045")
            with owner.connect() as verbindung:
                assert aenderbar(verbindung) == tage
            with owner.begin() as verbindung:
                command.upgrade(alembic_config(verbindung), HEAD)
            with owner.connect() as verbindung:
                assert aenderbar(verbindung) == tage | {"ursprungsbetrag"}
        finally:
            owner.dispose()
