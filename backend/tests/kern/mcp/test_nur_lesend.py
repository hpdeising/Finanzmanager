# SPDX-License-Identifier: AGPL-3.0-or-later
"""Sicherheitsprüfung S4: Kein Werkzeug ändert eine fachliche Tabelle (Kap. 11.1; M9c, E-64).

Der Test lädt alle Module wie der Server selbst und ruft jedes angemeldete Werkzeug mit jedem
seiner Beispiele auf. Vorher und nachher vergleicht er den Bestand:

- die Zähler eingefügter, geänderter und gelöschter Zeilen der laufenden Transaktion
  (``pg_stat_xact_user_tables``), für alle Tabellen, auch solche, die die Laufzeitrolle nicht
  lesen darf;
- den Inhalt jeder Tabelle, die sie lesen darf.

Erlaubt sind nur neue Zeilen in ``audit_log`` und ``vorschlag``. Ein Werkzeug ohne Beispiel lässt
das Register nicht zu; ein neues Werkzeug läuft so ohne weiteres Zutun durch diesen Test.

Damit die Werkzeuge der Akten Beispiele haben, besitzt die Person die Beispielakte des Moduls
Verbindlichkeiten, und damit das Werkzeug ``liquiditaet`` einen Stand mit Notiz liest, einen
Liquiditätsstand (erfundene Daten).

Dazu liest kein Werkzeug eine Tabelle der Module Konten, Forderungen und Depot oder der
Liquiditätsrechnung (Kap. 11.1); der Chat nutzt dieselben Werkzeuge. Geprüft wird jede
Datenbankabfrage während eines Aufrufs.
"""

import re
from collections.abc import Generator
from contextlib import contextmanager
from datetime import date
from decimal import Decimal
from typing import Final

import pytest
from sqlalchemy import Engine, event, text
from sqlalchemy.orm import Session, sessionmaker

from app.kern.audit import handle_als
from app.kern.db import Basis
from app.kern.mcp import REGISTER
from app.kern.module import lade_module
from app.kern.sicherheit import schluesselbund_des_benutzers
from app.kern.sicherheit.person import person
from app.module.liquiditaet.staende import Standangaben, lege_stand_an
from app.module.verbindlichkeiten.beispiel import lege_beispielakte_an
from tests.kern.mcp.conftest import Freigeschaltet, oeffne, rufe, text_von

ERLAUBT: Final = frozenset({"audit_log", "vorschlag"})

OHNE_ZUGRIFF: Final = ("konten", "forderungen", "depot", "liquiditaet")
LESBAR: Final = frozenset({"liquiditaetsstand"})
"""Die Stände bleiben für den MCP-Server lesbar (Kap. 11.1)."""

Zaehler = dict[str, tuple[int, int, int]]


@pytest.fixture(autouse=True, scope="module")
def module_geladen() -> None:
    lade_module()


@pytest.fixture
def mit_akte(fabrik: sessionmaker[Session], zugang: Freigeschaltet) -> Freigeschaltet:
    with fabrik() as session:
        lege_beispielakte_an(session, haushalt_id=zugang.haushalt_id)
        handle_als(session, zugang.benutzer_id)
        lege_stand_an(
            session,
            person=person(session, zugang.benutzer_id),
            bund=schluesselbund_des_benutzers(session, zugang.benutzer_id, zugang.dek),
            angaben=Standangaben(
                stichtag=date(2026, 11, 30),
                pfaendbares_einkommen=Decimal("120.50"),
                notiz="Erfundene Notiz.",
            ),
        )
        session.commit()
    return zugang


def _zaehler(session: Session) -> Zaehler:
    zeilen = session.execute(
        text(
            "SELECT relname, n_tup_ins, n_tup_upd, n_tup_del"
            " FROM pg_stat_xact_user_tables WHERE schemaname = 'public'"
        )
    ).all()
    return {
        str(name): (int(ein), int(geaendert), int(geloescht))
        for name, ein, geaendert, geloescht in zeilen
    }


def _inhalte(session: Session) -> dict[str, str]:
    """Prüfsumme des Inhalts jeder Tabelle, die die Laufzeitrolle lesen darf."""
    tabellen = session.scalars(
        text(
            "SELECT c.relname FROM pg_class c JOIN pg_namespace n ON n.oid = c.relnamespace"
            " WHERE n.nspname = 'public' AND c.relkind IN ('r', 'p')"
            " AND has_table_privilege(c.oid, 'SELECT') ORDER BY c.relname"
        )
    ).all()
    inhalte: dict[str, str] = {}
    for tabelle in tabellen:
        if tabelle in ERLAUBT:
            continue
        # Tabellenname aus pg_class, kein Eingabewert.
        abfrage = f"SELECT md5(coalesce(string_agg(t::text, '|' ORDER BY t::text), '')) FROM public.\"{tabelle}\" t"  # noqa: E501, S608
        inhalte[tabelle] = str(session.scalar(text(abfrage)))
    return inhalte


def _bestand(fabrik: sessionmaker[Session]) -> tuple[Zaehler, dict[str, str]]:
    with fabrik() as session:
        return _zaehler(session), _inhalte(session)


def test_jedes_werkzeug_hat_ein_beispiel(
    fabrik: sessionmaker[Session], mit_akte: Freigeschaltet
) -> None:
    assert REGISTER.werkzeuge(), "Kein Werkzeug angemeldet"
    with fabrik() as session:
        eigene = person(session, mit_akte.benutzer_id)
        for werkzeug in REGISTER.werkzeuge():
            assert werkzeug.beispiele(session, eigene), werkzeug.name


def test_kein_werkzeug_aendert_eine_fachliche_tabelle(
    fabrik: sessionmaker[Session], mit_akte: Freigeschaltet
) -> None:
    verbindung = oeffne(fabrik, mit_akte.token)
    with fabrik() as session:
        eigene = person(session, mit_akte.benutzer_id)
        aufrufe = [
            (werkzeug.name, dict(beispiel))
            for werkzeug in REGISTER.werkzeuge()
            for beispiel in werkzeug.beispiele(session, eigene)
        ]

    for name, argumente in aufrufe:
        zaehler_vorher, inhalte_vorher = _bestand(fabrik)
        ergebnis = rufe(verbindung, name, argumente)
        zaehler_nachher, inhalte_nachher = _bestand(fabrik)

        assert not ergebnis.is_error, f"{name}: {text_von(ergebnis)}"
        geaendert = {
            tabelle
            for tabelle in zaehler_vorher.keys() | zaehler_nachher.keys()
            if zaehler_vorher.get(tabelle) != zaehler_nachher.get(tabelle)
        }
        assert geaendert <= ERLAUBT, f"{name} ändert {sorted(geaendert - ERLAUBT)}"
        for tabelle in geaendert:
            # Auch in den erlaubten Tabellen nur neue Zeilen, nichts geändert oder gelöscht.
            _, upd_vorher, del_vorher = zaehler_vorher.get(tabelle, (0, 0, 0))
            _, upd_nachher, del_nachher = zaehler_nachher[tabelle]
            assert (upd_nachher, del_nachher) == (upd_vorher, del_vorher), name
        assert inhalte_nachher == inhalte_vorher, name


def _gesperrte_tabellen() -> frozenset[str]:
    """Tabellen aller Modelle dieser Module; neue kommen von selbst dazu."""
    anfaenge = tuple(f"app.module.{name}." for name in OHNE_ZUGRIFF)
    return frozenset(
        str(mapper.local_table.description)
        for mapper in Basis.registry.mappers
        if mapper.class_.__module__.startswith(anfaenge)
    )


@contextmanager
def _abfragen() -> Generator[list[str]]:
    """Jede Anweisung an die Datenbank, solange der Block läuft."""
    gesammelt: list[str] = []

    def merke(_verbindung: object, _cursor: object, anweisung: str, *_: object) -> None:
        gesammelt.append(anweisung)

    event.listen(Engine, "before_cursor_execute", merke)
    try:
        yield gesammelt
    finally:
        event.remove(Engine, "before_cursor_execute", merke)


def _genannt(abfragen: list[str], tabellen: frozenset[str]) -> set[str]:
    """Tabellen nach FROM, JOIN, INTO oder UPDATE oder vor einem Spaltennamen."""
    muster = re.compile(r"\b(?:FROM|JOIN|INTO|UPDATE)\s+(\w+)|\b(\w+)\.\w", re.IGNORECASE)
    return {name for a in abfragen for m in muster.findall(a) for name in m if name in tabellen}


def test_kein_werkzeug_liest_konten_liquiditaetsrechnung_forderungen_oder_depot(
    fabrik: sessionmaker[Session], mit_akte: Freigeschaltet
) -> None:
    gesperrt = _gesperrte_tabellen() - LESBAR
    assert {"umsatz", "forderung", "liquiditaet_posten"} <= gesperrt
    assert {"depot", "kurs", "kursquelle", "kurs_kennung"} <= gesperrt
    verbindung = oeffne(fabrik, mit_akte.token)
    with fabrik() as session:
        eigene = person(session, mit_akte.benutzer_id)
        aufrufe = [
            (w.name, dict(b)) for w in REGISTER.werkzeuge() for b in w.beispiele(session, eigene)
        ]

    gelesen: list[str] = []
    for name, argumente in aufrufe:
        with _abfragen() as abfragen:
            ergebnis = rufe(verbindung, name, argumente)
        assert not ergebnis.is_error, name
        assert _genannt(abfragen, gesperrt) == set(), name
        gelesen += abfragen
    # Gegenprobe: Der Test sieht die Abfragen der Werkzeuge.
    assert _genannt(gelesen, frozenset({"akte", *LESBAR})) == {"akte", *LESBAR}


def test_der_test_erkennt_eine_aenderung(
    fabrik: sessionmaker[Session], zugang: Freigeschaltet
) -> None:
    """Gegenprobe: Eine Änderung an einer fachlichen Tabelle fällt in beiden Vergleichen auf."""
    zaehler_vorher, inhalte_vorher = _bestand(fabrik)
    with fabrik() as session:
        handle_als(session, zugang.benutzer_id)
        session.execute(
            text("UPDATE benutzer SET heimnetz_gesperrt_bis = now() WHERE id = :id"),
            {"id": zugang.benutzer_id},
        )
        session.commit()
    zaehler_nachher, inhalte_nachher = _bestand(fabrik)

    assert zaehler_nachher["benutzer"] != zaehler_vorher["benutzer"]
    assert inhalte_nachher["benutzer"] != inhalte_vorher["benutzer"]
