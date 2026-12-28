# SPDX-License-Identifier: AGPL-3.0-or-later
"""Migration 0048: Tabellen des Depots (Fachkonzept Kap. 4.5, 11.1; E-71).

Geprüft werden die Regeln der Tabellen, die Rechte der Laufzeitrolle, die Trigger und der
Rückweg. Alle Daten sind erfunden.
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
    roh_buchung,
    roh_haushalt,
    roh_konto,
    sqlstate,
)
from tests.migrations.test_0008_dokumente import RECHTE, katalog
from tests.migrations.test_0043_konten import TEXT, einfuegen

TABELLEN = {
    # Mit den Spalten aus Migration 0062.
    "depot": (False, "anteil_grenze bank geschlossen_am name schluesselversion ziel_monat"),
    "wertpapier": (True, "art isin name schluesselversion"),
    "depot_vorgang": (False, "buchung_id merkmal notiz schluesselversion storniert_am"),
    # Mit den Spalten aus den Migrationen 0051, 0053, 0054 und 0061.
    "kurs": (
        True,
        "abgerufen eigener_kurs herkunft kurs quelle_kurs quelle_waehrung referenz_tag referenzkurs"
        " umrechnung_vorlaeufig vorlaeufig",
    ),
    "sparplan": (True, "beginn betrag ende rhythmus wertpapier_id"),
}


class Anlage:
    """Haushalt, Eigentümer, Depot und Wertpapier als rohe Zeilen."""

    def __init__(self, sitzung: Session) -> None:
        self.sitzung = sitzung
        self.haushalt = roh_haushalt(sitzung)
        self.eigentuemer = person(sitzung, self.haushalt)
        self.depot = self.neu("depot", konto_id=roh_konto(sitzung, self.haushalt, "depot.x"))
        self.papier = self.neu("wertpapier", isin="ZZ00TESTWLT0", art="etf")

    def neu(self, tabelle: str, **werte: object) -> uuid.UUID:
        gemeinsam = {
            "haushalt_id": self.haushalt,
            "eigentuemer_id": self.eigentuemer,
            "name": TEXT,
            "schluesselversion": 1,
        }
        return einfuegen(self.sitzung, tabelle, gemeinsam | werte)

    def vorgang(self, **werte: object) -> uuid.UUID:
        grund = {
            "depot_id": self.depot,
            "wertpapier_id": self.papier,
            "art": "kauf",
            "tag": "2025-01-02",
            "laufnummer": 1,
            "stueck": 1,
            "betrag": 5,
            "gebuehr": 0,
            "steuer": 0,
        }
        return einfuegen(self.sitzung, "depot_vorgang", grund | werte)


@pytest.fixture
def anlage(owner_engine: Engine) -> Iterator[Anlage]:
    with Session(owner_engine) as sitzung:
        yield Anlage(sitzung)
        sitzung.rollback()


@pytest.mark.parametrize(
    ("werte", "constraint"),
    [
        ({"stueck": None}, "stueck"),
        ({"stueck": 0}, "stueck"),
        ({"betrag": None}, "betrag"),
        ({"gebuehr": -1}, "gebuehr"),
        ({"art": "ausbuchung", "betrag": None, "steuer": 1}, "steuer"),
        ({"art": "teilung", "stueck": None, "betrag": None}, "verhaeltnis"),
        ({"einstand": 1}, "nur_einbuchung"),
        ({"wertpapier_id": None}, "wertpapier"),
        ({"umrechnungskurs": 1}, "fremdwaehrung"),
        ({"notiz": TEXT}, "texte_version"),
        ({"merkmal": TEXT}, "texte_version"),
        ({"schluesselversion": 1}, "texte_version"),
    ],
)
def test_regeln_des_vorgangs(anlage: Anlage, werte: dict[str, object], constraint: str) -> None:
    anlage.vorgang()
    with pytest.raises(DBAPIError) as fehler:
        anlage.vorgang(laufnummer=2, **werte)
    assert constraint_name(fehler.value) == f"ck_depot_vorgang_{constraint}"


def test_laufnummer_unter_geltenden_einmal(anlage: Anlage) -> None:
    erster = anlage.vorgang()
    anlage.sitzung.execute(
        text("UPDATE depot_vorgang SET storniert_am = now() WHERE id = :id"), {"id": erster}
    )
    anlage.vorgang()
    with pytest.raises(DBAPIError) as fehler:
        anlage.vorgang()
    assert constraint_name(fehler.value) == "uq_depot_vorgang_laufnummer"


def test_storno_bleibt(anlage: Anlage) -> None:
    vorgang = anlage.vorgang()
    anlage.sitzung.execute(
        text("UPDATE depot_vorgang SET storniert_am = now() WHERE id = :id"), {"id": vorgang}
    )
    with pytest.raises(DBAPIError) as fehler:
        anlage.sitzung.execute(
            text("UPDATE depot_vorgang SET storniert_am = NULL WHERE id = :id"), {"id": vorgang}
        )
    assert constraint_name(fehler.value) == "depot_vorgang_storno_bleibt"


def test_alles_gehoert_zusammen(anlage: Anlage) -> None:
    """Wertpapier, Buchung und Konto eines anderen Haushalts lehnt die Datenbank ab."""
    fremd = Anlage(anlage.sitzung)
    buchung = roh_buchung(anlage.sitzung, fremd.haushalt)
    konto = roh_konto(anlage.sitzung, fremd.haushalt, "depot.y")
    sparplan: dict[str, object] = {
        "depot_id": anlage.depot,
        "wertpapier_id": fremd.papier,
        "betrag": 1,
        "rhythmus": "monatlich",
        "beginn": "2025-01-01",
    }
    versuche: list[Callable[[], uuid.UUID]] = [
        lambda: anlage.vorgang(wertpapier_id=fremd.papier),
        lambda: anlage.vorgang(buchung_id=buchung),
        lambda: anlage.neu("depot", konto_id=konto),
        lambda: einfuegen(anlage.sitzung, "sparplan", sparplan),
    ]
    for versuch in versuche:
        with pytest.raises(DBAPIError) as fehler, anlage.sitzung.begin_nested():
            versuch()
        assert sqlstate(fehler.value) == "23503"


@pytest.mark.parametrize("tabelle", sorted(TABELLEN))
def test_rechte_der_laufzeitrolle(owner_engine: Engine, tabelle: str) -> None:
    """Löschbar ist nur, was keine Buchung trägt; Eigentümer und Haushalt bleiben fest."""
    loeschbar, aenderbar = TABELLEN[tabelle]
    for recht in RECHTE:
        zeilen = katalog(
            owner_engine,
            "SELECT has_table_privilege(:rolle, :tabelle, :recht)",
            rolle=APP_ROLE,
            tabelle=f"public.{tabelle}",
            recht=recht,
        )
        erlaubt = recht in {"SELECT", "INSERT"} or (recht == "DELETE" and loeschbar)
        assert zeilen == [(erlaubt,)], recht
    spalten = katalog(
        owner_engine,
        "SELECT attname FROM pg_attribute WHERE attrelid = CAST(:tabelle AS regclass)"
        " AND attnum > 0 AND NOT attisdropped"
        " AND has_column_privilege(:rolle, attrelid, attnum, 'UPDATE') ORDER BY attname",
        rolle=APP_ROLE,
        tabelle=f"public.{tabelle}",
    )
    assert [spalte for (spalte,) in spalten] == sorted(aenderbar.split())


def _rueckweg(owner: Engine) -> None:
    with owner.begin() as verbindung:
        command.downgrade(alembic_config(verbindung), "0047")


def test_rueckweg(admin_url: URL) -> None:
    """Leer geht der Rückweg, mit einem Depot bricht er ab."""
    with neue_testdatenbank(admin_url) as datenbank:
        owner = erzeuge_engine(datenbank.owner_url)
        try:
            _rueckweg(owner)
            assert katalog(
                owner,
                "SELECT count(*) FROM information_schema.tables WHERE table_schema = 'public'"
                " AND table_name IN ('depot', 'wertpapier', 'depot_vorgang', 'kurs', 'sparplan')",
            ) == [(0,)]
            assert katalog(owner, "SELECT count(*) FROM pg_proc WHERE proname LIKE 'depot%'") == [
                (0,)
            ]
            migriere(datenbank.owner_url)
            with Session(owner) as sitzung:
                Anlage(sitzung)
                sitzung.commit()
            with pytest.raises(DBAPIError) as fehler:
                _rueckweg(owner)
            assert sqlstate(fehler.value) == "55000"
            assert katalog(owner, "SELECT version_num FROM alembic_version") == [(HEAD,)]
        finally:
            owner.dispose()
