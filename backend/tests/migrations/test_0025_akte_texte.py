# SPDX-License-Identifier: AGPL-3.0-or-later
"""Migration 0025: Tag der Eröffnung und verschlüsselte Texte an der Akte (Fachkonzept Kap.
4.3, 4.5, 11.1; E-57, E-62, E-63).

Geprüft werden der Tag der Eröffnung bestehender und neuer Akten, die Regeln der Spalten, die
nur die Datenbank durchsetzt, und der Rückweg. Alle Daten sind erfunden.
"""

import uuid
from datetime import date

import pytest
from alembic import command
from sqlalchemy import URL, Engine, text
from sqlalchemy.exc import DBAPIError
from sqlalchemy.orm import Session

from app.kern.db import erzeuge_engine
from tests.datenbank import (
    HEAD,
    alembic_config,
    constraint_name,
    migriere,
    neue_testdatenbank,
    roh_haushalt,
    sqlstate,
)
from tests.migrations.test_0008_dokumente import katalog, roh_akte

CHIFFRAT = bytes(29)  # kürzestes Chiffrat: ein Byte Text, Nonce und Tag


def setze(sitzung: Session, akte_id: uuid.UUID, **werte: object) -> None:
    spalten = ", ".join(f"{name} = :{name}" for name in werte)
    sitzung.execute(text(f"UPDATE akte SET {spalten} WHERE id = :id"), {"id": akte_id, **werte})  # noqa: S608 - Spaltennamen aus diesem Test


@pytest.mark.parametrize(
    ("angelegt_am", "eroeffnet_am"),
    [
        # 22:30 UTC ist im Sommer 00:30 in der Zeitzone der Installation.
        ("2026-03-31 22:30:00+00", date(2026, 4, 1)),
        ("2026-03-31 21:30:00+00", date(2026, 3, 31)),
        # Im Winter eine Stunde Abstand.
        ("2025-12-31 23:30:00+00", date(2026, 1, 1)),
    ],
)
def test_bestehende_akten_bekommen_den_tag_der_anlage(
    admin_url: URL, angelegt_am: str, eroeffnet_am: date
) -> None:
    with neue_testdatenbank(admin_url) as datenbank:
        owner = erzeuge_engine(datenbank.owner_url)
        try:
            with owner.begin() as verbindung:
                command.downgrade(alembic_config(verbindung), "0024")
            with Session(owner) as sitzung:
                akte_id = roh_akte(sitzung, roh_haushalt(sitzung))
                setze(sitzung, akte_id, angelegt_am=angelegt_am)
                sitzung.commit()
            migriere(datenbank.owner_url)
            assert katalog(owner, "SELECT eroeffnet_am FROM akte WHERE id = :a", a=akte_id) == [
                (eroeffnet_am,)
            ]
        finally:
            owner.dispose()


def test_neue_akte_bekommt_den_tag_der_anlage(owner_engine: Engine) -> None:
    with Session(owner_engine) as sitzung:
        akte_id = roh_akte(sitzung, roh_haushalt(sitzung))
        gleich = sitzung.execute(
            text(
                "SELECT eroeffnet_am = (angelegt_am AT TIME ZONE 'Europe/Berlin')::date"
                " FROM akte WHERE id = :a"
            ),
            {"a": akte_id},
        ).scalar_one()
        sitzung.rollback()
    assert gleich is True


@pytest.mark.parametrize(
    ("werte", "regel"),
    [
        ({"notiz": CHIFFRAT}, "ck_akte_texte_version"),
        ({"schluesselversion": 1}, "ck_akte_texte_version"),
        ({"notiz": CHIFFRAT, "schluesselversion": 0}, "ck_akte_schluesselversion"),
        ({"rechtsgrund": bytes(28), "schluesselversion": 1}, "ck_akte_rechtsgrund_laenge"),
        ({"rechtsgrund": bytes(4_029), "schluesselversion": 1}, "ck_akte_rechtsgrund_laenge"),
        ({"notiz": bytes(80_029), "schluesselversion": 1}, "ck_akte_notiz_laenge"),
        ({"einschaetzung": bytes(80_029), "schluesselversion": 1}, "ck_akte_einschaetzung_laenge"),
    ],
)
def test_regeln_der_spalten(owner_engine: Engine, werte: dict[str, object], regel: str) -> None:
    with Session(owner_engine) as sitzung:
        akte_id = roh_akte(sitzung, roh_haushalt(sitzung))
        with pytest.raises(DBAPIError) as fehler:
            setze(sitzung, akte_id, **werte)
        sitzung.rollback()
    assert sqlstate(fehler.value) == "23514"
    assert constraint_name(fehler.value) == regel


def test_laengste_texte_passen(owner_engine: Engine) -> None:
    with Session(owner_engine) as sitzung:
        akte_id = roh_akte(sitzung, roh_haushalt(sitzung))
        setze(
            sitzung,
            akte_id,
            rechtsgrund=bytes(4_028),
            notiz=bytes(80_028),
            einschaetzung=bytes(80_028),
            schluesselversion=1,
        )
        sitzung.rollback()


def test_rueckweg_ohne_texte(admin_url: URL) -> None:
    with neue_testdatenbank(admin_url) as datenbank:
        owner = erzeuge_engine(datenbank.owner_url)
        try:
            with Session(owner) as sitzung:
                roh_akte(sitzung, roh_haushalt(sitzung))
                sitzung.commit()
            with owner.begin() as verbindung:
                command.downgrade(alembic_config(verbindung), "0024")
            assert katalog(
                owner,
                "SELECT count(*) FROM information_schema.columns WHERE table_name = 'akte'"
                " AND column_name IN ('eroeffnet_am', 'rechtsgrund', 'notiz', 'einschaetzung',"
                " 'schluesselversion')",
            ) == [(0,)]
            migriere(datenbank.owner_url)
            assert katalog(owner, "SELECT version_num FROM alembic_version") == [(HEAD,)]
        finally:
            owner.dispose()


@pytest.mark.parametrize(
    "werte",
    [{"notiz": CHIFFRAT, "schluesselversion": 1}, {"eroeffnet_am": date(2020, 5, 4)}],
)
def test_rueckweg_bricht_ab(admin_url: URL, werte: dict[str, object]) -> None:
    """Texte und ein Tag der Eröffnung, der nicht der Tag der Anlage ist, gingen verloren."""
    with neue_testdatenbank(admin_url) as datenbank:
        owner = erzeuge_engine(datenbank.owner_url)
        try:
            with Session(owner) as sitzung:
                setze(sitzung, roh_akte(sitzung, roh_haushalt(sitzung)), **werte)
                sitzung.commit()
            with pytest.raises(DBAPIError) as fehler, owner.begin() as verbindung:
                command.downgrade(alembic_config(verbindung), "0024")
            assert sqlstate(fehler.value) == "55000"
            assert katalog(owner, "SELECT version_num FROM alembic_version") == [(HEAD,)]
        finally:
            owner.dispose()
