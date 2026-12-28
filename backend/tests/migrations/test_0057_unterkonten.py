# SPDX-License-Identifier: AGPL-3.0-or-later
"""Migration 0057: Unterkonten, Töpfe, Umschichtung und Vorlage „Revolut“ (Fachkonzept Kap. 4.5,
5.10, 8; E-78).

Geprüft werden Regeln, Rechte der Laufzeitrolle, der Bestand und der Rückweg. Alle Daten sind
erfunden.
"""

import uuid
from collections.abc import Callable, Iterator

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


def lauf(sitzung: Session, haushalt: uuid.UUID, konto: uuid.UUID, **werte: object) -> uuid.UUID:
    grund: dict[str, object] = {
        "haushalt_id": haushalt,
        "bankkonto_id": konto,
        "format": "revolut",
        "zeilen": 1,
        "von": "2026-12-02",
        "bis": "2026-12-02",
        "datei_id": uuid.uuid4(),
    }
    return einfuegen(sitzung, "umsatz_import", grund | werte)


@pytest.mark.parametrize(
    "werte",
    [
        {"hauptkonto_id": None},
        {"iban": TEXT},
        {"art": "kreditkarte"},
    ],
    ids=["ohne_konto", "mit_iban", "karte"],
)
def test_regeln_eines_topfs(
    sitzung: Session, haushalt: uuid.UUID, werte: dict[str, object]
) -> None:
    eigentuemer = person(sitzung, haushalt)
    haupt = bankkonto(sitzung, haushalt, eigentuemer_id=eigentuemer)
    topf: dict[str, object] = {
        "eigentuemer_id": eigentuemer,
        "hauptkonto_id": haupt,
        "topf": True,
    }
    bankkonto(sitzung, haushalt, **topf)
    with pytest.raises(DBAPIError) as fehler:
        bankkonto(sitzung, haushalt, **topf | werte)
    assert constraint_name(fehler.value) == "ck_bankkonto_topf"


def test_hauptkonto_gehoert_derselben_person(sitzung: Session, haushalt: uuid.UUID) -> None:
    fremdes = bankkonto(sitzung, roh_haushalt(sitzung))
    with pytest.raises(DBAPIError) as fehler:
        bankkonto(sitzung, haushalt, hauptkonto_id=fremdes)
    assert constraint_name(fehler.value) == "fk_bankkonto_hauptkonto_id_bankkonto"


def test_gemerktes_konto_gehoert_derselben_person(sitzung: Session, haushalt: uuid.UUID) -> None:
    eigentuemer = person(sitzung, haushalt)
    werte: dict[str, object] = {
        "haushalt_id": haushalt,
        "eigentuemer_id": eigentuemer,
        "merkmal": TEXT,
        "schluesselversion": 1,
    }
    einfuegen(sitzung, "konto_merkmal", werte)  # ausgelassen
    fremdes = bankkonto(sitzung, roh_haushalt(sitzung))
    with pytest.raises(DBAPIError) as fehler:
        einfuegen(sitzung, "konto_merkmal", werte | {"bankkonto_id": fremdes})
    assert constraint_name(fehler.value) == "fk_konto_merkmal_bankkonto_id_bankkonto"


@pytest.mark.parametrize(
    ("werte", "regel"),
    [
        ({"gebuehr": 0}, "ck_umsatz_gebuehr"),
        ({"umgeschichtet": True}, "ck_umsatz_umgeschichtet"),
        ({"merkmal": TEXT}, "ck_umsatz_texte_version"),
    ],
)
def test_regeln_des_umsatzes(
    sitzung: Session, haushalt: uuid.UUID, werte: dict[str, object], regel: str
) -> None:
    konto = bankkonto(sitzung, haushalt)
    umsatz(sitzung, haushalt, konto, merkmal=TEXT, schluesselversion=1, gebuehr=1)
    with pytest.raises(DBAPIError) as fehler:
        umsatz(sitzung, haushalt, konto, **werte)
    assert constraint_name(fehler.value) == regel


def test_rechte_am_gemerkten_konto(owner_engine: Engine) -> None:
    with owner_engine.connect() as verbindung:
        erlaubt = {
            recht
            for recht in RECHTE
            if verbindung.scalar(
                text("SELECT has_table_privilege(:rolle, 'public.konto_merkmal', :recht)"),
                {"rolle": APP_ROLE, "recht": recht},
            )
        }
        aenderbar = set(
            verbindung.scalars(
                text(
                    "SELECT attname FROM pg_attribute"
                    " WHERE attrelid = 'public.konto_merkmal'::regclass"
                    " AND attnum > 0 AND NOT attisdropped"
                    " AND has_column_privilege(:rolle, attrelid, attnum, 'UPDATE')"
                ),
                {"rolle": APP_ROLE},
            )
        )
    assert erlaubt == {"SELECT", "INSERT", "DELETE"}  # Löschen seit E-80, mit einem leeren Konto.
    assert aenderbar == {"bankkonto_id", "merkmal", "schluesselversion"}


# --- Bestand und Rückweg ------------------------------------------------------------------------


def _rueckweg(owner: Engine) -> None:
    with owner.begin() as verbindung:
        command.downgrade(alembic_config(verbindung), "0056")


def test_bestand_bleibt(admin_url: URL) -> None:
    """Jeder vorhandene Import ist danach seine eigene Datei, jedes Konto ein Hauptkonto."""
    with neue_testdatenbank(admin_url) as datenbank:
        owner = erzeuge_engine(datenbank.owner_url)
        try:
            _rueckweg(owner)
            with Session(owner) as sitzung:
                haushalt = roh_haushalt(sitzung)
                konto = bankkonto(sitzung, haushalt)
                for _ in range(2):
                    import_id = einfuegen(
                        sitzung,
                        "umsatz_import",
                        {
                            "haushalt_id": haushalt,
                            "bankkonto_id": konto,
                            "format": "csv",
                            "zeilen": 1,
                            "von": "2026-12-02",
                            "bis": "2026-12-02",
                        },
                    )
                    umsatz(
                        sitzung, haushalt, konto, herkunft="import", import_id=import_id, position=1
                    )
                sitzung.commit()
            spalten = "SELECT id, bankkonto_id, buchungstag, betrag, stand FROM umsatz ORDER BY id"
            vorher = katalog(owner, spalten)
            migriere(datenbank.owner_url)
            assert katalog(owner, spalten) == vorher
            assert katalog(owner, "SELECT bool_and(datei_id = id) FROM umsatz_import") == [(True,)]
            assert katalog(owner, "SELECT hauptkonto_id, topf FROM bankkonto") == [(None, False)]
            assert (
                katalog(owner, "SELECT merkmal, begonnen_am, gebuehr, umgeschichtet FROM umsatz")
                == [(None, None, None, False)] * 2
            )
            _rueckweg(owner)
            assert katalog(owner, spalten) == vorher
        finally:
            owner.dispose()


def _mit_unterkonto(sitzung: Session) -> None:
    haushalt = roh_haushalt(sitzung)
    eigentuemer = person(sitzung, haushalt)
    haupt = bankkonto(sitzung, haushalt, eigentuemer_id=eigentuemer)
    bankkonto(sitzung, haushalt, eigentuemer_id=eigentuemer, hauptkonto_id=haupt)


def _mit_vorlage(sitzung: Session) -> None:
    haushalt = roh_haushalt(sitzung)
    lauf(sitzung, haushalt, bankkonto(sitzung, haushalt))


def _mit_umgezogenem(sitzung: Session) -> None:
    haushalt = roh_haushalt(sitzung)
    eins, zwei = bankkonto(sitzung, haushalt), bankkonto(sitzung, haushalt)
    import_id = lauf(sitzung, haushalt, eins, format="csv")
    umsatz(sitzung, haushalt, zwei, herkunft="import", import_id=import_id, position=1)


def _mit_regel(sitzung: Session) -> None:
    haushalt = roh_haushalt(sitzung)
    einfuegen(
        sitzung,
        "kategorie_regel",
        {
            "haushalt_id": haushalt,
            "eigentuemer_id": person(sitzung, haushalt),
            "suchtext": TEXT,
            "schluesselversion": 1,
            "sucht_in": "beides",
            "reihenfolge": 1,
        },
    )


@pytest.mark.parametrize("anlegen", [_mit_unterkonto, _mit_vorlage, _mit_umgezogenem, _mit_regel])
def test_rueckweg_nur_ohne_neues(admin_url: URL, anlegen: Callable[[Session], None]) -> None:
    with neue_testdatenbank(admin_url) as datenbank:
        owner = erzeuge_engine(datenbank.owner_url)
        try:
            with Session(owner) as sitzung:
                anlegen(sitzung)
                sitzung.commit()
            with pytest.raises(DBAPIError) as fehler:
                _rueckweg(owner)
            assert sqlstate(fehler.value) == "55000"
            assert katalog(owner, "SELECT version_num FROM alembic_version") == [(HEAD,)]
        finally:
            owner.dispose()
