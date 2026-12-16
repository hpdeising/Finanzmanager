# SPDX-License-Identifier: AGPL-3.0-or-later
"""Migration 0030: Uhrzeit und verschlüsselter Text am Ereignis (Fachkonzept Kap. 4.5, 11.1;
E-46, E-57, E-62).

Geprüft werden die Regeln der Datenbank für Schriftverkehr und Uhrzeit, die Sperre einer als
irrtümlich angelegt geschlossenen Akte mit der Ausnahme für den Schlüsselwechsel und der
Rückweg. Die Datenbank sieht nur Bytes; ob sie sich öffnen lassen, prüft sie nicht. Alle Daten
sind erfunden.
"""

import uuid
from collections.abc import Iterator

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

TEXT = bytes(40)  # Platzhalter für Nonce, Chiffrat und Tag


def _schriftverkehr(
    sitzung: Session,
    akte_id: uuid.UUID,
    *,
    typ: str = "schriftverkehr",
    datum: str | None = "2026-03-05",
    uhrzeit: str | None = None,
    details: str = '{"richtung": "ausgehend"}',
    inhalt: bytes | None = TEXT,
    version: int | None = 1,
) -> uuid.UUID:
    return sitzung.execute(
        text(
            "INSERT INTO ereignis (akte_id, typ, datum, uhrzeit, details, text,"
            " schluesselversion)"
            " VALUES (:a, :typ, :datum, :uhrzeit, CAST(:details AS jsonb), :text, :version)"
            " RETURNING id"
        ),
        {
            "a": akte_id,
            "typ": typ,
            "datum": datum,
            "uhrzeit": uhrzeit,
            "details": details,
            "text": inhalt,
            "version": version,
        },
    ).scalar_one()


@pytest.fixture
def sitzung(owner_engine: Engine) -> Iterator[Session]:
    with Session(owner_engine) as sitzung:
        yield sitzung
        sitzung.rollback()


@pytest.fixture
def akte(sitzung: Session) -> uuid.UUID:
    return roh_akte(sitzung, roh_haushalt(sitzung))


def test_schriftverkehr_mit_uhrzeit_und_text(sitzung: Session, akte: uuid.UUID) -> None:
    ereignis = _schriftverkehr(sitzung, akte, uhrzeit="10:15")
    zeile = sitzung.execute(
        text("SELECT uhrzeit::text, schluesselversion FROM ereignis WHERE id = :e"),
        {"e": ereignis},
    ).one()
    assert tuple(zeile) == ("10:15:00", 1)


def test_uhrzeit_auch_an_anderen_ereignissen(sitzung: Session, akte: uuid.UUID) -> None:
    _schriftverkehr(
        sitzung, akte, typ="anerkenntnis", uhrzeit="09:00", details="{}", inhalt=None, version=None
    )


@pytest.mark.parametrize(
    ("angaben", "regel"),
    [
        ({"uhrzeit": "10:15:30"}, "ck_ereignis_uhrzeit_minute"),
        ({"inhalt": bytes(28)}, "ck_ereignis_text_laenge"),
        ({"inhalt": bytes(28 + 40_001)}, "ck_ereignis_text_laenge"),
        ({"version": 0}, "ck_ereignis_schluesselversion"),
        ({"version": None}, "ck_ereignis_text_version"),
        ({"inhalt": None, "version": None}, "ck_ereignis_text_bei_schriftverkehr"),
        ({"typ": "anerkenntnis", "details": "{}"}, "ck_ereignis_text_bei_schriftverkehr"),
        ({"datum": None}, "ck_ereignis_schriftverkehr_angaben"),
        ({"details": "{}"}, "ck_ereignis_schriftverkehr_angaben"),
        ({"details": '{"richtung": "seitwaerts"}'}, "ck_ereignis_schriftverkehr_angaben"),
    ],
)
def test_regeln_fuer_schriftverkehr(
    sitzung: Session, akte: uuid.UUID, angaben: dict[str, object], regel: str
) -> None:
    with pytest.raises(DBAPIError) as fehler:
        _schriftverkehr(sitzung, akte, **angaben)  # type: ignore[arg-type]
    assert sqlstate(fehler.value) == "23514"
    assert constraint_name(fehler.value) == regel


def test_irrtuemlich_geschlossene_akte_laesst_nur_den_schluesselwechsel_zu(
    sitzung: Session, akte: uuid.UUID
) -> None:
    """E-46 sperrt Ereignisse; der Schlüsselwechsel (E-52) ändert nur Text und Version."""
    ereignis = _schriftverkehr(sitzung, akte)
    sitzung.execute(
        text(
            "INSERT INTO ereignis (akte_id, typ, datum)"
            " VALUES (:a, 'akte_irrtuemlich', '2026-03-06')"
        ),
        {"a": akte},
    )
    sitzung.execute(
        text("UPDATE ereignis SET text = :t, schluesselversion = 2 WHERE id = :e"),
        {"t": bytes(41), "e": ereignis},
    )
    for aenderung in ("datum = '2026-03-07'", "uhrzeit = '08:00'", "details = '{}'"):
        sitzung.execute(text("SAVEPOINT vorher"))
        with pytest.raises(DBAPIError) as fehler:
            sitzung.execute(
                text(f"UPDATE ereignis SET {aenderung} WHERE id = :e"),  # noqa: S608
                {"e": ereignis},
            )
        assert constraint_name(fehler.value) == "akte_irrtuemlich_gesperrt"
        sitzung.execute(text("ROLLBACK TO SAVEPOINT vorher"))
    with pytest.raises(DBAPIError) as fehler:
        sitzung.execute(text("DELETE FROM ereignis WHERE id = :e"), {"e": ereignis})
    assert constraint_name(fehler.value) == "akte_irrtuemlich_gesperrt"


def _ohne_text(owner: Engine) -> str:
    return katalog(
        owner,
        "SELECT prosrc FROM pg_proc WHERE proname = 'verbindlichkeiten_ereignis_akte_irrtuemlich'",
    )[0][0]


def test_rueckweg_ohne_schriftverkehr(admin_url: URL) -> None:
    with neue_testdatenbank(admin_url) as datenbank:
        owner = erzeuge_engine(datenbank.owner_url)
        try:
            with Session(owner) as sitzung:
                akte = roh_akte(sitzung, roh_haushalt(sitzung))
                _schriftverkehr(
                    sitzung, akte, typ="anerkenntnis", details="{}", inhalt=None, version=None
                )
                sitzung.commit()
            assert "schluesselversion" in _ohne_text(owner)
            with owner.begin() as verbindung:
                command.downgrade(alembic_config(verbindung), "0029")
            assert (
                katalog(
                    owner,
                    "SELECT column_name FROM information_schema.columns"
                    " WHERE table_name = 'ereignis'"
                    " AND column_name IN ('uhrzeit', 'text', 'schluesselversion')",
                )
                == []
            )
            assert "schluesselversion" not in _ohne_text(owner)
            assert katalog(owner, "SELECT count(*) FROM ereignis") == [(1,)]
            migriere(datenbank.owner_url)
            assert katalog(owner, "SELECT version_num FROM alembic_version") == [(HEAD,)]
        finally:
            owner.dispose()


@pytest.mark.parametrize(
    "angaben",
    [
        {},
        {
            "typ": "anerkenntnis",
            "details": "{}",
            "inhalt": None,
            "version": None,
            "uhrzeit": "9:00",
        },
    ],
    ids=["schriftverkehr", "uhrzeit"],
)
def test_rueckweg_bricht_ab_wenn_er_etwas_loeschen_wuerde(
    admin_url: URL, angaben: dict[str, object]
) -> None:
    with neue_testdatenbank(admin_url) as datenbank:
        owner = erzeuge_engine(datenbank.owner_url)
        try:
            with Session(owner) as sitzung:
                _schriftverkehr(sitzung, roh_akte(sitzung, roh_haushalt(sitzung)), **angaben)  # type: ignore[arg-type]
                sitzung.commit()
            with pytest.raises(DBAPIError) as fehler, owner.begin() as verbindung:
                command.downgrade(alembic_config(verbindung), "0029")
            assert sqlstate(fehler.value) == "55000"
            assert katalog(owner, "SELECT version_num FROM alembic_version") == [(HEAD,)]
        finally:
            owner.dispose()
