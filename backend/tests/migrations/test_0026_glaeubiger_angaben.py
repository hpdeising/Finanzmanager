# SPDX-License-Identifier: AGPL-3.0-or-later
"""Migration 0026: Art, Kontaktangaben und verschlüsselte Notiz am Gläubiger (Fachkonzept Kap.
4.5, 11.1; E-57, E-62).

Geprüft werden, dass die freien Felder aus der Zeit vor M9b das Update unverändert überstehen,
die Regeln der Spalten, die nur die Datenbank durchsetzt, und der Rückweg. Alle Daten sind
erfunden.
"""

import uuid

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
VERTRETER = "Rechtsanwältin Muster\nTestgasse 3"
KONTAKT = "Herr Beispiel, Durchwahl 17"


def glaeubiger_der_akte(sitzung: Session, akte_id: uuid.UUID) -> uuid.UUID:
    return sitzung.execute(
        text("SELECT glaeubiger_id FROM akte WHERE id = :a"), {"a": akte_id}
    ).scalar_one()


def roh_glaeubiger(sitzung: Session) -> uuid.UUID:
    return glaeubiger_der_akte(sitzung, roh_akte(sitzung, roh_haushalt(sitzung)))


def setze(sitzung: Session, glaeubiger_id: uuid.UUID, **werte: object) -> None:
    spalten = ", ".join(f"{name} = :{name}" for name in werte)
    sitzung.execute(
        text(f"UPDATE glaeubiger SET {spalten} WHERE id = :id"),  # noqa: S608 - Spaltennamen aus diesem Test
        {"id": glaeubiger_id, **werte},
    )


def test_freie_felder_ueberstehen_das_update(admin_url: URL) -> None:
    """Die Migration kennt den DEK nicht; sie lässt Vertreter und Kontakt im Klartext stehen
    (Ergänzung B). Neue Angaben sind leer."""
    with neue_testdatenbank(admin_url) as datenbank:
        owner = erzeuge_engine(datenbank.owner_url)
        try:
            with owner.begin() as verbindung:
                command.downgrade(alembic_config(verbindung), "0025")
            with Session(owner) as sitzung:
                glaeubiger_id = roh_glaeubiger(sitzung)
                setze(sitzung, glaeubiger_id, vertreter=VERTRETER, kontakt=KONTAKT)
                sitzung.commit()
            migriere(datenbank.owner_url)
            assert katalog(
                owner,
                "SELECT vertreter, kontakt, art, ansprechpartner, telefon, email, notiz,"
                " schluesselversion FROM glaeubiger WHERE id = :g",
                g=glaeubiger_id,
            ) == [(VERTRETER, KONTAKT, None, None, None, None, None, None)]
        finally:
            owner.dispose()


@pytest.mark.parametrize(
    ("werte", "regel"),
    [
        ({"art": "behoerde"}, "ck_glaeubiger_art"),
        ({"ansprechpartner": ""}, "ck_glaeubiger_ansprechpartner"),
        ({"telefon": "0123\n456"}, "ck_glaeubiger_telefon"),
        ({"email": "e" * 301}, "ck_glaeubiger_email"),
        ({"email": "a\tb"}, "ck_glaeubiger_email"),
        ({"notiz": CHIFFRAT}, "ck_glaeubiger_texte_version"),
        ({"schluesselversion": 1}, "ck_glaeubiger_texte_version"),
        ({"notiz": CHIFFRAT, "schluesselversion": 0}, "ck_glaeubiger_schluesselversion"),
        ({"notiz": bytes(28), "schluesselversion": 1}, "ck_glaeubiger_notiz_laenge"),
        ({"notiz": bytes(80_029), "schluesselversion": 1}, "ck_glaeubiger_notiz_laenge"),
    ],
)
def test_regeln_der_spalten(owner_engine: Engine, werte: dict[str, object], regel: str) -> None:
    with Session(owner_engine) as sitzung:
        glaeubiger_id = roh_glaeubiger(sitzung)
        with pytest.raises(DBAPIError) as fehler:
            setze(sitzung, glaeubiger_id, **werte)
        sitzung.rollback()
    assert sqlstate(fehler.value) == "23514"
    assert constraint_name(fehler.value) == regel


@pytest.mark.parametrize(
    "art", ["originaerglaeubiger", "inkasso", "erwerber", "rechtsanwalt", "sonstige"]
)
def test_laengste_angaben_passen(owner_engine: Engine, art: str) -> None:
    with Session(owner_engine) as sitzung:
        zeile = "\N{GRINNING FACE}" * 300
        setze(
            sitzung,
            roh_glaeubiger(sitzung),
            art=art,
            ansprechpartner=zeile,
            telefon=zeile,
            email=zeile,
            notiz=bytes(80_028),
            schluesselversion=1,
        )
        sitzung.rollback()


def test_rueckweg_ohne_neue_angaben(admin_url: URL) -> None:
    with neue_testdatenbank(admin_url) as datenbank:
        owner = erzeuge_engine(datenbank.owner_url)
        try:
            with Session(owner) as sitzung:
                setze(sitzung, roh_glaeubiger(sitzung), vertreter=VERTRETER)
                sitzung.commit()
            with owner.begin() as verbindung:
                command.downgrade(alembic_config(verbindung), "0025")
            assert katalog(
                owner,
                "SELECT count(*) FROM information_schema.columns WHERE table_name = 'glaeubiger'"
                " AND column_name IN ('art', 'ansprechpartner', 'telefon', 'email', 'notiz',"
                " 'schluesselversion')",
            ) == [(0,)]
            assert katalog(owner, "SELECT vertreter FROM glaeubiger") == [(VERTRETER,)]
            migriere(datenbank.owner_url)
            assert katalog(owner, "SELECT version_num FROM alembic_version") == [(HEAD,)]
        finally:
            owner.dispose()


@pytest.mark.parametrize(
    "werte",
    [
        {"art": "inkasso"},
        {"ansprechpartner": "Frau Beispiel"},
        {"telefon": "0123 456"},
        {"email": "post@beispiel.example"},
        # Auch eine übertragene Notiz: Ihre freien Felder sind dann schon leer.
        {"notiz": CHIFFRAT, "schluesselversion": 1},
    ],
)
def test_rueckweg_bricht_ab(admin_url: URL, werte: dict[str, object]) -> None:
    with neue_testdatenbank(admin_url) as datenbank:
        owner = erzeuge_engine(datenbank.owner_url)
        try:
            with Session(owner) as sitzung:
                setze(sitzung, roh_glaeubiger(sitzung), **werte)
                sitzung.commit()
            with pytest.raises(DBAPIError) as fehler, owner.begin() as verbindung:
                command.downgrade(alembic_config(verbindung), "0025")
            assert sqlstate(fehler.value) == "55000"
            assert katalog(owner, "SELECT version_num FROM alembic_version") == [(HEAD,)]
        finally:
            owner.dispose()
