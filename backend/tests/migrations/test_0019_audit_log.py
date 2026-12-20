# SPDX-License-Identifier: AGPL-3.0-or-later
"""Migration 0019: Audit-Log (Fachkonzept 4.5, 11.1, E-55).

Geprüft werden die Rechte der Laufzeitrolle, die Einträge der Trigger, dass sie nur Namen von
Feldern und nie Werte enthalten, die Ablehnung ohne handelnden Benutzer, die Ausnahmen, die
Übereinstimmung von Register und Datenbank und der Rückweg. Alle Daten sind erfunden.
"""

import importlib
import uuid
from typing import Any

import pytest
from alembic import command
from sqlalchemy import URL, Engine, text
from sqlalchemy.exc import DBAPIError
from sqlalchemy.orm import Session

from app.kern.audit import BENUTZER_EINSTELLUNG, REGISTER
from app.kern.db import erzeuge_engine
from app.kern.db.bootstrap import APP_ROLE
from tests.datenbank import (
    HEAD,
    alembic_config,
    constraint_name,
    migriere,
    neue_testdatenbank,
    person,
    pruefe_aufgeschobene,
    roh_haushalt,
    sqlstate,
)
from tests.migrations.test_0018_mehrere_benutzer import freigeben, roh_akte, roh_benutzer

RECHTE = ("SELECT", "INSERT", "UPDATE", "DELETE", "TRUNCATE", "REFERENCES", "TRIGGER")
# Bits von pg_trigger.tgtype (PostgreSQL, src/include/catalog/pg_trigger.h).
EREIGNIS_BITS = {"anlegen": 1 << 2, "loeschen": 1 << 3, "aendern": 1 << 4}


def katalog(engine: Engine, sql: str, **parameter: object) -> list[Any]:
    with engine.connect() as verbindung:
        return list(verbindung.execute(text(sql), parameter).all())


def roh_profil(sitzung: Session, haushalt_id: uuid.UUID, name: str = "Musterbank") -> uuid.UUID:
    return sitzung.execute(
        text(
            "INSERT INTO csv_profil (haushalt_id, name, spalte_buchungstag, spalte_betrag,"
            " spalten_verwendungszweck, trennzeichen, kodierung, datumsformat,"
            " dezimaltrennzeichen, kopfzeilen_ueberspringen)"
            " VALUES (:h, :n, 'Tag', 'Betrag', ARRAY['Zweck'], ';', 'utf-8', '%d.%m.%Y',"
            " ',', 0) RETURNING id"
        ),
        {"h": haushalt_id, "n": name},
    ).scalar_one()


def eintraege(sitzung: Session, entitaet_typ: str) -> list[Any]:
    pruefe_aufgeschobene(sitzung)
    return list(
        sitzung.execute(
            text(
                "SELECT haushalt_id, benutzer_id, zugang, entitaet_id, aktion, felder"
                " FROM audit_log WHERE entitaet_typ = :t ORDER BY id"
            ),
            {"t": entitaet_typ},
        ).all()
    )


def ohne_handelnden(sitzung: Session) -> None:
    sitzung.execute(
        text("SELECT set_config(:e, '', true)"), {"e": BENUTZER_EINSTELLUNG}
    ).scalar_one()


# --- Rechte --------------------------------------------------------------------------------------


def test_laufzeitrolle_liest_und_haengt_nur_an(owner_engine: Engine) -> None:
    rechte = {
        recht
        for recht in RECHTE
        if katalog(
            owner_engine,
            "SELECT has_table_privilege(:rolle, 'public.audit_log', :recht)",
            rolle=APP_ROLE,
            recht=recht,
        )[0][0]
    }
    assert rechte == {"SELECT", "INSERT"}


@pytest.mark.parametrize(
    "sql",
    ["UPDATE audit_log SET aktion = 'anlegen'", "DELETE FROM audit_log", "TRUNCATE audit_log"],
)
def test_laufzeitrolle_aendert_nichts(session: Session, sql: str) -> None:
    with pytest.raises(DBAPIError) as fehler:
        session.execute(text(sql))
    assert sqlstate(fehler.value) == "42501"


# --- Einträge ------------------------------------------------------------------------------------


def test_anlegen_aendern_loeschen(session: Session) -> None:
    haushalt_id = roh_haushalt(session)
    erika = person(session, haushalt_id)
    profil_id = roh_profil(session, haushalt_id)
    session.execute(
        text("UPDATE csv_profil SET name = 'Beispielbank', trennzeichen = ',' WHERE id = :p"),
        {"p": profil_id},
    )
    session.execute(text("DELETE FROM csv_profil WHERE id = :p"), {"p": profil_id})
    assert eintraege(session, "csv_profil") == [
        (haushalt_id, erika, "anmeldung", profil_id, "anlegen", None),
        (haushalt_id, erika, "anmeldung", profil_id, "aendern", ["name", "trennzeichen"]),
        (haushalt_id, erika, "anmeldung", profil_id, "loeschen", None),
    ]


def test_keine_werte_im_audit_log(session: Session) -> None:
    """E-55: nur Namen geänderter Felder; kein Wert einer Spalte steht im Eintrag."""
    haushalt_id = roh_haushalt(session)
    person(session, haushalt_id)
    profil_id = roh_profil(session, haushalt_id, "Wert-im-Klartext")
    session.execute(
        text("UPDATE csv_profil SET name = 'Anderer-Wert' WHERE id = :p"), {"p": profil_id}
    )
    pruefe_aufgeschobene(session)
    inhalt = session.execute(
        text("SELECT string_agg(to_jsonb(a)::text, ' ') FROM audit_log AS a")
    ).scalar_one()
    assert "Wert-im-Klartext" not in inhalt
    assert "Anderer-Wert" not in inhalt


def test_aenderung_ohne_unterschied_ist_kein_eintrag(session: Session) -> None:
    haushalt_id = roh_haushalt(session)
    person(session, haushalt_id)
    profil_id = roh_profil(session, haushalt_id)
    session.execute(text("UPDATE csv_profil SET name = name WHERE id = :p"), {"p": profil_id})
    assert [zeile.aktion for zeile in eintraege(session, "csv_profil")] == ["anlegen"]


def test_ohne_handelnden_abgelehnt(session: Session) -> None:
    roh_profil(session, roh_haushalt(session))
    with pytest.raises(DBAPIError) as fehler:
        pruefe_aufgeschobene(session)
    assert sqlstate(fehler.value) == "42501"
    assert constraint_name(fehler.value) == "audit_log_benutzer"


def test_handelnder_erst_am_ende_der_transaktion(session: Session) -> None:
    """Die Einrichtung legt den Benutzer an und setzt ihn danach als Handelnden."""
    haushalt_id = roh_haushalt(session)
    profil_id = roh_profil(session, haushalt_id)
    erika = person(session, haushalt_id)
    assert eintraege(session, "csv_profil") == [
        (haushalt_id, erika, "anmeldung", profil_id, "anlegen", None)
    ]
    assert eintraege(session, "benutzer") == [
        (haushalt_id, erika, "anmeldung", erika, "anlegen", None)
    ]


def test_sperre_nach_fehlversuchen_ist_kein_eintrag(session: Session) -> None:
    """P-24: Anmeldungen stehen nicht im Audit-Log, auch nicht die Sperre je Gerät."""
    haushalt_id = roh_haushalt(session)
    erika = person(session, haushalt_id)
    pruefe_aufgeschobene(session)
    ohne_handelnden(session)
    session.execute(
        text("UPDATE benutzer SET heimnetz_gesperrt_bis = now() WHERE id = :b"), {"b": erika}
    )
    assert [zeile.aktion for zeile in eintraege(session, "benutzer")] == ["anlegen"]


def test_aenderung_am_benutzer(session: Session) -> None:
    haushalt_id = roh_haushalt(session)
    erika = person(session, haushalt_id)
    session.execute(
        text(
            "UPDATE benutzer SET passwort_hash = '$argon2id$neu', heimnetz_gesperrt_bis = now()"
            " WHERE id = :b"
        ),
        {"b": erika},
    )
    assert [(z.aktion, z.felder) for z in eintraege(session, "benutzer")] == [
        ("anlegen", None),
        ("aendern", ["passwort_hash"]),
    ]


def test_haushalt_entsteht_ohne_eintrag(session: Session) -> None:
    """Am Haushalt nur Änderungen; die Einrichtung legt ihn an, bevor es Benutzer gibt."""
    roh_haushalt(session)
    assert eintraege(session, "haushalt") == []


def test_verknuepfung_gehoert_zur_akte(session: Session) -> None:
    haushalt_id = roh_haushalt(session)
    erika = roh_benutzer(session, haushalt_id, "erika", verwalter=True)
    max_ = roh_benutzer(session, haushalt_id, "max", verwalter=False)
    akte_id = roh_akte(session, haushalt_id, erika)
    freigeben(session, akte_id, max_, "lesen")
    session.execute(
        text("UPDATE akte_freigabe SET stufe = 'bearbeiten' WHERE benutzer_id = :b"), {"b": max_}
    )
    assert [(z.entitaet_id, z.aktion, z.felder) for z in eintraege(session, "akte_freigabe")] == [
        (akte_id, "anlegen", None),
        (akte_id, "aendern", ["stufe"]),
    ]


def test_eigentuemerrolle_schreibt_nichts(owner_engine: Engine) -> None:
    """Migrationen, Wiederherstellung und der Dienst der Sicherung handeln für niemanden."""
    with owner_engine.connect() as verbindung, verbindung.begin() as transaktion:
        haushalt_id = verbindung.execute(
            text("INSERT INTO haushalt (betriebsart) VALUES ('einzel') RETURNING id")
        ).scalar_one()
        verbindung.execute(
            text(
                "INSERT INTO benutzer (haushalt_id, anmeldename, passwort_hash, verwalter)"
                " VALUES (:h, 'erika', '$argon2id$attrappe', true)"
            ),
            {"h": haushalt_id},
        )
        verbindung.execute(
            text("UPDATE haushalt SET betriebsart = 'haushalt_gemeinsam' WHERE id = :h"),
            {"h": haushalt_id},
        )
        verbindung.execute(text("SET CONSTRAINTS ALL IMMEDIATE"))
        anzahl = verbindung.execute(
            text("SELECT count(*) FROM audit_log WHERE haushalt_id = :h"), {"h": haushalt_id}
        ).scalar_one()
        transaktion.rollback()
    assert anzahl == 0


@pytest.mark.parametrize(
    ("aktion", "felder", "regel"),
    [
        ("aendern", None, "ck_audit_log_felder_nur_bei_aenderung"),
        ("aendern", "{}", "ck_audit_log_felder_nur_bei_aenderung"),
        ("anlegen", "{name}", "ck_audit_log_felder_nur_bei_aenderung"),
        # Seit 0038 gibt es ``lesen``, aber nur mit dem Zugang eines Sprachmodells (M9c).
        ("lesen", None, "ck_audit_log_sprachmodell"),
    ],
)
def test_pruefungen(session: Session, aktion: str, felder: str | None, regel: str) -> None:
    haushalt_id = roh_haushalt(session)
    erika = person(session, haushalt_id)
    with pytest.raises(DBAPIError) as fehler:
        session.execute(
            text(
                "INSERT INTO audit_log"
                " (haushalt_id, benutzer_id, entitaet_typ, entitaet_id, aktion, felder)"
                " VALUES (:h, :b, 'akte', gen_random_uuid(), :a, CAST(:f AS text[]))"
            ),
            {"h": haushalt_id, "b": erika, "a": aktion, "f": felder},
        )
    assert constraint_name(fehler.value) == regel


def test_nur_bekannte_zugaenge(session: Session) -> None:
    """Nur die bekannten Arten des Zugangs; seit 0038 auch ``sprachmodell`` (M9c)."""
    haushalt_id = roh_haushalt(session)
    erika = person(session, haushalt_id)
    with pytest.raises(DBAPIError) as fehler:
        session.execute(
            text(
                "INSERT INTO audit_log"
                " (haushalt_id, benutzer_id, zugang, entitaet_typ, entitaet_id, aktion)"
                " VALUES (:h, :b, 'ki', 'akte', gen_random_uuid(), 'anlegen')"
            ),
            {"h": haushalt_id, "b": erika},
        )
    assert constraint_name(fehler.value) == "ck_audit_log_zugang"


def test_benutzer_gehoert_zum_haushalt(session: Session) -> None:
    erika = person(session, roh_haushalt(session))
    with pytest.raises(DBAPIError) as fehler:
        session.execute(
            text(
                "INSERT INTO audit_log"
                " (haushalt_id, benutzer_id, entitaet_typ, entitaet_id, aktion)"
                " VALUES (:h, :b, 'akte', gen_random_uuid(), 'anlegen')"
            ),
            {"h": roh_haushalt(session), "b": erika},
        )
    assert constraint_name(fehler.value) == "fk_audit_log_benutzer_id_benutzer"


# --- Trigger und Register ------------------------------------------------------------------------


def test_register_gleich_datenbank(owner_engine: Engine) -> None:
    """Jede angemeldete Tabelle hat ihren Trigger, mit Entität, Ausnahmen und Aktionen."""
    importlib.import_module("app.api")  # Module melden sich beim Import an.
    erwartet = {
        e.tabelle: (e.entitaet, frozenset(e.ohne), frozenset(e.aktionen))
        for e in REGISTER.tabellen()
    }
    zeilen = katalog(
        owner_engine,
        "SELECT c.relname, t.tgtype, t.tgargs FROM pg_trigger AS t"
        " JOIN pg_class AS c ON c.oid = t.tgrelid WHERE t.tgname = 'audit_log'",
    )
    tatsaechlich: dict[str, tuple[str, frozenset[str], frozenset[str]]] = {}
    for tabelle, tgtype, tgargs in zeilen:
        entitaet, *ohne = bytes(tgargs).decode().split("\x00")[:-1]
        aktionen = frozenset(a for a, bit in EREIGNIS_BITS.items() if tgtype & bit)
        tatsaechlich[tabelle] = (entitaet, frozenset(ohne), aktionen)
    assert tatsaechlich == erwartet


def test_trigger_feuern_immer_und_zurueckgestellt(owner_engine: Engine) -> None:
    zeilen = katalog(
        owner_engine,
        "SELECT c.relname, t.tgname, t.tgenabled, t.tgdeferrable, t.tginitdeferred"
        " FROM pg_trigger AS t JOIN pg_class AS c ON c.oid = t.tgrelid"
        " WHERE t.tgname IN ('audit_log', 'benutzer_ein_verwalter', 'akte_freigabe_pruefen')",
    )
    assert len(zeilen) == len(REGISTER.tabellen()) + 2
    assert {z.tgenabled for z in zeilen} == {"A"}
    assert {(z.tgdeferrable, z.tginitdeferred) for z in zeilen if z.tgname == "audit_log"} == {
        (True, True)
    }


# --- Rückweg -------------------------------------------------------------------------------------


def test_rueckweg(admin_url: URL) -> None:
    with neue_testdatenbank(admin_url) as datenbank:
        owner = erzeuge_engine(datenbank.owner_url)
        try:
            with owner.begin() as verbindung:
                command.downgrade(alembic_config(verbindung), "0018")
            assert katalog(owner, "SELECT to_regclass('public.audit_log') IS NULL") == [(True,)]
            assert katalog(owner, "SELECT count(*) FROM pg_proc WHERE proname = 'kern_audit'") == [
                (0,)
            ]
            assert katalog(
                owner,
                "SELECT DISTINCT tgenabled FROM pg_trigger"
                " WHERE tgname IN ('benutzer_ein_verwalter', 'akte_freigabe_pruefen')"
                " OR tgname = 'audit_log'",
            ) == [("O",)]
            migriere(datenbank.owner_url)
            assert katalog(owner, "SELECT version_num FROM alembic_version") == [(HEAD,)]
        finally:
            owner.dispose()


def test_rueckweg_bricht_ab_wenn_eintraege_existieren(admin_url: URL) -> None:
    with neue_testdatenbank(admin_url) as datenbank:
        app = erzeuge_engine(datenbank.app_url)
        owner = erzeuge_engine(datenbank.owner_url)
        try:
            with Session(app) as sitzung:
                haushalt_id = roh_haushalt(sitzung)
                person(sitzung, haushalt_id)
                sitzung.commit()
            assert katalog(owner, "SELECT count(*) FROM audit_log") == [(1,)]
            with pytest.raises(DBAPIError) as fehler, owner.begin() as verbindung:
                command.downgrade(alembic_config(verbindung), "0018")
            assert sqlstate(fehler.value) == "55000"
            assert katalog(owner, "SELECT version_num FROM alembic_version") == [(HEAD,)]
        finally:
            app.dispose()
            owner.dispose()
