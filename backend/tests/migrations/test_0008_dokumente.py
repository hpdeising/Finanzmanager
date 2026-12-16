# SPDX-License-Identifier: AGPL-3.0-or-later
"""Migration 0008: Dokumente, ihre Zuordnung zur Akte und Belege von Ereignissen.

Geprüft werden die Regeln, die nur die Datenbank durchsetzt: Rechte der Laufzeitrolle,
Prüfungen der Spalten, Akte von Ereignis und Beleg, Löschen mit allen Zuordnungen und der
Rückweg. Alle Daten sind erfunden.
"""

import uuid
from typing import Any

import pytest
from alembic import command
from sqlalchemy import URL, Engine, text
from sqlalchemy.exc import DBAPIError
from sqlalchemy.orm import Session

from app.kern.db import erzeuge_engine
from app.kern.db.bootstrap import APP_ROLE
from tests.datenbank import (
    HEAD,
    alembic_config,
    constraint_name,
    leere_audit_log,
    migriere,
    neue_testdatenbank,
    person,
    roh_haushalt,
    sqlstate,
)

RECHTE = ("SELECT", "INSERT", "UPDATE", "DELETE", "TRUNCATE", "REFERENCES", "TRIGGER")


def katalog(engine: Engine, sql: str, **parameter: object) -> list[Any]:
    with engine.connect() as verbindung:
        return list(verbindung.execute(text(sql), parameter).all())


def roh_dokument(sitzung: Session, haushalt_id: uuid.UUID, **werte: object) -> uuid.UUID:
    zeile: dict[str, object] = {
        "art": "pdf",
        "name": "Titel.pdf",
        "sha": bytes(32),
        "groesse": 100,
        "version": 1,
    }
    zeile.update(werte)
    return sitzung.execute(
        text(
            "INSERT INTO dokument (haushalt_id, art, dateiname, sha256, groesse,"
            " schluesselversion) VALUES (:h, :art, :name, :sha, :groesse, :version)"
            " RETURNING id"
        ),
        {"h": haushalt_id, **zeile},
    ).scalar_one()


def roh_akte(sitzung: Session, haushalt_id: uuid.UUID) -> uuid.UUID:
    glaeubiger = sitzung.execute(
        text(
            "INSERT INTO glaeubiger (haushalt_id, angelegt_von, name)"
            " VALUES (:h, :b, 'Muster') RETURNING id"
        ),
        {"h": haushalt_id, "b": person(sitzung, haushalt_id)},
    ).scalar_one()
    return sitzung.execute(
        text(
            "INSERT INTO akte (haushalt_id, eigentuemer_id, glaeubiger_id)"
            " VALUES (:h, :b, :g) RETURNING id"
        ),
        {"h": haushalt_id, "b": person(sitzung, haushalt_id), "g": glaeubiger},
    ).scalar_one()


def roh_ereignis(sitzung: Session, akte_id: uuid.UUID) -> uuid.UUID:
    return sitzung.execute(
        text(
            "INSERT INTO ereignis (akte_id, typ, datum)"
            " VALUES (:a, 'titel_erhalten', '2026-12-01') RETURNING id"
        ),
        {"a": akte_id},
    ).scalar_one()


def zuordnen(sitzung: Session, akte_id: uuid.UUID, dokument_id: uuid.UUID) -> None:
    sitzung.execute(
        text("INSERT INTO akte_dokument (akte_id, dokument_id) VALUES (:a, :d)"),
        {"a": akte_id, "d": dokument_id},
    )


def belegen(
    sitzung: Session, akte_id: uuid.UUID, ereignis_id: uuid.UUID, dokument_id: uuid.UUID
) -> None:
    sitzung.execute(
        text("INSERT INTO ereignis_beleg (ereignis_id, akte_id, dokument_id) VALUES (:e, :a, :d)"),
        {"e": ereignis_id, "a": akte_id, "d": dokument_id},
    )


def anzahl(sitzung: Session, tabelle: str) -> int:
    return sitzung.execute(text(f"SELECT count(*) FROM {tabelle}")).scalar_one()  # noqa: S608


@pytest.mark.parametrize(
    ("tabelle", "erlaubt"),
    [
        ("dokument", {"SELECT", "INSERT", "DELETE"}),
        # DELETE seit Migration 0012: Akte ohne Buchungen löschen (E-45).
        ("akte_dokument", {"SELECT", "INSERT", "DELETE"}),
        ("ereignis_beleg", {"SELECT", "INSERT", "DELETE"}),
    ],
)
def test_rechte_der_laufzeitrolle(owner_engine: Engine, tabelle: str, erlaubt: set[str]) -> None:
    """Ein Dokument wird angelegt oder endgültig gelöscht (Kap. 11.1); ändern darf die
    Laufzeitrolle seit Migration 0022 nur die Schlüsselversion (Schlüsselwechsel, E-52), an
    der Zuordnung zur Akte seit Migration 0033 nur den Stand des Schriftstücks (E-60)."""
    for recht in RECHTE:
        zeilen = katalog(
            owner_engine,
            "SELECT has_table_privilege(:rolle, :tabelle, :recht)",
            rolle=APP_ROLE,
            tabelle=f"public.{tabelle}",
            recht=recht,
        )
        assert zeilen == [(recht in erlaubt,)], (tabelle, recht)
    spalten = katalog(
        owner_engine,
        "SELECT attname FROM pg_attribute WHERE attrelid = CAST(:tabelle AS regclass)"
        " AND attnum > 0 AND NOT attisdropped"
        " AND has_column_privilege(:rolle, attrelid, attnum, 'UPDATE') ORDER BY attname",
        rolle=APP_ROLE,
        tabelle=f"public.{tabelle}",
    )
    erwartet = {
        "dokument": ["schluesselversion"],
        "akte_dokument": [
            "bezeichnung",
            "datum_schreiben",
            "gegenstandslos",
            "schluesselversion",
            "versendet_am",
        ],
    }.get(tabelle, [])
    assert [spalte for (spalte,) in spalten] == erwartet, tabelle


@pytest.mark.parametrize(
    ("werte", "constraint"),
    [
        ({"art": "docx"}, "ck_dokument_art"),
        ({"name": ""}, "ck_dokument_dateiname_format"),
        ({"name": " Titel.pdf"}, "ck_dokument_dateiname_format"),
        ({"name": "ordner/Titel.pdf"}, "ck_dokument_dateiname_format"),
        ({"name": "ordner\\Titel.pdf"}, "ck_dokument_dateiname_format"),
        ({"name": "Zeile\nzwei.pdf"}, "ck_dokument_dateiname_format"),
        ({"name": "a" * 256}, "ck_dokument_dateiname_format"),
        ({"sha": bytes(31)}, "ck_dokument_sha256_laenge"),
        ({"groesse": 0}, "ck_dokument_groesse"),
        ({"groesse": 20 * 1024 * 1024 + 1}, "ck_dokument_groesse"),
        ({"version": 0}, "ck_dokument_schluesselversion"),
    ],
)
def test_pruefungen(session: Session, werte: dict[str, object], constraint: str) -> None:
    haushalt_id = roh_haushalt(session)
    with pytest.raises(DBAPIError) as fehler:
        roh_dokument(session, haushalt_id, **werte)
    assert constraint_name(fehler.value) == constraint


def test_dokument_gehoert_zu_hoechstens_einer_akte(session: Session) -> None:
    haushalt_id = roh_haushalt(session)
    dokument_id = roh_dokument(session, haushalt_id)
    zuordnen(session, roh_akte(session, haushalt_id), dokument_id)
    with pytest.raises(DBAPIError) as fehler:
        zuordnen(session, roh_akte(session, haushalt_id), dokument_id)
    assert constraint_name(fehler.value) == "uq_akte_dokument_dokument_id"


def test_beleg_nur_aus_derselben_akte(session: Session) -> None:
    """Ab Migration 0031 prüft das ein Trigger statt der zusammengesetzten Fremdschlüssel."""
    haushalt_id = roh_haushalt(session)
    akte, andere = roh_akte(session, haushalt_id), roh_akte(session, haushalt_id)
    dokument_id = roh_dokument(session, haushalt_id)
    zuordnen(session, andere, dokument_id)
    ereignis_id = roh_ereignis(session, akte)
    with pytest.raises(DBAPIError) as fehler, session.begin_nested():
        belegen(session, akte, ereignis_id, dokument_id)
    assert constraint_name(fehler.value) == "ereignis_beleg_zuordnung"
    with pytest.raises(DBAPIError) as fehler:
        belegen(session, andere, ereignis_id, dokument_id)
    assert constraint_name(fehler.value) == "ereignis_beleg_zuordnung"


def test_loeschen_entfernt_zuordnung_und_beleg(session: Session) -> None:
    """Die Laufzeitrolle löscht nur das Dokument; die Zuordnungen fallen mit (Kap. 11.1)."""
    haushalt_id = roh_haushalt(session)
    akte = roh_akte(session, haushalt_id)
    dokument_id = roh_dokument(session, haushalt_id)
    zuordnen(session, akte, dokument_id)
    belegen(session, akte, roh_ereignis(session, akte), dokument_id)
    session.execute(text("DELETE FROM dokument WHERE id = :d"), {"d": dokument_id})
    assert (anzahl(session, "akte_dokument"), anzahl(session, "ereignis_beleg")) == (0, 0)
    assert anzahl(session, "ereignis") == 1


def test_ereignis_loeschen_entfernt_seinen_beleg(session: Session) -> None:
    haushalt_id = roh_haushalt(session)
    akte = roh_akte(session, haushalt_id)
    dokument_id = roh_dokument(session, haushalt_id)
    zuordnen(session, akte, dokument_id)
    ereignis_id = roh_ereignis(session, akte)
    belegen(session, akte, ereignis_id, dokument_id)
    session.execute(text("DELETE FROM ereignis WHERE id = :e"), {"e": ereignis_id})
    assert (anzahl(session, "ereignis_beleg"), anzahl(session, "akte_dokument")) == (0, 1)


def test_rueckweg_ohne_dokumente(admin_url: URL) -> None:
    with neue_testdatenbank(admin_url) as datenbank:
        owner = erzeuge_engine(datenbank.owner_url)
        try:
            leere_audit_log(owner)
            with owner.begin() as verbindung:
                command.downgrade(alembic_config(verbindung), "0007")
            tabellen = katalog(
                owner,
                "SELECT relname FROM pg_class WHERE relnamespace = 'public'::regnamespace"
                " AND relname IN ('dokument', 'akte_dokument', 'ereignis_beleg')",
            )
            assert tabellen == []
            migriere(datenbank.owner_url)
            assert katalog(owner, "SELECT version_num FROM alembic_version") == [(HEAD,)]
        finally:
            owner.dispose()


def test_rueckweg_bricht_ab_wenn_dokumente_existieren(admin_url: URL) -> None:
    with neue_testdatenbank(admin_url) as datenbank:
        app = erzeuge_engine(datenbank.app_url)
        owner = erzeuge_engine(datenbank.owner_url)
        try:
            with Session(app) as sitzung:
                haushalt_id = roh_haushalt(sitzung)
                person(sitzung, haushalt_id)
                roh_dokument(sitzung, haushalt_id)
                sitzung.commit()
            leere_audit_log(owner)
            with pytest.raises(DBAPIError) as fehler, owner.begin() as verbindung:
                command.downgrade(alembic_config(verbindung), "0007")
            assert sqlstate(fehler.value) == "55000"
            assert katalog(owner, "SELECT version_num FROM alembic_version") == [(HEAD,)]
        finally:
            app.dispose()
            owner.dispose()
