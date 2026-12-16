# SPDX-License-Identifier: AGPL-3.0-or-later
"""Migration 0028: Titel einer Akte (Fachkonzept Kap. 4.5, 11.1; E-59).

Geprüft werden die Regeln der Spalten, die nur die Datenbank durchsetzt, der Verweis eines
Ereignisses auf einen Titel derselben Akte, die Rechte der Laufzeitrolle und der Rückweg. Alle
Daten sind erfunden.
"""

import uuid

import pytest
from alembic import command
from sqlalchemy import URL, Engine, text
from sqlalchemy.exc import DBAPIError
from sqlalchemy.orm import Session

from app.kern.db import erzeuge_engine
from app.kern.db.bootstrap import APP_ROLE
from app.module.verbindlichkeiten.domain import Nachweis, Titelart
from tests.datenbank import (
    HEAD,
    alembic_config,
    constraint_name,
    migriere,
    neue_testdatenbank,
    roh_haushalt,
    sqlstate,
)
from tests.migrations.test_0008_dokumente import RECHTE, katalog, roh_akte, roh_ereignis


def roh_titel(sitzung: Session, akte_id: uuid.UUID, **werte: object) -> uuid.UUID:
    """Titel roh einfügen; ohne Angaben ein vorliegender Vollstreckungsbescheid."""
    zeile: dict[str, object] = {
        "art": "vollstreckungsbescheid",
        "stelle": "Amtsgericht Beispielstadt",
        "aktenzeichen": "25-0000001-0-1",
        "nachweis": "liegt_vor",
        "land": None,
        "erlassen_am": None,
        **werte,
    }
    spalten = ", ".join(zeile)
    platzhalter = ", ".join(f":{name}" for name in zeile)
    return sitzung.execute(
        text(
            f"INSERT INTO titel (akte_id, {spalten})"  # noqa: S608 - Spaltennamen aus diesem Test
            f" VALUES (:a, {platzhalter}) RETURNING id"
        ),
        {"a": akte_id, **zeile},
    ).scalar_one()


def verweise(sitzung: Session, ereignis_id: uuid.UUID, titel_id: uuid.UUID | None) -> None:
    sitzung.execute(
        text("UPDATE ereignis SET titel_id = :t WHERE id = :e"), {"e": ereignis_id, "t": titel_id}
    )


@pytest.mark.parametrize(
    ("werte", "regel"),
    [
        ({"art": "mahnbescheid"}, "ck_titel_art"),
        ({"nachweis": "vermutet"}, "ck_titel_nachweis"),
        ({"stelle": ""}, "ck_titel_stelle"),
        ({"stelle": "Amtsgericht\nBeispielstadt"}, "ck_titel_stelle"),
        ({"stelle": "A" * 301}, "ck_titel_stelle"),
        ({"aktenzeichen": ""}, "ck_titel_aktenzeichen"),
        ({"aktenzeichen": "AZ\t1"}, "ck_titel_aktenzeichen"),
        ({"aktenzeichen": "A" * 301}, "ck_titel_aktenzeichen"),
        ({"land": "by"}, "ck_titel_land"),
        ({"land": "DE-BY"}, "ck_titel_land"),
        ({"land": ""}, "ck_titel_land"),
    ],
)
def test_regeln_des_titels(owner_engine: Engine, werte: dict[str, object], regel: str) -> None:
    with Session(owner_engine) as sitzung:
        akte_id = roh_akte(sitzung, roh_haushalt(sitzung))
        with pytest.raises(DBAPIError) as fehler:
            roh_titel(sitzung, akte_id, **werte)
        sitzung.rollback()
    assert sqlstate(fehler.value) == "23514"
    assert constraint_name(fehler.value) == regel


def test_alle_arten_und_nachweise_mit_laengsten_angaben(owner_engine: Engine) -> None:
    """Die Werte der Aufzählungen im Code sind genau die, die die Datenbank annimmt."""
    with Session(owner_engine) as sitzung:
        akte_id = roh_akte(sitzung, roh_haushalt(sitzung))
        zeile = "\N{GRINNING FACE}" * 300
        for art in Titelart:
            for nachweis in Nachweis:
                roh_titel(
                    sitzung,
                    akte_id,
                    art=art.value,
                    nachweis=nachweis.value,
                    stelle=zeile,
                    aktenzeichen=zeile,
                    land="BY",
                    erlassen_am="2025-02-03",
                )
        laufnummern = sitzung.execute(
            text("SELECT laufnummer FROM titel WHERE akte_id = :a ORDER BY laufnummer"),
            {"a": akte_id},
        ).scalars()
        assert len(set(laufnummern)) == len(Titelart) * len(Nachweis)
        sitzung.rollback()


def test_ereignis_verweist_nur_auf_titel_derselben_akte(owner_engine: Engine) -> None:
    """Zusammengesetzter Fremdschlüssel: Ein Ereignis nennt nie den Titel einer fremden Akte."""
    with Session(owner_engine) as sitzung:
        haushalt_id = roh_haushalt(sitzung)
        akte_id = roh_akte(sitzung, haushalt_id)
        andere = roh_akte(sitzung, haushalt_id)
        ereignis_id = roh_ereignis(sitzung, akte_id)
        verweise(sitzung, ereignis_id, roh_titel(sitzung, akte_id))
        fremd = roh_titel(sitzung, andere)
        with pytest.raises(DBAPIError) as fehler:
            verweise(sitzung, ereignis_id, fremd)
        sitzung.rollback()
    assert sqlstate(fehler.value) == "23503"
    assert constraint_name(fehler.value) == "fk_ereignis_akte_id_titel"


def test_titel_mit_verweis_wird_nicht_geloescht(owner_engine: Engine) -> None:
    with Session(owner_engine) as sitzung:
        akte_id = roh_akte(sitzung, roh_haushalt(sitzung))
        titel_id = roh_titel(sitzung, akte_id)
        verweise(sitzung, roh_ereignis(sitzung, akte_id), titel_id)
        with pytest.raises(DBAPIError) as fehler:
            sitzung.execute(text("DELETE FROM titel WHERE id = :t"), {"t": titel_id})
        sitzung.rollback()
    assert sqlstate(fehler.value) == "23503"
    assert constraint_name(fehler.value) == "fk_ereignis_akte_id_titel"


def test_mit_der_akte_verschwinden_ihre_titel(owner_engine: Engine) -> None:
    with Session(owner_engine) as sitzung:
        akte_id = roh_akte(sitzung, roh_haushalt(sitzung))
        roh_titel(sitzung, akte_id)
        roh_titel(sitzung, akte_id, art="urteil", nachweis="behauptet")
        sitzung.execute(text("DELETE FROM akte WHERE id = :a"), {"a": akte_id})
        assert sitzung.execute(text("SELECT count(*) FROM titel")).scalar_one() == 0
        sitzung.rollback()


def test_rechte_der_laufzeitrolle(owner_engine: Engine) -> None:
    """Ein Titel wird angelegt, in seinen Angaben geändert und gelöscht (E-59)."""
    erlaubt = {"SELECT", "INSERT", "DELETE"}
    for recht in RECHTE:
        zeilen = katalog(
            owner_engine,
            "SELECT has_table_privilege(:rolle, 'public.titel', :recht)",
            rolle=APP_ROLE,
            recht=recht,
        )
        assert zeilen == [(recht in erlaubt,)], recht
    spalten = katalog(
        owner_engine,
        "SELECT attname FROM pg_attribute WHERE attrelid = 'public.titel'::regclass"
        " AND attnum > 0 AND NOT attisdropped"
        " AND has_column_privilege(:rolle, attrelid, attnum, 'UPDATE') ORDER BY attname",
        rolle=APP_ROLE,
    )
    assert spalten == [
        ("aktenzeichen",),
        ("art",),
        ("erlassen_am",),
        ("land",),
        ("nachweis",),
        ("stelle",),
    ]
    assert katalog(
        owner_engine,
        "SELECT has_column_privilege(:rolle, 'public.ereignis', 'titel_id', 'INSERT')",
        rolle=APP_ROLE,
    ) == [(True,)]


def test_rueckweg_ohne_titel(admin_url: URL) -> None:
    with neue_testdatenbank(admin_url) as datenbank:
        owner = erzeuge_engine(datenbank.owner_url)
        try:
            with Session(owner) as sitzung:
                roh_ereignis(sitzung, roh_akte(sitzung, roh_haushalt(sitzung)))
                sitzung.commit()
            with owner.begin() as verbindung:
                command.downgrade(alembic_config(verbindung), "0027")
            assert katalog(
                owner,
                "SELECT count(*) FROM information_schema.columns"
                " WHERE table_name = 'ereignis' AND column_name = 'titel_id'"
                " OR table_name = 'titel'",
            ) == [(0,)]
            assert katalog(owner, "SELECT count(*) FROM ereignis") == [(1,)]
            migriere(datenbank.owner_url)
            assert katalog(owner, "SELECT version_num FROM alembic_version") == [(HEAD,)]
        finally:
            owner.dispose()


def test_rueckweg_bricht_ab_wenn_es_titel_gibt(admin_url: URL) -> None:
    with neue_testdatenbank(admin_url) as datenbank:
        owner = erzeuge_engine(datenbank.owner_url)
        try:
            with Session(owner) as sitzung:
                roh_titel(sitzung, roh_akte(sitzung, roh_haushalt(sitzung)))
                sitzung.commit()
            with pytest.raises(DBAPIError) as fehler, owner.begin() as verbindung:
                command.downgrade(alembic_config(verbindung), "0027")
            assert sqlstate(fehler.value) == "55000"
            assert katalog(owner, "SELECT version_num FROM alembic_version") == [(HEAD,)]
            assert katalog(owner, "SELECT count(*) FROM titel") == [(1,)]
        finally:
            owner.dispose()
