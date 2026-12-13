# SPDX-License-Identifier: AGPL-3.0-or-later
"""Migration 0011: abgelegte Schreiben als Entwurf kennzeichnen (Fachkonzept Kap. 9, 4.5).

Ein erzeugtes Schreiben wird nur auf Wunsch abgelegt und bleibt als „Entwurf“ gekennzeichnet;
die Kennzeichnung steht an der Zuordnung zur Akte und wird nie geändert. Alle Daten sind
erfunden.
"""

from alembic import command
from sqlalchemy import URL, Engine, text
from sqlalchemy.orm import Session

from app.kern.db import erzeuge_engine
from tests.datenbank import (
    HEAD,
    alembic_config,
    leere_audit_log,
    migriere,
    neue_testdatenbank,
    roh_haushalt,
)
from tests.migrations.test_0008_dokumente import katalog, roh_akte, roh_dokument, zuordnen


def test_ohne_angabe_kein_entwurf(session: Session) -> None:
    haushalt_id = roh_haushalt(session)
    akte = roh_akte(session, haushalt_id)
    dokument_id = roh_dokument(session, haushalt_id)
    zuordnen(session, akte, dokument_id)
    entwurf = session.execute(
        text("SELECT entwurf FROM akte_dokument WHERE dokument_id = :d"), {"d": dokument_id}
    ).scalar_one()
    assert entwurf is False


def test_laufzeitrolle_legt_entwurf_an_aendert_ihn_aber_nicht(owner_engine: Engine) -> None:
    rechte = katalog(
        owner_engine,
        "SELECT privilege_type FROM information_schema.column_privileges"
        " WHERE grantee = 'finanzmanager_app' AND table_name = 'akte_dokument'"
        " AND column_name = 'entwurf' ORDER BY privilege_type",
    )
    assert [r[0] for r in rechte] == ["INSERT", "SELECT"]


def test_rueckweg(admin_url: URL) -> None:
    with neue_testdatenbank(admin_url) as datenbank:
        app = erzeuge_engine(datenbank.app_url)
        owner = erzeuge_engine(datenbank.owner_url)
        try:
            with Session(app) as sitzung:
                haushalt_id = roh_haushalt(sitzung)
                akte = roh_akte(sitzung, haushalt_id)
                dokument_id = roh_dokument(sitzung, haushalt_id)
                sitzung.execute(
                    text(
                        "INSERT INTO akte_dokument (akte_id, dokument_id, entwurf)"
                        " VALUES (:a, :d, true)"
                    ),
                    {"a": akte, "d": dokument_id},
                )
                sitzung.commit()
            leere_audit_log(owner)
            with owner.begin() as verbindung:
                command.downgrade(alembic_config(verbindung), "0010")
            spalten = katalog(
                owner,
                "SELECT column_name FROM information_schema.columns"
                " WHERE table_name = 'akte_dokument' AND column_name = 'entwurf'",
            )
            assert spalten == []
            assert katalog(owner, "SELECT count(*) FROM akte_dokument") == [(1,)]
            migriere(datenbank.owner_url)
            assert katalog(owner, "SELECT version_num FROM alembic_version") == [(HEAD,)]
            assert katalog(owner, "SELECT entwurf FROM akte_dokument") == [(False,)]
        finally:
            app.dispose()
            owner.dispose()
