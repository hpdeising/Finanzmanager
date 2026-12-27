# SPDX-License-Identifier: AGPL-3.0-or-later
"""Migration 0056: Konten in jeder Währung (Fachkonzept Kap. 4.4, 4.5, 5.9; E-77).

Geprüft werden Regeln, Rechte der Laufzeitrolle, der Umzug der Zustimmung zu den Wechselkursen und
der Rückweg. Alle Daten sind erfunden.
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
    roh_buchung,
    roh_haushalt,
    roh_konto,
    roh_postings,
    sqlstate,
)
from tests.migrations.test_0008_dokumente import RECHTE, katalog
from tests.migrations.test_0043_konten import TEXT, bankkonto, einfuegen, umsatz

RECHTE_JE_TABELLE = {
    "wechselkurs_zustimmung": ({"SELECT", "INSERT", "DELETE"}, set[str]()),
    "wechselkurs_eigen": ({"SELECT", "INSERT", "DELETE"}, {"kurs"}),
}


@pytest.fixture
def sitzung(owner_engine: Engine) -> Iterator[Session]:
    with Session(owner_engine) as sitzung:
        yield sitzung
        sitzung.rollback()


def _eigener_kurs(sitzung: Session, **werte: object) -> None:
    grund: dict[str, object] = {
        "id": uuid.uuid4(),
        "benutzer_id": person(sitzung, roh_haushalt(sitzung)),
        "waehrung": "KWD",
        "tag": "2026-03-02",
        "kurs": "0.35",
    }
    einfuegen(sitzung, "wechselkurs_eigen", grund | werte)


@pytest.mark.parametrize(
    ("werte", "regel"),
    [({"kurs": 0}, "kurs"), ({"waehrung": "EUR"}, "waehrung"), ({"waehrung": "kwd"}, "waehrung")],
)
def test_regeln_des_eigenen_kurses(sitzung: Session, werte: dict[str, object], regel: str) -> None:
    with pytest.raises(DBAPIError) as fehler:
        _eigener_kurs(sitzung, **werte)
    assert constraint_name(fehler.value) == f"ck_wechselkurs_eigen_{regel}"


def test_ein_eigener_kurs_je_waehrung_und_tag(sitzung: Session) -> None:
    benutzer = person(sitzung, roh_haushalt(sitzung))
    _eigener_kurs(sitzung, benutzer_id=benutzer)
    _eigener_kurs(sitzung)  # eine andere Person
    with pytest.raises(DBAPIError) as fehler:
        _eigener_kurs(sitzung, benutzer_id=benutzer)
    assert constraint_name(fehler.value) == "uq_wechselkurs_eigen_benutzer_id"


@pytest.mark.parametrize("fehlt", ["gebuehr", "gebuehr_kategorie_id", None])
def test_gebuehr_nur_mit_kategorie_und_groesser_null(sitzung: Session, fehlt: str | None) -> None:
    haushalt = roh_haushalt(sitzung)
    konten = [bankkonto(sitzung, haushalt) for _ in range(2)]
    kategorie = einfuegen(
        sitzung,
        "kategorie",
        {
            "haushalt_id": haushalt,
            "eigentuemer_id": person(sitzung, haushalt),
            "name": TEXT,
            "schluesselversion": 1,
            "richtung": "ausgabe",
        },
    )
    werte: dict[str, object] = {
        "abgang_id": umsatz(sitzung, haushalt, konten[0]),
        "zugang_id": umsatz(sitzung, haushalt, konten[1], betrag=5),
        "gebuehr": 0 if fehlt is None else 1,
        "gebuehr_kategorie_id": kategorie,
    }
    if fehlt is not None:
        werte[fehlt] = None
    with pytest.raises(DBAPIError) as fehler:
        sitzung.execute(
            text(
                "INSERT INTO umbuchung (abgang_id, zugang_id, gebuehr, gebuehr_kategorie_id)"
                " VALUES (:abgang_id, :zugang_id, :gebuehr, :gebuehr_kategorie_id)"
            ),
            werte,
        )
    assert constraint_name(fehler.value) == "ck_umbuchung_gebuehr"


@pytest.mark.parametrize("tabelle", sorted(RECHTE_JE_TABELLE))
def test_rechte_der_laufzeitrolle(owner_engine: Engine, tabelle: str) -> None:
    ganze, spalten = RECHTE_JE_TABELLE[tabelle]
    with owner_engine.connect() as verbindung:
        erlaubt = {
            recht
            for recht in RECHTE
            if verbindung.scalar(
                text("SELECT has_table_privilege(:rolle, :tabelle, :recht)"),
                {"rolle": APP_ROLE, "tabelle": f"public.{tabelle}", "recht": recht},
            )
        }
        aenderbar = set(
            verbindung.scalars(
                text(
                    "SELECT attname FROM pg_attribute WHERE attrelid = CAST(:tabelle AS regclass)"
                    " AND attnum > 0 AND NOT attisdropped"
                    " AND has_column_privilege(:rolle, attrelid, attnum, 'UPDATE')"
                ),
                {"rolle": APP_ROLE, "tabelle": f"public.{tabelle}"},
            )
        )
    assert (erlaubt, aenderbar) == (ganze, spalten)


def test_waehrungspruefung_feuert_immer(owner_engine: Engine) -> None:
    """Auch bei session_replication_role = replica, wie die übrigen Prüfungen des Buchungskerns."""
    zeilen = katalog(
        owner_engine,
        "SELECT tgname, tgenabled, tgdeferrable, tginitdeferred FROM pg_trigger"
        " WHERE tgrelid = 'public.posting'::regclass AND tgname IN ('posting_waehrung',"
        " 'posting_pruefen') ORDER BY tgname",
    )
    assert zeilen == [("posting_pruefen", "A", True, True), ("posting_waehrung", "A", True, True)]


def _rueckweg(owner: Engine) -> None:
    with owner.begin() as verbindung:
        command.downgrade(alembic_config(verbindung), "0055")


def _quelle(sitzung: Session, benutzer: uuid.UUID, seit: str | None) -> None:
    sitzung.execute(
        text(
            "INSERT INTO kursquelle (benutzer_id, quelle, schluessel, schluesselversion, ezb_seit)"
            " VALUES (:b, 'eodhd', :t, 1, CAST(:s AS timestamptz))"
        ),
        {"b": benutzer, "t": TEXT, "s": seit},
    )


def test_bestand_bleibt_und_die_zustimmung_zieht_um(admin_url: URL) -> None:
    zugestimmt = "SELECT seit::date::text FROM wechselkurs_zustimmung"
    with neue_testdatenbank(admin_url) as datenbank:
        owner = erzeuge_engine(datenbank.owner_url)
        try:
            _rueckweg(owner)
            with Session(owner) as sitzung:
                haushalt = roh_haushalt(sitzung)
                konten = [roh_konto(sitzung, haushalt) for _ in range(2)]
                roh_postings(
                    sitzung,
                    roh_buchung(sitzung, haushalt),
                    [(konten[0], "12.34"), (konten[1], "-12.34")],
                )
                _quelle(sitzung, person(sitzung, haushalt), "2026-12-24 12:00+00")
                _quelle(sitzung, person(sitzung, roh_haushalt(sitzung)), None)
                sitzung.commit()
            vorher = katalog(owner, "SELECT id, waehrung FROM konto ORDER BY id")
            postings = katalog(owner, "SELECT * FROM posting ORDER BY id")
            migriere(datenbank.owner_url)
            assert katalog(owner, "SELECT id, waehrung FROM konto ORDER BY id") == vorher
            assert katalog(owner, "SELECT * FROM posting ORDER BY id") == postings
            assert katalog(owner, zugestimmt) == [("2026-12-24",)]
            _rueckweg(owner)
            assert sorted(
                katalog(owner, "SELECT coalesce(ezb_seit::date::text, '-') FROM kursquelle")
            ) == [("-",), ("2026-12-24",)]
            migriere(datenbank.owner_url)
            assert katalog(owner, zugestimmt) == [("2026-12-24",)]
        finally:
            owner.dispose()


def test_rueckweg_nur_ohne_fremde_waehrung(admin_url: URL) -> None:
    with neue_testdatenbank(admin_url) as datenbank:
        owner = erzeuge_engine(datenbank.owner_url)
        try:
            with Session(owner) as sitzung:
                roh_konto(sitzung, roh_haushalt(sitzung), waehrung="USD")
                sitzung.commit()
            with pytest.raises(DBAPIError) as fehler:
                _rueckweg(owner)
            assert sqlstate(fehler.value) == "55000"
            assert katalog(owner, "SELECT version_num FROM alembic_version") == [(HEAD,)]
        finally:
            owner.dispose()
