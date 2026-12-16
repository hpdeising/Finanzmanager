# SPDX-License-Identifier: AGPL-3.0-or-later
"""Migration 0032: Wiedervorlagen an Akte oder Gläubiger (Fachkonzept Kap. 4.5, 11.1; E-57).

Geprüft werden die Regeln der Tabelle ``wiedervorlage``, der gemeinsame Haushalt von Akte,
Gläubiger und Eigentümer, das Verschwinden mit der Akte, die Rechte der Laufzeitrolle und der
Rückweg; das Audit-Log prüfen ``test_0019_audit_log`` und die Tests der API. Die Datenbank sieht
nur Bytes; ob eine Notiz sich öffnen lässt, prüft sie nicht. Alle Daten sind erfunden.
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
from tests.migrations.test_0008_dokumente import RECHTE, anzahl, katalog, roh_akte
from tests.migrations.test_0031_eintraege_am_glaeubiger import roh_glaeubiger

NOTIZ = bytes(40)  # Platzhalter für Nonce, Chiffrat und Tag


def wiedervorlage(
    sitzung: Session,
    haushalt: uuid.UUID,
    *,
    akte: uuid.UUID | None = None,
    glaeubiger: uuid.UUID | None = None,
    eigentuemer: uuid.UUID | None = None,
    betreff: str = "Antwort des Inkassos abwarten",
    kategorie: str = "wiedervorlage",
    notiz: bytes | None = None,
    version: int | None = None,
) -> uuid.UUID:
    """Wiedervorlage roh einfügen."""
    return sitzung.execute(
        text(
            "INSERT INTO wiedervorlage (haushalt_id, akte_id, glaeubiger_id, eigentuemer_id,"
            " betreff, kategorie, faellig_am, notiz, schluesselversion)"
            " VALUES (:h, :a, :g, :e, :betreff, :kategorie, '2026-05-04', :notiz, :version)"
            " RETURNING id"
        ),
        {
            "h": haushalt,
            "a": akte,
            "g": glaeubiger,
            "e": eigentuemer or person(sitzung, haushalt),
            "betreff": betreff,
            "kategorie": kategorie,
            "notiz": notiz,
            "version": version,
        },
    ).scalar_one()


@pytest.fixture
def sitzung(owner_engine: Engine) -> Iterator[Session]:
    with Session(owner_engine) as sitzung:
        yield sitzung
        sitzung.rollback()


@pytest.fixture
def haushalt(sitzung: Session) -> uuid.UUID:
    return roh_haushalt(sitzung)


def test_wiedervorlage_an_akte_und_am_glaeubiger(sitzung: Session, haushalt: uuid.UUID) -> None:
    akte = roh_akte(sitzung, haushalt)
    glaeubiger = roh_glaeubiger(sitzung, haushalt)
    wiedervorlage(sitzung, haushalt, akte=akte, notiz=NOTIZ, version=1)
    wiedervorlage(sitzung, haushalt, glaeubiger=glaeubiger, kategorie="frist_gegenseite")
    assert anzahl(sitzung, "wiedervorlage") == 2


@pytest.mark.parametrize(
    ("angaben", "regel"),
    [
        ({"beides": True}, "ck_wiedervorlage_akte_oder_glaeubiger"),
        ({"weder": True}, "ck_wiedervorlage_akte_oder_glaeubiger"),
        ({"betreff": ""}, "ck_wiedervorlage_betreff"),
        ({"betreff": "x" * 301}, "ck_wiedervorlage_betreff"),
        ({"betreff": "zwei\nZeilen"}, "ck_wiedervorlage_betreff"),
        ({"kategorie": "frist"}, "ck_wiedervorlage_kategorie"),
        ({"notiz": bytes(28), "version": 1}, "ck_wiedervorlage_notiz_laenge"),
        ({"notiz": NOTIZ}, "ck_wiedervorlage_texte_version"),
        ({"version": 1}, "ck_wiedervorlage_texte_version"),
        ({"notiz": NOTIZ, "version": 0}, "ck_wiedervorlage_schluesselversion"),
    ],
    ids=[
        "akte-und-glaeubiger",
        "weder-noch",
        "betreff-leer",
        "betreff-zu-lang",
        "betreff-mehrzeilig",
        "kategorie-unbekannt",
        "notiz-zu-kurz",
        "notiz-ohne-version",
        "version-ohne-notiz",
        "version-null",
    ],
)
def test_regeln_der_wiedervorlage(
    sitzung: Session, haushalt: uuid.UUID, angaben: dict[str, object], regel: str
) -> None:
    akte = roh_akte(sitzung, haushalt)
    glaeubiger = roh_glaeubiger(sitzung, haushalt)
    notiz = angaben.get("notiz")
    version = angaben.get("version")
    assert notiz is None or isinstance(notiz, bytes)
    assert version is None or isinstance(version, int)
    with pytest.raises(DBAPIError) as fehler:
        wiedervorlage(
            sitzung,
            haushalt,
            akte=None if angaben.get("weder") else akte,
            glaeubiger=glaeubiger if angaben.get("beides") else None,
            betreff=str(angaben.get("betreff", "Kontrolle der Abrechnung")),
            kategorie=str(angaben.get("kategorie", "kontrolle")),
            notiz=notiz,
            version=version,
        )
    assert sqlstate(fehler.value) == "23514"
    assert constraint_name(fehler.value) == regel


def test_betreff_mit_300_zeichen(sitzung: Session, haushalt: uuid.UUID) -> None:
    wiedervorlage(sitzung, haushalt, akte=roh_akte(sitzung, haushalt), betreff="x" * 300)


@pytest.mark.parametrize("wo", ["akte", "glaeubiger", "eigentuemer"])
def test_alles_aus_demselben_haushalt(sitzung: Session, haushalt: uuid.UUID, wo: str) -> None:
    fremd = roh_haushalt(sitzung)
    akte = roh_akte(sitzung, fremd if wo == "akte" else haushalt)
    glaeubiger = roh_glaeubiger(sitzung, fremd if wo == "glaeubiger" else haushalt)
    eigentuemer = person(sitzung, fremd if wo == "eigentuemer" else haushalt)
    with pytest.raises(DBAPIError) as fehler:
        wiedervorlage(
            sitzung,
            haushalt,
            akte=akte if wo != "glaeubiger" else None,
            glaeubiger=glaeubiger if wo == "glaeubiger" else None,
            eigentuemer=eigentuemer,
        )
    assert sqlstate(fehler.value) == "23503"
    assert (
        constraint_name(fehler.value)
        == {
            "akte": "fk_wiedervorlage_haushalt_id_akte",
            "glaeubiger": "fk_wiedervorlage_haushalt_id_glaeubiger",
            "eigentuemer": "fk_wiedervorlage_eigentuemer_id_benutzer",
        }[wo]
    )


def test_mit_der_akte_verschwinden_ihre_wiedervorlagen(
    sitzung: Session, haushalt: uuid.UUID
) -> None:
    akte = roh_akte(sitzung, haushalt)
    wiedervorlage(sitzung, haushalt, akte=akte)
    sitzung.execute(text("DELETE FROM akte WHERE id = :a"), {"a": akte})
    assert anzahl(sitzung, "wiedervorlage") == 0


def test_glaeubiger_mit_wiedervorlage_bleibt(sitzung: Session, haushalt: uuid.UUID) -> None:
    glaeubiger = roh_glaeubiger(sitzung, haushalt)
    wiedervorlage(sitzung, haushalt, glaeubiger=glaeubiger)
    with pytest.raises(DBAPIError) as fehler:
        sitzung.execute(text("DELETE FROM glaeubiger WHERE id = :g"), {"g": glaeubiger})
    assert sqlstate(fehler.value) == "23503"


def test_rechte_der_laufzeitrolle(owner_engine: Engine) -> None:
    """Anlegen, lesen und löschen; ändern nur die Angaben, nie die Zuordnung (E-57)."""
    erlaubt = {"SELECT", "INSERT", "DELETE"}
    for recht in RECHTE:
        zeilen = katalog(
            owner_engine,
            "SELECT has_table_privilege(:rolle, 'public.wiedervorlage', :recht)",
            rolle=APP_ROLE,
            recht=recht,
        )
        assert zeilen == [(recht in erlaubt,)], recht
    spalten = katalog(
        owner_engine,
        "SELECT attname FROM pg_attribute WHERE attrelid = 'public.wiedervorlage'::regclass"
        " AND attnum > 0 AND NOT attisdropped"
        " AND has_column_privilege(:rolle, attrelid, attnum, 'UPDATE') ORDER BY attname",
        rolle=APP_ROLE,
    )
    assert [spalte for (spalte,) in spalten] == [
        "betreff",
        "erledigt_am",
        "faellig_am",
        "kategorie",
        "notiz",
        "schluesselversion",
    ]


def _rueckweg(owner: Engine) -> None:
    with owner.begin() as verbindung:
        command.downgrade(alembic_config(verbindung), "0031")


def test_rueckweg_ohne_wiedervorlagen(admin_url: URL) -> None:
    with neue_testdatenbank(admin_url) as datenbank:
        owner = erzeuge_engine(datenbank.owner_url)
        try:
            _rueckweg(owner)
            assert katalog(
                owner,
                "SELECT count(*) FROM information_schema.tables WHERE table_name = 'wiedervorlage'",
            ) == [(0,)]
            assert katalog(
                owner,
                "SELECT count(*) FROM pg_constraint WHERE conname = 'uq_glaeubiger_haushalt_id'",
            ) == [(0,)]
            migriere(datenbank.owner_url)
            assert katalog(owner, "SELECT version_num FROM alembic_version") == [(HEAD,)]
        finally:
            owner.dispose()


def test_rueckweg_bricht_ab_wenn_er_wiedervorlagen_loeschen_wuerde(admin_url: URL) -> None:
    with neue_testdatenbank(admin_url) as datenbank:
        owner = erzeuge_engine(datenbank.owner_url)
        try:
            with Session(owner) as sitzung:
                haushalt = roh_haushalt(sitzung)
                wiedervorlage(sitzung, haushalt, glaeubiger=roh_glaeubiger(sitzung, haushalt))
                sitzung.commit()
            with pytest.raises(DBAPIError) as fehler:
                _rueckweg(owner)
            assert sqlstate(fehler.value) == "55000"
            assert katalog(owner, "SELECT version_num FROM alembic_version") == [(HEAD,)]
        finally:
            owner.dispose()
