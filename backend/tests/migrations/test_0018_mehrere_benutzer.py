# SPDX-License-Identifier: AGPL-3.0-or-later
"""Migration 0018: Grundgerüst für mehrere Benutzer je Haushalt (Fachkonzept 4.5, E-53, E-54).

Geprüft werden Rechte der Laufzeitrolle, der Verwalter-Trigger, die Regeln der Freigaben,
die Zuordnung bestehender Daten und der Rückweg. Alle Daten sind erfunden.
"""

import uuid
from collections.abc import Iterator
from typing import Any

import pytest
from alembic import command
from sqlalchemy import URL, Engine, text
from sqlalchemy.exc import DBAPIError
from sqlalchemy.orm import Session

from app.kern.audit import BENUTZER_EINSTELLUNG, handle_als
from app.kern.db import erzeuge_engine
from app.kern.db.bootstrap import APP_ROLE
from tests.datenbank import (
    HEAD,
    Sitzungsdatenbank,
    alembic_config,
    constraint_name,
    leere_audit_log,
    migriere,
    neue_testdatenbank,
    person,
    pruefe_aufgeschobene,
    roh_haushalt,
    sqlstate,
)

RECHTE = ("SELECT", "INSERT", "UPDATE", "DELETE", "TRUNCATE", "REFERENCES", "TRIGGER")
HASH = "$argon2id$attrappe"


def katalog(engine: Engine, sql: str, **parameter: object) -> list[Any]:
    with engine.connect() as verbindung:
        return list(verbindung.execute(text(sql), parameter).all())


def roh_benutzer(
    sitzung: Session, haushalt_id: uuid.UUID, name: str, *, verwalter: bool
) -> uuid.UUID:
    """Benutzer anlegen; der erste der Transaktion wird Handelnder fürs Audit-Log (0019)."""
    benutzer_id = sitzung.execute(
        text(
            "INSERT INTO benutzer (haushalt_id, anmeldename, passwort_hash, verwalter)"
            " VALUES (:h, :n, :p, :v) RETURNING id"
        ),
        {"h": haushalt_id, "n": name, "p": HASH, "v": verwalter},
    ).scalar_one()
    handelnder = sitzung.execute(
        text("SELECT current_setting(:e, true)"), {"e": BENUTZER_EINSTELLUNG}
    ).scalar_one()
    if not handelnder:
        handle_als(sitzung, benutzer_id)
    return benutzer_id


def roh_akte(sitzung: Session, haushalt_id: uuid.UUID, eigentuemer_id: uuid.UUID) -> uuid.UUID:
    glaeubiger_id = sitzung.execute(
        text(
            "INSERT INTO glaeubiger (haushalt_id, angelegt_von, name)"
            " VALUES (:h, :b, 'Muster GmbH') RETURNING id"
        ),
        {"h": haushalt_id, "b": eigentuemer_id},
    ).scalar_one()
    return sitzung.execute(
        text(
            "INSERT INTO akte (haushalt_id, eigentuemer_id, glaeubiger_id)"
            " VALUES (:h, :b, :g) RETURNING id"
        ),
        {"h": haushalt_id, "b": eigentuemer_id, "g": glaeubiger_id},
    ).scalar_one()


def freigeben(sitzung: Session, akte_id: uuid.UUID, benutzer_id: uuid.UUID, stufe: str) -> None:
    sitzung.execute(
        text("INSERT INTO akte_freigabe (akte_id, benutzer_id, stufe) VALUES (:a, :b, :s)"),
        {"a": akte_id, "b": benutzer_id, "s": stufe},
    )


# --- Rechte --------------------------------------------------------------------------------------


def test_rechte_an_freigaben(owner_engine: Engine) -> None:
    """Freigaben lesen, anlegen, ändern und zurücknehmen (E-54); kein TRUNCATE, kein TRIGGER."""
    erlaubt = {"SELECT", "INSERT", "DELETE"}
    for recht in RECHTE:
        zeilen = katalog(
            owner_engine,
            "SELECT has_table_privilege(:rolle, 'public.akte_freigabe', :recht)",
            rolle=APP_ROLE,
            recht=recht,
        )
        assert zeilen == [(recht in erlaubt,)], recht


@pytest.mark.parametrize(
    ("tabelle", "spalten"),
    [
        ("akte_freigabe", [("stufe",)]),
        # Eigentümer wechseln erst mit der Übertragung (M9a, PR 5); bis dahin bleibt er fest.
        ("akte", None),
        ("glaeubiger", None),
        ("import_lauf", [("abgeschlossen_am",)]),
    ],
)
def test_aendern_nur_einzelner_spalten(
    owner_engine: Engine, tabelle: str, spalten: list[tuple[str]] | None
) -> None:
    zeilen = katalog(
        owner_engine,
        "SELECT attname FROM pg_attribute WHERE attrelid = CAST(:tabelle AS regclass)"
        " AND attnum > 0 AND NOT attisdropped"
        " AND has_column_privilege(:rolle, attrelid, attnum, 'UPDATE') ORDER BY attname",
        tabelle=f"public.{tabelle}",
        rolle=APP_ROLE,
    )
    if spalten is None:
        # Ganze Tabelle änderbar wie bisher (Migrationen 0003): die neuen Spalten auch.
        neue = {"akte": "eigentuemer_id", "glaeubiger": "angelegt_von"}[tabelle]
        assert (neue,) in zeilen
    else:
        assert zeilen == spalten


# --- Verwalter (E-53) ----------------------------------------------------------------------------


def test_erste_person_ohne_verwalter_scheitert(session: Session) -> None:
    roh_benutzer(session, roh_haushalt(session), "erika", verwalter=False)
    with pytest.raises(DBAPIError) as fehler:
        pruefe_aufgeschobene(session)
    assert constraint_name(fehler.value) == "benutzer_ein_verwalter"


def test_weitere_person_ohne_verwalterrolle(session: Session) -> None:
    haushalt_id = roh_haushalt(session)
    roh_benutzer(session, haushalt_id, "erika", verwalter=True)
    roh_benutzer(session, haushalt_id, "max", verwalter=False)
    pruefe_aufgeschobene(session)


def test_letzter_verwalter_gibt_die_rolle_nicht_ab(session: Session) -> None:
    haushalt_id = roh_haushalt(session)
    erika = roh_benutzer(session, haushalt_id, "erika", verwalter=True)
    roh_benutzer(session, haushalt_id, "max", verwalter=False)
    pruefe_aufgeschobene(session)
    session.execute(text("UPDATE benutzer SET verwalter = false WHERE id = :b"), {"b": erika})
    with pytest.raises(DBAPIError) as fehler:
        pruefe_aufgeschobene(session)
    assert constraint_name(fehler.value) == "benutzer_ein_verwalter"


def test_letzter_verwalter_wird_nicht_deaktiviert(session: Session) -> None:
    haushalt_id = roh_haushalt(session)
    erika = roh_benutzer(session, haushalt_id, "erika", verwalter=True)
    roh_benutzer(session, haushalt_id, "max", verwalter=False)
    pruefe_aufgeschobene(session)
    session.execute(text("UPDATE benutzer SET deaktiviert_am = now() WHERE id = :b"), {"b": erika})
    with pytest.raises(DBAPIError) as fehler:
        pruefe_aufgeschobene(session)
    assert constraint_name(fehler.value) == "benutzer_ein_verwalter"


def test_rolle_wechselt_in_einer_transaktion(session: Session) -> None:
    """Geprüft wird am Ende der Transaktion; dazwischen darf kurz niemand Verwalter sein."""
    haushalt_id = roh_haushalt(session)
    erika = roh_benutzer(session, haushalt_id, "erika", verwalter=True)
    max_ = roh_benutzer(session, haushalt_id, "max", verwalter=False)
    pruefe_aufgeschobene(session)
    session.execute(text("UPDATE benutzer SET verwalter = false WHERE id = :b"), {"b": erika})
    session.execute(text("UPDATE benutzer SET verwalter = true WHERE id = :b"), {"b": max_})
    pruefe_aufgeschobene(session)


def test_verwalter_je_haushalt(session: Session) -> None:
    """Der Verwalter eines anderen Haushalts zählt nicht."""
    roh_benutzer(session, roh_haushalt(session), "erika", verwalter=True)
    roh_benutzer(session, roh_haushalt(session), "max", verwalter=False)
    with pytest.raises(DBAPIError) as fehler:
        pruefe_aufgeschobene(session)
    assert constraint_name(fehler.value) == "benutzer_ein_verwalter"


# --- Eigentümer und Freigaben (E-54) -------------------------------------------------------------


def test_eigentuemer_aus_anderem_haushalt(session: Session) -> None:
    haushalt_id = roh_haushalt(session)
    fremd = person(session, roh_haushalt(session))
    with pytest.raises(DBAPIError) as fehler:
        roh_akte(session, haushalt_id, fremd)
    assert constraint_name(fehler.value) == "fk_glaeubiger_angelegt_von_benutzer"


@pytest.mark.parametrize("stufe", ["lesen", "bearbeiten"])
def test_freigabe(session: Session, stufe: str) -> None:
    haushalt_id = roh_haushalt(session)
    erika = roh_benutzer(session, haushalt_id, "erika", verwalter=True)
    max_ = roh_benutzer(session, haushalt_id, "max", verwalter=False)
    akte_id = roh_akte(session, haushalt_id, erika)
    freigeben(session, akte_id, max_, stufe)
    session.execute(
        text("UPDATE akte_freigabe SET stufe = 'lesen' WHERE akte_id = :a"), {"a": akte_id}
    )
    session.execute(text("DELETE FROM akte_freigabe WHERE akte_id = :a"), {"a": akte_id})
    pruefe_aufgeschobene(session)


def test_unbekannte_stufe(session: Session) -> None:
    haushalt_id = roh_haushalt(session)
    erika = roh_benutzer(session, haushalt_id, "erika", verwalter=True)
    max_ = roh_benutzer(session, haushalt_id, "max", verwalter=False)
    akte_id = roh_akte(session, haushalt_id, erika)
    with pytest.raises(DBAPIError) as fehler:
        freigeben(session, akte_id, max_, "verwalten")
    assert constraint_name(fehler.value) == "ck_akte_freigabe_stufe"


def test_keine_freigabe_an_den_eigentuemer(session: Session) -> None:
    haushalt_id = roh_haushalt(session)
    erika = roh_benutzer(session, haushalt_id, "erika", verwalter=True)
    akte_id = roh_akte(session, haushalt_id, erika)
    with pytest.raises(DBAPIError) as fehler:
        freigeben(session, akte_id, erika, "lesen")
    assert constraint_name(fehler.value) == "akte_freigabe_nicht_eigentuemer"


def test_keine_freigabe_in_einen_anderen_haushalt(session: Session) -> None:
    haushalt_id = roh_haushalt(session)
    erika = roh_benutzer(session, haushalt_id, "erika", verwalter=True)
    fremd = person(session, roh_haushalt(session))
    akte_id = roh_akte(session, haushalt_id, erika)
    with pytest.raises(DBAPIError) as fehler:
        freigeben(session, akte_id, fremd, "lesen")
    assert constraint_name(fehler.value) == "akte_freigabe_haushalt"


def test_eine_freigabe_je_akte_und_benutzer(session: Session) -> None:
    haushalt_id = roh_haushalt(session)
    erika = roh_benutzer(session, haushalt_id, "erika", verwalter=True)
    max_ = roh_benutzer(session, haushalt_id, "max", verwalter=False)
    akte_id = roh_akte(session, haushalt_id, erika)
    freigeben(session, akte_id, max_, "lesen")
    with pytest.raises(DBAPIError) as fehler:
        freigeben(session, akte_id, max_, "bearbeiten")
    assert constraint_name(fehler.value) == "pk_akte_freigabe"


def test_freigabe_fuer_unbekannte_akte(session: Session) -> None:
    max_ = person(session, roh_haushalt(session))
    with pytest.raises(DBAPIError) as fehler:
        freigeben(session, uuid.uuid4(), max_, "lesen")
    assert constraint_name(fehler.value) == "fk_akte_freigabe_akte_id_akte"


# --- Bestehende Daten und Rückweg ----------------------------------------------------------------


@pytest.fixture
def datenbank_0017(admin_url: URL) -> Iterator[Sitzungsdatenbank]:
    with neue_testdatenbank(admin_url, migrieren=False) as datenbank:
        migriere(datenbank.owner_url, "0017")
        yield datenbank


def alt_anlegen(sitzung: Session, *, mit_benutzer: bool) -> uuid.UUID:
    """Haushalt mit Gläubiger, Akte und Import im Stand von 0017; liefert den Haushalt."""
    haushalt_id = roh_haushalt(sitzung)
    if mit_benutzer:
        sitzung.execute(
            text(
                "INSERT INTO benutzer (haushalt_id, anmeldename, passwort_hash)"
                " VALUES (:h, 'erika', :p)"
            ),
            {"h": haushalt_id, "p": HASH},
        )
    glaeubiger_id = sitzung.execute(
        text("INSERT INTO glaeubiger (haushalt_id, name) VALUES (:h, 'Muster GmbH') RETURNING id"),
        {"h": haushalt_id},
    ).scalar_one()
    sitzung.execute(
        text("INSERT INTO akte (haushalt_id, glaeubiger_id) VALUES (:h, :g)"),
        {"h": haushalt_id, "g": glaeubiger_id},
    )
    sitzung.execute(
        text(
            "INSERT INTO import_lauf (haushalt_id, format, wertstellung_aus, umsaetze_gelesen)"
            " VALUES (:h, 'camt053', 'buchungstag', 1)"
        ),
        {"h": haushalt_id},
    )
    return haushalt_id


def test_bestehende_daten_bekommt_der_einzige_benutzer(datenbank_0017: Sitzungsdatenbank) -> None:
    app = erzeuge_engine(datenbank_0017.app_url)
    owner = erzeuge_engine(datenbank_0017.owner_url)
    try:
        with Session(app) as sitzung:
            erster = alt_anlegen(sitzung, mit_benutzer=True)
            zweiter = alt_anlegen(sitzung, mit_benutzer=True)
            sitzung.commit()
        migriere(datenbank_0017.owner_url)
        for haushalt_id in (erster, zweiter):
            zeilen = katalog(
                owner,
                "SELECT b.verwalter, b.deaktiviert_am IS NULL,"
                " (SELECT count(*) FROM akte WHERE eigentuemer_id = b.id),"
                " (SELECT count(*) FROM glaeubiger WHERE angelegt_von = b.id),"
                " (SELECT count(*) FROM import_lauf WHERE benutzer_id = b.id)"
                " FROM benutzer AS b WHERE b.haushalt_id = :h",
                h=haushalt_id,
            )
            assert zeilen == [(True, True, 1, 1, 1)]
    finally:
        app.dispose()
        owner.dispose()


def test_daten_ohne_benutzer_brechen_ab(datenbank_0017: Sitzungsdatenbank) -> None:
    app = erzeuge_engine(datenbank_0017.app_url)
    owner = erzeuge_engine(datenbank_0017.owner_url)
    try:
        with Session(app) as sitzung:
            alt_anlegen(sitzung, mit_benutzer=False)
            sitzung.commit()
        with pytest.raises(DBAPIError), owner.begin() as verbindung:
            command.upgrade(alembic_config(verbindung), "0018")
        assert katalog(owner, "SELECT version_num FROM alembic_version") == [("0017",)]
    finally:
        app.dispose()
        owner.dispose()


@pytest.fixture
def frische_datenbank(admin_url: URL) -> Iterator[Sitzungsdatenbank]:
    with neue_testdatenbank(admin_url) as datenbank:
        yield datenbank


def test_rueckweg(frische_datenbank: Sitzungsdatenbank) -> None:
    app = erzeuge_engine(frische_datenbank.app_url)
    owner = erzeuge_engine(frische_datenbank.owner_url)
    try:
        with Session(app) as sitzung:
            haushalt_id = roh_haushalt(sitzung)
            erika = roh_benutzer(sitzung, haushalt_id, "erika", verwalter=True)
            roh_akte(sitzung, haushalt_id, erika)
            sitzung.commit()
        leere_audit_log(owner)
        with owner.begin() as verbindung:
            command.downgrade(alembic_config(verbindung), "0017")
        assert katalog(owner, "SELECT to_regclass('public.akte_freigabe') IS NULL") == [(True,)]
        spalten = katalog(
            owner,
            "SELECT attrelid::regclass::text, attname FROM pg_attribute"
            " WHERE attname IN ('verwalter', 'deaktiviert_am', 'eigentuemer_id', 'angelegt_von',"
            " 'benutzer_id') AND NOT attisdropped AND attnum > 0"
            " AND attrelid IN ('public.benutzer'::regclass, 'public.akte'::regclass,"
            " 'public.glaeubiger'::regclass, 'public.import_lauf'::regclass)",
        )
        assert spalten == []
        migriere(frische_datenbank.owner_url)
        assert katalog(owner, "SELECT version_num FROM alembic_version") == [(HEAD,)]
        assert katalog(owner, "SELECT count(*) FROM akte WHERE eigentuemer_id IS NOT NULL") == [
            (1,)
        ]
    finally:
        app.dispose()
        owner.dispose()


@pytest.mark.parametrize("fall", ["freigabe", "zwei_benutzer", "deaktiviert"])
def test_rueckweg_bricht_ab(frische_datenbank: Sitzungsdatenbank, fall: str) -> None:
    """Der Rückweg verwirft weder Freigaben noch Benutzer still."""
    app = erzeuge_engine(frische_datenbank.app_url)
    owner = erzeuge_engine(frische_datenbank.owner_url)
    try:
        with Session(app) as sitzung:
            haushalt_id = roh_haushalt(sitzung)
            erika = roh_benutzer(sitzung, haushalt_id, "erika", verwalter=True)
            if fall == "deaktiviert":
                anderer = roh_haushalt(sitzung)
                roh_benutzer(sitzung, anderer, "max", verwalter=True)
                sitzung.execute(
                    text("UPDATE benutzer SET deaktiviert_am = now() WHERE haushalt_id = :h"),
                    {"h": anderer},
                )
            else:
                max_ = roh_benutzer(sitzung, haushalt_id, "max", verwalter=False)
                if fall == "freigabe":
                    freigeben(sitzung, roh_akte(sitzung, haushalt_id, erika), max_, "lesen")
            sitzung.commit()
        leere_audit_log(owner)
        with pytest.raises(DBAPIError) as fehler, owner.begin() as verbindung:
            command.downgrade(alembic_config(verbindung), "0017")
        assert sqlstate(fehler.value) == "55000"
        assert katalog(owner, "SELECT version_num FROM alembic_version") == [(HEAD,)]
    finally:
        app.dispose()
        owner.dispose()
