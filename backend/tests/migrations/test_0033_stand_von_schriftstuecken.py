# SPDX-License-Identifier: AGPL-3.0-or-later
"""Migration 0033: Stand von Schriftstücken an Akte und Gläubiger (Fachkonzept Kap. 4.5, E-60).

Geprüft werden die neuen Spalten an ``akte_dokument`` und ``glaeubiger_dokument``, ihre Regeln,
die Rechte der Laufzeitrolle und der Rückweg; das Audit-Log prüfen die Tests der API. Die
Datenbank sieht nur Bytes; ob eine Bezeichnung sich öffnen lässt, prüft sie nicht. Alle Daten
sind erfunden.
"""

import uuid
from collections.abc import Iterator
from typing import Literal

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
from tests.migrations.test_0008_dokumente import katalog, roh_akte, roh_dokument, zuordnen
from tests.migrations.test_0031_eintraege_am_glaeubiger import am_glaeubiger, roh_glaeubiger

Tabelle = Literal["akte_dokument", "glaeubiger_dokument"]
TABELLEN: tuple[Tabelle, ...] = ("akte_dokument", "glaeubiger_dokument")
BEZEICHNUNG = bytes(40)  # Platzhalter für Nonce, Chiffrat und Tag


def zuordnung(sitzung: Session, haushalt: uuid.UUID, tabelle: Tabelle) -> uuid.UUID:
    """Ein Dokument roh anlegen und der Akte oder dem Gläubiger zuordnen; liefert das Dokument."""
    dokument = roh_dokument(sitzung, haushalt)
    if tabelle == "akte_dokument":
        zuordnen(sitzung, roh_akte(sitzung, haushalt), dokument)
    else:
        glaeubiger = roh_glaeubiger(sitzung, haushalt)
        am_glaeubiger(sitzung, glaeubiger, dokument, person(sitzung, haushalt))
    return dokument


def setze(sitzung: Session, tabelle: Tabelle, dokument: uuid.UUID, **werte: object) -> None:
    zuweisung = ", ".join(f"{spalte} = :{spalte}" for spalte in werte)
    sitzung.execute(
        text(f"UPDATE {tabelle} SET {zuweisung} WHERE dokument_id = :d"),  # noqa: S608 - Tabelle aus TABELLEN
        {**werte, "d": dokument},
    )


@pytest.fixture
def sitzung(owner_engine: Engine) -> Iterator[Session]:
    with Session(owner_engine) as sitzung:
        yield sitzung
        sitzung.rollback()


@pytest.fixture
def haushalt(sitzung: Session) -> uuid.UUID:
    return roh_haushalt(sitzung)


@pytest.mark.parametrize("tabelle", TABELLEN)
def test_bestehende_zuordnung_ohne_angaben(
    sitzung: Session, haushalt: uuid.UUID, tabelle: Tabelle
) -> None:
    dokument = zuordnung(sitzung, haushalt, tabelle)
    spalten = "bezeichnung, schluesselversion, datum_schreiben, versendet_am, gegenstandslos"
    abfrage = f"SELECT {spalten} FROM {tabelle} WHERE dokument_id = :d"  # noqa: S608 - fest
    zeile = sitzung.execute(
        text(abfrage),
        {"d": dokument},
    ).one()
    assert tuple(zeile) == (None, None, None, None, False)


@pytest.mark.parametrize("tabelle", TABELLEN)
def test_alle_angaben(sitzung: Session, haushalt: uuid.UUID, tabelle: Tabelle) -> None:
    dokument = zuordnung(sitzung, haushalt, tabelle)
    setze(
        sitzung,
        tabelle,
        dokument,
        bezeichnung=BEZEICHNUNG,
        schluesselversion=1,
        datum_schreiben="2026-11-20",
        versendet_am="2026-11-22",
        gegenstandslos=True,
    )


@pytest.mark.parametrize("tabelle", TABELLEN)
@pytest.mark.parametrize(
    ("werte", "regel"),
    [
        ({"bezeichnung": bytes(28), "schluesselversion": 1}, "bezeichnung_laenge"),
        ({"bezeichnung": bytes(28 + 4 * 2_000 + 1), "schluesselversion": 1}, "bezeichnung_laenge"),
        ({"bezeichnung": BEZEICHNUNG}, "texte_version"),
        ({"schluesselversion": 1}, "texte_version"),
        ({"bezeichnung": BEZEICHNUNG, "schluesselversion": 0}, "schluesselversion"),
    ],
    ids=["zu-kurz", "zu-lang", "ohne-version", "version-ohne-text", "version-null"],
)
def test_regeln(
    sitzung: Session,
    haushalt: uuid.UUID,
    tabelle: Tabelle,
    werte: dict[str, object],
    regel: str,
) -> None:
    dokument = zuordnung(sitzung, haushalt, tabelle)
    with pytest.raises(DBAPIError) as fehler:
        setze(sitzung, tabelle, dokument, **werte)
    assert sqlstate(fehler.value) == "23514"
    assert constraint_name(fehler.value) == f"ck_{tabelle}_{regel}"


@pytest.mark.parametrize("tabelle", TABELLEN)
def test_rechte_der_laufzeitrolle(owner_engine: Engine, tabelle: Tabelle) -> None:
    """Ändern nur die Angaben aus E-60 und die Schlüsselversion, nie die Zuordnung."""
    spalten = katalog(
        owner_engine,
        "SELECT attname FROM pg_attribute WHERE attrelid = CAST(:tabelle AS regclass)"
        " AND attnum > 0 AND NOT attisdropped"
        " AND has_column_privilege(:rolle, attrelid, attnum, 'UPDATE') ORDER BY attname",
        tabelle=f"public.{tabelle}",
        rolle=APP_ROLE,
    )
    assert [spalte for (spalte,) in spalten] == [
        "bezeichnung",
        "datum_schreiben",
        "gegenstandslos",
        "schluesselversion",
        "versendet_am",
    ]
    assert katalog(
        owner_engine,
        "SELECT has_table_privilege(:rolle, CAST(:tabelle AS regclass), 'UPDATE')",
        tabelle=f"public.{tabelle}",
        rolle=APP_ROLE,
    ) == [(False,)]


def _rueckweg(owner: Engine) -> None:
    with owner.begin() as verbindung:
        command.downgrade(alembic_config(verbindung), "0032")


def test_rueckweg_ohne_angaben(admin_url: URL) -> None:
    with neue_testdatenbank(admin_url) as datenbank:
        owner = erzeuge_engine(datenbank.owner_url)
        try:
            with Session(owner) as sitzung:
                haushalt = roh_haushalt(sitzung)
                for tabelle in TABELLEN:
                    zuordnung(sitzung, haushalt, tabelle)
                sitzung.commit()
            _rueckweg(owner)
            assert katalog(
                owner,
                "SELECT count(*) FROM information_schema.columns"
                " WHERE table_name IN ('akte_dokument', 'glaeubiger_dokument')"
                " AND column_name IN ('bezeichnung', 'schluesselversion', 'datum_schreiben',"
                " 'versendet_am', 'gegenstandslos')",
            ) == [(0,)]
            migriere(datenbank.owner_url)
            assert katalog(owner, "SELECT version_num FROM alembic_version") == [(HEAD,)]
        finally:
            owner.dispose()


@pytest.mark.parametrize("tabelle", TABELLEN)
@pytest.mark.parametrize(
    "werte",
    [
        {"bezeichnung": BEZEICHNUNG, "schluesselversion": 1},
        {"datum_schreiben": "2026-11-20"},
        {"versendet_am": "2026-11-22"},
        {"gegenstandslos": True},
    ],
    ids=["bezeichnung", "datum", "versendet", "gegenstandslos"],
)
def test_rueckweg_bricht_ab_wenn_er_angaben_loeschen_wuerde(
    admin_url: URL, tabelle: Tabelle, werte: dict[str, object]
) -> None:
    with neue_testdatenbank(admin_url) as datenbank:
        owner = erzeuge_engine(datenbank.owner_url)
        try:
            with Session(owner) as sitzung:
                haushalt = roh_haushalt(sitzung)
                setze(sitzung, tabelle, zuordnung(sitzung, haushalt, tabelle), **werte)
                sitzung.commit()
            with pytest.raises(DBAPIError) as fehler:
                _rueckweg(owner)
            assert sqlstate(fehler.value) == "55000"
            assert katalog(owner, "SELECT version_num FROM alembic_version") == [(HEAD,)]
        finally:
            owner.dispose()
