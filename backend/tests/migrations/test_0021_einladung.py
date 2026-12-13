# SPDX-License-Identifier: AGPL-3.0-or-later
"""Migration 0021: Einladung weiterer Benutzer (Fachkonzept 4.5, 11.1, E-51, E-53).

Geprüft werden die Rechte der Laufzeitrolle, die Prüfungen, die Einträge im Audit-Log, der neue
Anlass für Sicherungsaufträge und der Rückweg. Alle Daten sind erfunden.
"""

import uuid
from typing import Any

import pytest
from alembic import command
from sqlalchemy import URL, Engine, text
from sqlalchemy.exc import DBAPIError
from sqlalchemy.orm import Session

from app.kern.audit import handle_als
from app.kern.db import erzeuge_engine
from app.kern.db.bootstrap import APP_ROLE
from tests.datenbank import (
    HEAD,
    alembic_config,
    constraint_name,
    migriere,
    neue_testdatenbank,
    pruefe_aufgeschobene,
    roh_haushalt,
    sqlstate,
)

RECHTE = ("SELECT", "INSERT", "UPDATE", "DELETE", "TRUNCATE", "REFERENCES", "TRIGGER")
HASH = "$argon2id$v=19$m=8,t=1,p=1$c2FsdHNhbHQ$aGFzaGhhc2hoYXNo"


def katalog(engine: Engine, sql: str, **parameter: object) -> list[Any]:
    with engine.connect() as verbindung:
        return list(verbindung.execute(text(sql), parameter).all())


def roh_benutzer(sitzung: Session, haushalt_id: uuid.UUID | None = None) -> uuid.UUID:
    benutzer_id = sitzung.execute(
        text(
            "INSERT INTO benutzer (haushalt_id, anmeldename, passwort_hash, verwalter)"
            " VALUES (:h, :n, :p, true) RETURNING id"
        ),
        {"h": haushalt_id or roh_haushalt(sitzung), "n": f"p-{uuid.uuid4().hex[:8]}", "p": HASH},
    ).scalar_one()
    handle_als(sitzung, benutzer_id)
    return benutzer_id


def haushalt_von(sitzung: Session, benutzer_id: uuid.UUID) -> uuid.UUID:
    return sitzung.execute(
        text("SELECT haushalt_id FROM benutzer WHERE id = :b"), {"b": benutzer_id}
    ).scalar_one()


def roh_einladung(
    sitzung: Session,
    benutzer_id: uuid.UUID,
    *,
    haushalt_id: uuid.UUID | None = None,
    betriebsart: str | None = "haushalt_gemeinsam",
    salz: bytes = bytes(16),
    speicher: int = 8,
    umschlag: bytes = bytes(60),
) -> uuid.UUID:
    return sitzung.execute(
        text(
            "INSERT INTO einladung (haushalt_id, eingeladen_von, betriebsart, salz,"
            " kdf_speicher, kdf_durchlaeufe, kdf_parallel, umschlag, gueltig_bis)"
            " VALUES (:h, :b, :a, :s, :k, 1, 1, :u, now() + interval '1 day') RETURNING id"
        ),
        {
            "h": haushalt_id or haushalt_von(sitzung, benutzer_id),
            "b": benutzer_id,
            "a": betriebsart,
            "s": salz,
            "k": speicher,
            "u": umschlag,
        },
    ).scalar_one()


# --- Rechte --------------------------------------------------------------------------------------


def test_rechte_der_laufzeitrolle(owner_engine: Engine) -> None:
    """Lesen, anlegen, löschen (Annahme, Rückzug, Ablauf), nie ändern (E-19, E-51)."""
    rechte = {
        recht
        for recht in RECHTE
        if katalog(
            owner_engine,
            "SELECT has_table_privilege(:rolle, 'public.einladung', :recht)",
            rolle=APP_ROLE,
            recht=recht,
        )[0][0]
    }
    assert rechte == {"SELECT", "INSERT", "DELETE"}
    spalten = katalog(
        owner_engine,
        "SELECT attname FROM pg_attribute WHERE attrelid = 'public.einladung'::regclass"
        " AND attnum > 0 AND NOT attisdropped"
        " AND has_column_privilege(:rolle, attrelid, attnum, 'UPDATE')",
        rolle=APP_ROLE,
    )
    assert spalten == []


def test_laufzeitrolle_aendert_keine_einladung(session: Session) -> None:
    benutzer_id = roh_benutzer(session)
    roh_einladung(session, benutzer_id)
    with pytest.raises(DBAPIError) as fehler:
        session.execute(text("UPDATE einladung SET gueltig_bis = now() + interval '9 days'"))
    assert sqlstate(fehler.value) == "42501"


def test_laufzeitrolle_aendert_die_betriebsart(session: Session) -> None:
    benutzer_id = roh_benutzer(session)
    session.execute(
        text("UPDATE haushalt SET betriebsart = 'haushalt_getrennt' WHERE id = :h"),
        {"h": haushalt_von(session, benutzer_id)},
    )
    with pytest.raises(DBAPIError) as fehler:
        session.execute(text("UPDATE haushalt SET bundesland = 'HH'"))
    assert sqlstate(fehler.value) == "42501"


# --- Prüfungen -----------------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("aenderung", "constraint"),
    [
        ({"betriebsart": "einzel"}, "ck_einladung_betriebsart"),
        ({"salz": bytes(15)}, "ck_einladung_salz_laenge"),
        ({"umschlag": bytes(59)}, "ck_einladung_umschlag_laenge"),
        ({"umschlag": bytes(80)}, "ck_einladung_umschlag_laenge"),
        ({"speicher": 7}, "ck_einladung_kdf_parameter"),
    ],
)
def test_pruefungen(session: Session, aenderung: dict[str, Any], constraint: str) -> None:
    benutzer_id = roh_benutzer(session)
    with pytest.raises(DBAPIError) as fehler:
        roh_einladung(session, benutzer_id, **aenderung)
    assert constraint_name(fehler.value) == constraint


def test_ohne_betriebsart_erlaubt(session: Session) -> None:
    """Ab der dritten Person ist die Betriebsart schon gewählt (E-53)."""
    roh_einladung(session, roh_benutzer(session), betriebsart=None)


def test_einladender_gehoert_zum_haushalt(session: Session) -> None:
    benutzer_id = roh_benutzer(session)
    with pytest.raises(DBAPIError) as fehler:
        roh_einladung(session, benutzer_id, haushalt_id=roh_haushalt(session))
    assert constraint_name(fehler.value) == "fk_einladung_eingeladen_von_benutzer"


@pytest.mark.parametrize(
    ("anlass", "erlaubt"), [("einladung_angenommen", True), ("einladung_erstellt", False)]
)
def test_anlass_des_sicherungsauftrags(session: Session, anlass: str, *, erlaubt: bool) -> None:
    haushalt_id = roh_haushalt(session)
    sql = text("INSERT INTO sicherungsauftrag (haushalt_id, anlass) VALUES (:h, :a)")
    if erlaubt:
        session.execute(sql, {"h": haushalt_id, "a": anlass})
        return
    with pytest.raises(DBAPIError) as fehler:
        session.execute(sql, {"h": haushalt_id, "a": anlass})
    assert constraint_name(fehler.value) == "ck_sicherungsauftrag_anlass"


# --- Audit-Log -----------------------------------------------------------------------------------


def test_audit_log_nennt_die_einladung(session: Session) -> None:
    benutzer_id = roh_benutzer(session)
    einladung_id = roh_einladung(session, benutzer_id)
    session.execute(text("DELETE FROM einladung WHERE id = :e"), {"e": einladung_id})
    session.execute(
        text("UPDATE haushalt SET betriebsart = 'haushalt_gemeinsam' WHERE id = :h"),
        {"h": haushalt_von(session, benutzer_id)},
    )
    pruefe_aufgeschobene(session)
    zeilen = session.execute(
        text(
            "SELECT entitaet_typ, entitaet_id, aktion, felder FROM audit_log"
            " WHERE entitaet_typ IN ('einladung', 'haushalt') ORDER BY id"
        )
    ).all()
    assert [tuple(z) for z in zeilen] == [
        ("einladung", einladung_id, "anlegen", None),
        ("einladung", einladung_id, "loeschen", None),
        ("haushalt", haushalt_von(session, benutzer_id), "aendern", ["betriebsart"]),
    ]


def test_trigger_feuert_immer_und_zurueckgestellt(owner_engine: Engine) -> None:
    zeilen = katalog(
        owner_engine,
        "SELECT t.tgenabled, t.tgdeferrable, t.tginitdeferred FROM pg_trigger AS t"
        " WHERE t.tgname = 'audit_log' AND t.tgrelid = 'public.einladung'::regclass",
    )
    assert [tuple(z) for z in zeilen] == [("A", True, True)]


# --- Rückweg -------------------------------------------------------------------------------------


def test_rueckweg_ohne_einladungen(admin_url: URL) -> None:
    with neue_testdatenbank(admin_url) as datenbank:
        owner = erzeuge_engine(datenbank.owner_url)
        try:
            with owner.begin() as verbindung:
                command.downgrade(alembic_config(verbindung), "0020")
            assert katalog(owner, "SELECT to_regclass('public.einladung') IS NULL") == [(True,)]
            assert katalog(
                owner,
                "SELECT has_any_column_privilege(:rolle, 'public.haushalt', 'UPDATE')",
                rolle=APP_ROLE,
            ) == [(False,)]
            migriere(datenbank.owner_url)
            assert katalog(owner, "SELECT version_num FROM alembic_version") == [(HEAD,)]
        finally:
            owner.dispose()


@pytest.mark.parametrize("was", ["einladung", "auftrag"])
def test_rueckweg_bricht_ab(admin_url: URL, was: str) -> None:
    """Die alte Fassung kennte weder Einladungen noch den Anlass; der Rückweg ändert nichts."""
    with neue_testdatenbank(admin_url) as datenbank:
        app = erzeuge_engine(datenbank.app_url)
        owner = erzeuge_engine(datenbank.owner_url)
        try:
            with Session(app) as sitzung:
                benutzer_id = roh_benutzer(sitzung)
                if was == "einladung":
                    roh_einladung(sitzung, benutzer_id)
                else:
                    sitzung.execute(
                        text(
                            "INSERT INTO sicherungsauftrag (haushalt_id, anlass)"
                            " VALUES (:h, 'einladung_angenommen')"
                        ),
                        {"h": haushalt_von(sitzung, benutzer_id)},
                    )
                sitzung.commit()
            with pytest.raises(DBAPIError) as fehler, owner.begin() as verbindung:
                command.downgrade(alembic_config(verbindung), "0020")
            assert sqlstate(fehler.value) == "55000"
            assert katalog(owner, "SELECT version_num FROM alembic_version") == [(HEAD,)]
        finally:
            app.dispose()
            owner.dispose()
