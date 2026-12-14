# SPDX-License-Identifier: AGPL-3.0-or-later
"""Migration 0022: Entfernen eines Benutzers und Schlüsselwechsel (Fachkonzept 4.5, 11.1,
E-52).

Geprüft werden die Rechte der Laufzeitrolle, die Prüfungen, der eindeutige laufende Wechsel je
Haushalt, die Schlüsselversion der Sitzung, das Audit-Log, der neue Anlass für
Sicherungsaufträge und der Rückweg. Alle Daten sind erfunden.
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
    migriere,
    neue_testdatenbank,
    pruefe_aufgeschobene,
    sqlstate,
)
from tests.migrations.test_0021_einladung import haushalt_von, katalog, roh_benutzer

RECHTE = ("SELECT", "INSERT", "UPDATE", "DELETE", "TRUNCATE", "REFERENCES", "TRIGGER")


def roh_wechsel(
    sitzung: Session,
    haushalt_id: uuid.UUID,
    *,
    alte_version: int = 1,
    neue_version: int = 2,
    alter_dek: bytes | None = bytes(60),
    beendet: bool = False,
) -> uuid.UUID:
    return sitzung.execute(
        text(
            "INSERT INTO schluesselwechsel"
            " (haushalt_id, alte_version, neue_version, alter_dek, begonnen_am, beendet_am)"
            " VALUES (:h, :a, :n, :d, now(), CASE WHEN :b THEN now() END) RETURNING id"
        ),
        {"h": haushalt_id, "a": alte_version, "n": neue_version, "d": alter_dek, "b": beendet},
    ).scalar_one()


def roh_sitzung(sitzung: Session, benutzer_id: uuid.UUID, **spalten: object) -> None:
    werte: dict[str, object] = {
        "token_hash": "a" * 64,
        "benutzer_id": benutzer_id,
        "csrf_token": "b" * 64,
        "dek": bytes(60),
        "schluesselversion": 1,
        **spalten,
    }
    werte = {k: v for k, v in werte.items() if v is not None}
    sitzung.execute(
        text(
            f"INSERT INTO sitzung ({', '.join(werte)})"  # noqa: S608 – feste Spaltennamen
            f" VALUES ({', '.join(':' + k for k in werte)})"
        ),
        werte,
    )


def rechte(owner_engine: Engine, tabelle: str) -> set[str]:
    return {
        recht
        for recht in RECHTE
        if katalog(
            owner_engine,
            "SELECT has_table_privilege(:rolle, :tabelle, :recht)",
            rolle=APP_ROLE,
            tabelle=f"public.{tabelle}",
            recht=recht,
        )[0][0]
    }


def update_spalten(owner_engine: Engine, tabelle: str) -> list[str]:
    return [
        z[0]
        for z in katalog(
            owner_engine,
            "SELECT attname FROM pg_attribute WHERE attrelid = CAST(:tabelle AS regclass)"
            " AND attnum > 0 AND NOT attisdropped"
            " AND has_column_privilege(:rolle, attrelid, attnum, 'UPDATE') ORDER BY attname",
            rolle=APP_ROLE,
            tabelle=f"public.{tabelle}",
        )
    ]


# --- Rechte --------------------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("tabelle", "erwartet", "spalten"),
    [
        ("schluesselwechsel", {"SELECT", "INSERT"}, ["alter_dek", "beendet_am"]),
        ("dokument", {"SELECT", "INSERT", "DELETE"}, ["schluesselversion"]),
        ("sicherungsschluessel", {"SELECT", "INSERT"}, ["angelegt_am", "oeffentlich", "privat"]),
    ],
)
def test_rechte_der_laufzeitrolle(
    owner_engine: Engine, tabelle: str, erwartet: set[str], spalten: list[str]
) -> None:
    assert rechte(owner_engine, tabelle) == erwartet
    assert update_spalten(owner_engine, tabelle) == spalten


def test_sitzung_darf_ihre_schluesselversion_aendern(owner_engine: Engine) -> None:
    """Die handelnde Sitzung bekommt beim Entfernen den neuen DEK und seine Version."""
    assert update_spalten(owner_engine, "sitzung") == ["dek", "schluesselversion", "zuletzt_aktiv"]


def test_umschlaege_lassen_sich_loeschen(owner_engine: Engine) -> None:
    """Beim Entfernen verschwinden die Umschläge der Person (E-52)."""
    assert "DELETE" in rechte(owner_engine, "schluessel_umschlag")


def test_alte_versionen_bleiben_unveraenderlich(session: Session) -> None:
    benutzer_id = roh_benutzer(session)
    wechsel_id = roh_wechsel(session, haushalt_von(session, benutzer_id))
    with pytest.raises(DBAPIError) as fehler:
        session.execute(
            text("UPDATE schluesselwechsel SET neue_version = 5 WHERE id = :w"), {"w": wechsel_id}
        )
    assert sqlstate(fehler.value) == "42501"


# --- Prüfungen -----------------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("aenderung", "constraint"),
    [
        ({"alte_version": 0, "neue_version": 1}, "ck_schluesselwechsel_versionen"),
        ({"neue_version": 3}, "ck_schluesselwechsel_versionen"),
        ({"alter_dek": None}, "ck_schluesselwechsel_stand"),
        ({"alter_dek": bytes(59)}, "ck_schluesselwechsel_stand"),
        ({"beendet": True}, "ck_schluesselwechsel_stand"),
    ],
)
def test_pruefungen(session: Session, aenderung: dict[str, Any], constraint: str) -> None:
    haushalt_id = haushalt_von(session, roh_benutzer(session))
    with pytest.raises(DBAPIError) as fehler:
        roh_wechsel(session, haushalt_id, **aenderung)
    assert constraint_name(fehler.value) == constraint


@pytest.mark.parametrize(("version", "fehlercode"), [(None, "23502"), (0, "23514"), (-1, "23514")])
def test_schluesselversion_der_sitzung_pflicht_und_positiv(
    session: Session, version: int | None, fehlercode: str
) -> None:
    """Ohne Vorgabe: Jede Sitzung nennt die Version ihres DEK ausdrücklich."""
    benutzer_id = roh_benutzer(session)
    with pytest.raises(DBAPIError) as fehler:
        roh_sitzung(session, benutzer_id, schluesselversion=version)
    assert sqlstate(fehler.value) == fehlercode
    if fehlercode == "23514":
        assert constraint_name(fehler.value) == "ck_sitzung_schluesselversion"


def test_sitzung_mit_version(session: Session) -> None:
    roh_sitzung(session, roh_benutzer(session), schluesselversion=2)


def test_beendet_ohne_alten_dek(session: Session) -> None:
    haushalt_id = haushalt_von(session, roh_benutzer(session))
    roh_wechsel(session, haushalt_id, alter_dek=None, beendet=True)
    roh_wechsel(session, haushalt_id, alte_version=2, neue_version=3, alter_dek=None, beendet=True)


def test_hoechstens_ein_laufender_wechsel(session: Session) -> None:
    haushalt_id = haushalt_von(session, roh_benutzer(session))
    roh_wechsel(session, haushalt_id, alter_dek=None, beendet=True)
    roh_wechsel(session, haushalt_id, alte_version=2, neue_version=3)
    with pytest.raises(DBAPIError) as fehler:
        roh_wechsel(session, haushalt_id, alte_version=3, neue_version=4)
    assert constraint_name(fehler.value) == "ix_schluesselwechsel_laufend"


@pytest.mark.parametrize(
    ("anlass", "erlaubt"),
    [("schluesselwechsel_beendet", True), ("schluesselwechsel_begonnen", False)],
)
def test_anlass_des_sicherungsauftrags(session: Session, anlass: str, *, erlaubt: bool) -> None:
    haushalt_id = haushalt_von(session, roh_benutzer(session))
    sql = text("INSERT INTO sicherungsauftrag (haushalt_id, anlass) VALUES (:h, :a)")
    if erlaubt:
        session.execute(sql, {"h": haushalt_id, "a": anlass})
        return
    with pytest.raises(DBAPIError) as fehler:
        session.execute(sql, {"h": haushalt_id, "a": anlass})
    assert constraint_name(fehler.value) == "ck_sicherungsauftrag_anlass"


# --- Audit-Log -----------------------------------------------------------------------------------


def test_audit_log_nennt_den_wechsel(session: Session) -> None:
    haushalt_id = haushalt_von(session, roh_benutzer(session))
    wechsel_id = roh_wechsel(session, haushalt_id)
    session.execute(
        text("UPDATE schluesselwechsel SET alter_dek = NULL, beendet_am = now() WHERE id = :w"),
        {"w": wechsel_id},
    )
    pruefe_aufgeschobene(session)
    zeilen = session.execute(
        text(
            "SELECT entitaet_id, aktion, felder FROM audit_log"
            " WHERE entitaet_typ = 'schluesselwechsel' ORDER BY id"
        )
    ).all()
    assert [tuple(z) for z in zeilen] == [
        (wechsel_id, "anlegen", None),
        (wechsel_id, "aendern", ["alter_dek", "beendet_am"]),
    ]


def test_trigger_feuert_immer_und_zurueckgestellt(owner_engine: Engine) -> None:
    zeilen = katalog(
        owner_engine,
        "SELECT t.tgenabled, t.tgdeferrable, t.tginitdeferred FROM pg_trigger AS t"
        " WHERE t.tgname = 'audit_log' AND t.tgrelid = 'public.schluesselwechsel'::regclass",
    )
    assert [tuple(z) for z in zeilen] == [("A", True, True)]


# --- Rückweg -------------------------------------------------------------------------------------


def test_rueckweg_ohne_wechsel(admin_url: URL) -> None:
    with neue_testdatenbank(admin_url) as datenbank:
        owner = erzeuge_engine(datenbank.owner_url)
        try:
            with owner.begin() as verbindung:
                command.downgrade(alembic_config(verbindung), "0021")
            assert katalog(owner, "SELECT to_regclass('public.schluesselwechsel') IS NULL") == [
                (True,)
            ]
            assert "DELETE" not in rechte(owner, "schluessel_umschlag")
            assert update_spalten(owner, "dokument") == []
            assert update_spalten(owner, "sicherungsschluessel") == []
            assert update_spalten(owner, "sitzung") == ["zuletzt_aktiv"]
            assert katalog(
                owner,
                "SELECT count(*) FROM information_schema.columns"
                " WHERE table_name = 'sitzung' AND column_name = 'schluesselversion'",
            ) == [(0,)]
            migriere(datenbank.owner_url)
            assert katalog(owner, "SELECT version_num FROM alembic_version") == [(HEAD,)]
        finally:
            owner.dispose()


@pytest.mark.parametrize("was", ["wechsel", "auftrag"])
def test_rueckweg_bricht_ab(admin_url: URL, was: str) -> None:
    """Die alte Fassung kennt nur eine Schlüsselversion; der Rückweg ändert nichts."""
    with neue_testdatenbank(admin_url) as datenbank:
        app = erzeuge_engine(datenbank.app_url)
        owner = erzeuge_engine(datenbank.owner_url)
        try:
            with Session(app) as sitzung:
                haushalt_id = haushalt_von(sitzung, roh_benutzer(sitzung))
                if was == "wechsel":
                    roh_wechsel(sitzung, haushalt_id, alter_dek=None, beendet=True)
                else:
                    sitzung.execute(
                        text(
                            "INSERT INTO sicherungsauftrag (haushalt_id, anlass)"
                            " VALUES (:h, 'schluesselwechsel_beendet')"
                        ),
                        {"h": haushalt_id},
                    )
                sitzung.commit()
            with pytest.raises(DBAPIError) as fehler, owner.begin() as verbindung:
                command.downgrade(alembic_config(verbindung), "0021")
            assert sqlstate(fehler.value) == "55000"
            assert katalog(owner, "SELECT version_num FROM alembic_version") == [(HEAD,)]
        finally:
            app.dispose()
            owner.dispose()
