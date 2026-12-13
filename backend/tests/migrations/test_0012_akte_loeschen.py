# SPDX-License-Identifier: AGPL-3.0-or-later
"""Migration 0012: Akte ohne Buchungen löschen (Fachkonzept 4.5, E-45).

Geprüft werden Rechte der Laufzeitrolle, der Schutz gebuchter Konten in der Datenbank und der
Rückweg. Alle Daten sind erfunden.
"""

import uuid
from decimal import Decimal
from typing import Any

import pytest
from alembic import command
from sqlalchemy import URL, Engine, text
from sqlalchemy.exc import DBAPIError
from sqlalchemy.orm import Session

from app.kern.db import erzeuge_engine
from app.kern.db.bootstrap import APP_ROLE
from app.module.verbindlichkeiten.akten import (
    lege_akte_an,
    lege_bestandteil_an,
    lege_glaeubiger_an,
)
from app.module.verbindlichkeiten.domain import Bestandteil, Bestandteilart
from tests.datenbank import (
    HEAD,
    alembic_config,
    constraint_name,
    leere_audit_log,
    migriere,
    neue_testdatenbank,
    person,
    roh_haushalt,
)

RECHTE = ("SELECT", "INSERT", "UPDATE", "DELETE", "TRUNCATE", "REFERENCES", "TRIGGER")


def katalog(engine: Engine, sql: str, **parameter: object) -> list[Any]:
    with engine.connect() as verbindung:
        return list(verbindung.execute(text(sql), parameter).all())


def recht(engine: Engine, tabelle: str, recht: str) -> bool:
    zeilen = katalog(
        engine,
        "SELECT has_table_privilege(:rolle, :tabelle, :recht)",
        rolle=APP_ROLE,
        tabelle=f"public.{tabelle}",
        recht=recht,
    )
    return bool(zeilen[0][0])


@pytest.mark.parametrize("tabelle", ["akte", "akte_konto", "akte_dokument", "konto"])
def test_laufzeitrolle_darf_loeschen_aber_nicht_leeren(owner_engine: Engine, tabelle: str) -> None:
    assert recht(owner_engine, tabelle, "DELETE")
    assert not recht(owner_engine, tabelle, "TRUNCATE")


def test_buchungen_bleiben_unveraenderlich(owner_engine: Engine) -> None:
    for tabelle in ("buchung", "posting", "konto_sperre", "bestandteil"):
        for verboten in ("UPDATE", "DELETE", "TRUNCATE"):
            if tabelle == "bestandteil" and verboten == "UPDATE":
                continue  # einzelne Spalten, Migration 0003
            assert not recht(owner_engine, tabelle, verboten), (tabelle, verboten)


def akte(session: Session, *, gebucht: bool) -> tuple[uuid.UUID, list[uuid.UUID]]:
    haushalt_id = roh_haushalt(session)
    eigentuemer_id = person(session, haushalt_id)
    glaeubiger_id = lege_glaeubiger_an(
        session, haushalt_id=haushalt_id, angelegt_von=eigentuemer_id, name="Muster Inkasso"
    )
    akte_id = lege_akte_an(
        session, haushalt_id=haushalt_id, eigentuemer_id=eigentuemer_id, glaeubiger_id=glaeubiger_id
    )
    if gebucht:
        lege_bestandteil_an(
            session,
            akte_id=akte_id,
            bestandteil=Bestandteil(
                kennung="hauptforderung",
                art=Bestandteilart.HAUPTFORDERUNG,
                betrag=Decimal("100.00"),
            ),
        )
    session.flush()
    konten = list(
        session.scalars(text("SELECT konto_id FROM akte_konto WHERE akte_id = :a"), {"a": akte_id})
    )
    return akte_id, konten


def test_konto_ohne_postings_laesst_sich_loesen_und_loeschen(session: Session) -> None:
    akte_id, konten = akte(session, gebucht=False)
    session.execute(text("DELETE FROM akte_konto WHERE akte_id = :a"), {"a": akte_id})
    session.execute(text("DELETE FROM konto WHERE id = ANY(:k)"), {"k": konten})
    session.execute(text("DELETE FROM akte WHERE id = :a"), {"a": akte_id})
    session.flush()


def test_gebuchtes_konto_bleibt_an_der_akte(session: Session) -> None:
    """Der Trigger hält Konten mit Postings an ihrer Akte, auch am Programm vorbei."""
    akte_id, _ = akte(session, gebucht=True)
    with pytest.raises(DBAPIError) as fehler, session.begin_nested():
        session.execute(text("DELETE FROM akte_konto WHERE akte_id = :a"), {"a": akte_id})
    assert constraint_name(fehler.value) == "akte_konto_gebucht"


def test_gebuchtes_konto_laesst_sich_nicht_loeschen(session: Session) -> None:
    _, konten = akte(session, gebucht=True)
    gebucht = session.scalars(
        text("SELECT DISTINCT konto_id FROM posting WHERE konto_id = ANY(:k)"), {"k": konten}
    ).all()
    assert gebucht
    with pytest.raises(DBAPIError) as fehler, session.begin_nested():
        session.execute(text("DELETE FROM konto WHERE id = :k"), {"k": gebucht[0]})
    # Den Fremdschlüssel von akte_konto prüft die Datenbank vor dem von posting.
    assert constraint_name(fehler.value) in {
        "fk_akte_konto_konto_id_konto",
        "fk_bestandteil_konto_id_konto",
        "fk_posting_konto_id_konto",
    }


def test_trigger_feuert_immer(owner_engine: Engine) -> None:
    assert katalog(
        owner_engine,
        "SELECT tgenabled FROM pg_trigger WHERE tgname = 'akte_konto_vor_delete'",
    ) == [("A",)]


def test_rueckweg(admin_url: URL) -> None:
    with neue_testdatenbank(admin_url) as datenbank:
        owner = erzeuge_engine(datenbank.owner_url)
        try:
            leere_audit_log(owner)
            with owner.begin() as verbindung:
                command.downgrade(alembic_config(verbindung), "0011")
            for tabelle in ("akte", "akte_konto", "akte_dokument", "konto"):
                assert not recht(owner, tabelle, "DELETE"), tabelle
            assert katalog(
                owner, "SELECT count(*) FROM pg_trigger WHERE tgname = 'akte_konto_vor_delete'"
            ) == [(0,)]
            migriere(datenbank.owner_url)
            assert katalog(owner, "SELECT version_num FROM alembic_version") == [(HEAD,)]
        finally:
            owner.dispose()
