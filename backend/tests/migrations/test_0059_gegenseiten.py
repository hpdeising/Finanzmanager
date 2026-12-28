# SPDX-License-Identifier: AGPL-3.0-or-later
"""Migration 0059: eigene Konten, die nur als Gegenseite vorkommen (Fachkonzept Kap. 4.5, 5.10;
E-80). Geprüft werden Regeln, Rechte der Laufzeitrolle, der Bestand und der Rückweg. Alle Daten sind
erfunden.
"""

import uuid
from collections.abc import Iterator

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
    person,
    roh_haushalt,
    sqlstate,
)
from tests.migrations.test_0008_dokumente import RECHTE, katalog
from tests.migrations.test_0043_konten import TEXT, bankkonto, einfuegen, umsatz


@pytest.fixture
def sitzung(owner_engine: Engine) -> Iterator[Session]:
    with Session(owner_engine) as sitzung:
        yield sitzung
        sitzung.rollback()


@pytest.fixture
def haushalt(sitzung: Session) -> uuid.UUID:
    return roh_haushalt(sitzung)


def gegenseite(
    sitzung: Session, haushalt: uuid.UUID, eigentuemer: uuid.UUID, **werte: object
) -> uuid.UUID:
    grund: dict[str, object] = {
        "haushalt_id": haushalt,
        "eigentuemer_id": eigentuemer,
        "kennung": TEXT,
        "text": TEXT,
        "schluesselversion": 1,
        "antwort": "umschichtung",
    }
    return einfuegen(sitzung, "gegenseite", grund | werte)


@pytest.mark.parametrize(
    ("werte", "regel"),
    [
        ({"antwort": "vielleicht"}, "ck_gegenseite_antwort"),
        ({"antwort": "konto"}, "ck_gegenseite_bankkonto"),
        ({"konto_neu": True}, "ck_gegenseite_konto_neu"),
        ({"schluesselversion": 0}, "ck_gegenseite_schluesselversion"),
    ],
)
def test_regeln_einer_antwort(
    sitzung: Session, haushalt: uuid.UUID, werte: dict[str, object], regel: str
) -> None:
    wer = person(sitzung, haushalt)
    gegenseite(sitzung, haushalt, wer)
    with pytest.raises(DBAPIError) as fehler:
        gegenseite(sitzung, haushalt, wer, **werte)
    assert constraint_name(fehler.value) == regel


def test_ziel_gehoert_derselben_person(sitzung: Session, haushalt: uuid.UUID) -> None:
    wer = person(sitzung, haushalt)
    eigenes = bankkonto(sitzung, haushalt, eigentuemer_id=wer)
    gegenseite(sitzung, haushalt, wer, antwort="konto", bankkonto_id=eigenes, konto_neu=True)
    andere = einfuegen(
        sitzung,
        "benutzer",
        {
            "haushalt_id": haushalt,
            "anmeldename": "jonas",
            "passwort_hash": "$argon2id$attrappe",
            "verwalter": False,
        },
    )
    fremdes = bankkonto(sitzung, haushalt, eigentuemer_id=andere)
    with pytest.raises(DBAPIError) as fehler:
        gegenseite(sitzung, haushalt, wer, antwort="konto", bankkonto_id=fremdes)
    assert constraint_name(fehler.value) == "fk_gegenseite_bankkonto_id_bankkonto"


def test_nur_ein_name_von_hand(sitzung: Session, haushalt: uuid.UUID) -> None:
    werte: dict[str, object] = {
        "haushalt_id": haushalt,
        "eigentuemer_id": person(sitzung, haushalt),
        "name": TEXT,
        "schluesselversion": 1,
        "herkunft": "auszug",
    }
    for herkunft in ("auszug", "auszug", "hand"):
        einfuegen(sitzung, "eigener_name", werte | {"herkunft": herkunft})
    with pytest.raises(DBAPIError) as fehler:
        einfuegen(sitzung, "eigener_name", werte | {"herkunft": "hand"})
    assert constraint_name(fehler.value) == "uq_eigener_name_von_hand"


def test_umsatz_und_was_er_vorher_hatte(sitzung: Session, haushalt: uuid.UUID) -> None:
    wer = person(sitzung, haushalt)
    konto = bankkonto(sitzung, haushalt, eigentuemer_id=wer)
    nummer = umsatz(sitzung, haushalt, konto)
    for werte in ({}, {"buchung_id": uuid.uuid4()}, {"kategorie_id": uuid.uuid4()}):
        with pytest.raises(DBAPIError) as fehler, sitzung.begin_nested():
            einfuegen(sitzung, "gegenseite_vorher", dict[str, object](umsatz_id=nummer) | werte)
        assert constraint_name(fehler.value) == "ck_gegenseite_vorher_art"
    with pytest.raises(DBAPIError) as fehler, sitzung.begin_nested():
        umsatz(sitzung, haushalt, konto, war_umgeschichtet=True)
    assert constraint_name(fehler.value) == "ck_umsatz_war_umgeschichtet"
    andere = roh_haushalt(sitzung)
    fremde = gegenseite(sitzung, andere, person(sitzung, andere))
    with pytest.raises(DBAPIError) as fehler, sitzung.begin_nested():
        umsatz(sitzung, haushalt, konto, gegenseite_id=fremde)
    assert constraint_name(fehler.value) in {
        "fk_umsatz_gegenseite_id_gegenseite",
        "ck_umsatz_gegenseite",
    }


def test_nur_ein_leeres_konto_laesst_sich_loeschen(sitzung: Session, haushalt: uuid.UUID) -> None:
    def loesche(konto: uuid.UUID) -> None:
        sitzung.execute(text("DELETE FROM bankkonto WHERE id = :id"), {"id": konto})

    loesche(bankkonto(sitzung, haushalt))
    mit_stand = bankkonto(sitzung, haushalt)
    sitzung.execute(
        text("UPDATE bankkonto SET bekannter_stand = 0, bekannt_am = anfang_am WHERE id = :id"),
        {"id": mit_stand},
    )
    with pytest.raises(DBAPIError) as fehler, sitzung.begin_nested():
        loesche(mit_stand)
    assert sqlstate(fehler.value) == "23001"
    mit_umsatz = bankkonto(sitzung, haushalt)
    umsatz(sitzung, haushalt, mit_umsatz)
    with pytest.raises(DBAPIError) as fehler, sitzung.begin_nested():
        loesche(mit_umsatz)
    assert sqlstate(fehler.value) == "23503"


@pytest.mark.parametrize(
    ("tabelle", "aenderbar"),
    [
        ("gegenseite", "kennung schluesselversion text"),
        ("gegenseite_vorher", "umsatz_id"),
        ("eigener_name", "name schluesselversion"),
    ],
)
def test_rechte_der_laufzeitrolle(owner_engine: Engine, tabelle: str, aenderbar: str) -> None:
    werte = {"rolle": APP_ROLE, "tabelle": f"public.{tabelle}"}
    erlaubt = {
        recht
        for recht in RECHTE
        if katalog(
            owner_engine,
            "SELECT has_table_privilege(:rolle, :tabelle, :recht)",
            **werte,
            recht=recht,
        )
        == [(True,)]
    }
    assert erlaubt == {"SELECT", "INSERT", "DELETE"}
    spalten = katalog(
        owner_engine,
        "SELECT attname FROM pg_attribute WHERE attrelid = CAST(:tabelle AS regclass)"
        " AND attnum > 0 AND NOT attisdropped"
        " AND has_column_privilege(:rolle, attrelid, attnum, 'UPDATE') ORDER BY attname",
        **werte,
    )
    assert [spalte for (spalte,) in spalten] == aenderbar.split()


# --- Bestand und Rückweg ------------------------------------------------------------------------


def _rueckweg(owner: Engine) -> None:
    with owner.begin() as verbindung:
        command.downgrade(alembic_config(verbindung), "0058")


def test_bestand_bleibt_und_rueckweg_nur_ohne_eingeordnete(admin_url: URL) -> None:
    with neue_testdatenbank(admin_url) as datenbank:
        owner = erzeuge_engine(datenbank.owner_url)
        try:
            _rueckweg(owner)
            with Session(owner) as sitzung:
                haushalt = roh_haushalt(sitzung)
                wer = person(sitzung, haushalt)
                konto = bankkonto(sitzung, haushalt, eigentuemer_id=wer)
                umsatz(sitzung, haushalt, konto)
                sitzung.commit()
            spalten = "SELECT id, bankkonto_id, buchungstag, betrag, stand FROM umsatz ORDER BY id"
            rechte = (
                "SELECT has_table_privilege(:rolle, 'public.bankkonto', 'DELETE'),"
                " has_table_privilege(:rolle, 'public.konto_merkmal', 'DELETE')"
            )
            vorher = katalog(owner, spalten)
            assert katalog(owner, rechte, rolle=APP_ROLE) == [(False, False)]
            migriere(datenbank.owner_url)
            assert katalog(owner, spalten) == vorher
            assert katalog(owner, "SELECT gegenseite_id, war_umgeschichtet FROM umsatz") == [
                (None, False)
            ]
            with Session(owner) as sitzung:
                antwort = gegenseite(sitzung, haushalt, wer)
                sitzung.commit()
            _rueckweg(owner)  # Eine Antwort ohne Umsätze hindert nicht.
            assert katalog(owner, spalten) == vorher
            assert katalog(owner, rechte, rolle=APP_ROLE) == [(False, False)]
            migriere(datenbank.owner_url)
            with Session(owner) as sitzung:
                antwort = gegenseite(sitzung, haushalt, wer)
                # Ohne Buchungen im Kern: Nur diese eine Verknüpfung zählt für den Rückweg.
                sitzung.execute(text("ALTER TABLE umsatz DROP CONSTRAINT ck_umsatz_gegenseite"))
                sitzung.execute(text("UPDATE umsatz SET gegenseite_id = :id"), {"id": antwort})
                sitzung.commit()
            with pytest.raises(DBAPIError) as fehler:
                _rueckweg(owner)
            assert sqlstate(fehler.value) == "55000"
            assert katalog(owner, "SELECT version_num FROM alembic_version") == [(HEAD,)]
        finally:
            owner.dispose()
