# SPDX-License-Identifier: AGPL-3.0-or-later
"""Migration 0013: Akte als irrtümlich angelegt schließen (Fachkonzept Kap. 6, E-46).

Geprüft wird die Sperre in der Datenbank, am Programm vorbei: Nach dem Ereignis
``akte_irrtuemlich`` nimmt die Akte keine Ereignisse, Bestandteile und Zinsregeln mehr an, und
das Ereignis selbst bleibt. Alle Daten sind erfunden.
"""

import uuid
from datetime import date
from decimal import Decimal
from typing import Any

import pytest
from alembic import command
from sqlalchemy import URL, Engine, text
from sqlalchemy.exc import DBAPIError
from sqlalchemy.orm import Session

from app.kern.db import erzeuge_engine
from app.kern.ledger import storniere
from app.module.verbindlichkeiten.akten import (
    erfasse_zahlung,
    lege_akte_an,
    lege_bestandteil_an,
    lege_glaeubiger_an,
)
from app.module.verbindlichkeiten.domain import Bestandteil, Bestandteilart, Zahlung
from tests.datenbank import (
    HEAD,
    alembic_config,
    constraint_name,
    leere_audit_log,
    migriere,
    neue_testdatenbank,
    person,
    roh_haushalt,
    roh_konto,
)

TRIGGER = (
    "ereignis_akte_irrtuemlich",
    "bestandteil_akte_irrtuemlich",
    "zinsregel_akte_irrtuemlich",
)
GESPERRT = "akte_irrtuemlich_gesperrt"


def katalog(engine: Engine, sql: str, **parameter: object) -> list[Any]:
    with engine.connect() as verbindung:
        return list(verbindung.execute(text(sql), parameter).all())


def gebuchte_akte(session: Session) -> uuid.UUID:
    """Akte mit einem Bestandteil und einer Zahlung, beides gebucht."""
    haushalt_id = roh_haushalt(session)
    eigentuemer_id = person(session, haushalt_id)
    glaeubiger_id = lege_glaeubiger_an(
        session, haushalt_id=haushalt_id, angelegt_von=eigentuemer_id, name="Muster Inkasso"
    )
    akte_id = lege_akte_an(
        session, haushalt_id=haushalt_id, eigentuemer_id=eigentuemer_id, glaeubiger_id=glaeubiger_id
    )
    lege_bestandteil_an(
        session,
        akte_id=akte_id,
        bestandteil=Bestandteil(
            kennung="hauptforderung", art=Bestandteilart.HAUPTFORDERUNG, betrag=Decimal("100.00")
        ),
    )
    erfasse_zahlung(
        session, akte_id=akte_id, zahlung=Zahlung(datum=date(2026, 3, 2), betrag=Decimal("10.00"))
    )
    session.flush()
    return akte_id


def offene_buchungen(session: Session, akte_id: uuid.UUID) -> list[uuid.UUID]:
    return list(
        session.scalars(
            text(
                "SELECT DISTINCT b.id FROM akte_konto ak"
                " JOIN posting p ON p.konto_id = ak.konto_id"
                " JOIN buchung b ON b.id = p.buchung_id"
                " WHERE ak.akte_id = :a AND b.storno_von IS NULL"
                " AND NOT EXISTS (SELECT 1 FROM buchung s WHERE s.storno_von = b.id)"
            ),
            {"a": akte_id},
        )
    )


def ereignis(session: Session, akte_id: uuid.UUID, typ: str) -> uuid.UUID:
    return session.execute(
        text(
            "INSERT INTO ereignis (akte_id, typ, datum) VALUES (:a, :typ, '2026-12-08')"
            " RETURNING id"
        ),
        {"a": akte_id, "typ": typ},
    ).scalar_one()


def irrtuemliche_akte(session: Session) -> tuple[uuid.UUID, uuid.UUID]:
    """Gebuchte Akte, alle Buchungen storniert, Ereignis ``akte_irrtuemlich`` erfasst."""
    akte_id = gebuchte_akte(session)
    ereignis(session, akte_id, "anerkenntnis")
    for buchung_id in offene_buchungen(session, akte_id):
        storniere(session, buchung_id=buchung_id)
    session.flush()
    return akte_id, ereignis(session, akte_id, "akte_irrtuemlich")


def gesperrt(session: Session, sql: str, **parameter: object) -> str | None:
    with pytest.raises(DBAPIError) as fehler, session.begin_nested():
        session.execute(text(sql), parameter)
    return constraint_name(fehler.value)


def test_nicht_mit_offenen_buchungen(session: Session) -> None:
    akte_id = gebuchte_akte(session)
    assert len(offene_buchungen(session, akte_id)) == 2
    assert (
        gesperrt(
            session,
            "INSERT INTO ereignis (akte_id, typ, datum) VALUES (:a, 'akte_irrtuemlich', now())",
            a=akte_id,
        )
        == "akte_irrtuemlich_offene_buchungen"
    )


def test_nicht_solange_eine_buchung_offen_ist(session: Session) -> None:
    akte_id = gebuchte_akte(session)
    storniere(session, buchung_id=offene_buchungen(session, akte_id)[0])
    session.flush()
    assert (
        gesperrt(
            session,
            "INSERT INTO ereignis (akte_id, typ, datum) VALUES (:a, 'akte_irrtuemlich', now())",
            a=akte_id,
        )
        == "akte_irrtuemlich_offene_buchungen"
    )


def test_nach_storno_aller_buchungen_moeglich(session: Session) -> None:
    akte_id, ereignis_id = irrtuemliche_akte(session)
    assert offene_buchungen(session, akte_id) == []
    assert ereignis_id is not None


def test_keine_weiteren_ereignisse(session: Session) -> None:
    akte_id, _ = irrtuemliche_akte(session)
    for typ in ("anerkenntnis", "akte_geschlossen", "akte_irrtuemlich"):
        assert (
            gesperrt(
                session,
                "INSERT INTO ereignis (akte_id, typ, datum) VALUES (:a, :typ, now())",
                a=akte_id,
                typ=typ,
            )
            == GESPERRT
        ), typ


def test_ereignis_akte_irrtuemlich_bleibt(session: Session) -> None:
    _, ereignis_id = irrtuemliche_akte(session)
    assert gesperrt(session, "DELETE FROM ereignis WHERE id = :e", e=ereignis_id) == GESPERRT
    assert (
        gesperrt(session, "UPDATE ereignis SET datum = '2026-01-01' WHERE id = :e", e=ereignis_id)
        == GESPERRT
    )
    assert (
        gesperrt(session, "UPDATE ereignis SET typ = 'anerkenntnis' WHERE id = :e", e=ereignis_id)
        == GESPERRT
    )


def test_fruehere_ereignisse_bleiben(session: Session) -> None:
    akte_id, ereignis_id = irrtuemliche_akte(session)
    frueher = session.scalars(
        text("SELECT id FROM ereignis WHERE akte_id = :a AND id <> :e AND buchung_id IS NULL"),
        {"a": akte_id, "e": ereignis_id},
    ).one()
    assert gesperrt(session, "DELETE FROM ereignis WHERE id = :e", e=frueher) == GESPERRT


def test_ereignis_nicht_in_die_akte_verschieben(session: Session) -> None:
    akte_id, _ = irrtuemliche_akte(session)
    andere = gebuchte_akte(session)
    fremd = ereignis(session, andere, "anerkenntnis")
    assert (
        gesperrt(session, "UPDATE ereignis SET akte_id = :a WHERE id = :e", a=akte_id, e=fremd)
        == GESPERRT
    )


def test_keine_weiteren_bestandteile(session: Session) -> None:
    akte_id, _ = irrtuemliche_akte(session)
    haushalt_id = session.scalar(text("SELECT haushalt_id FROM akte WHERE id = :a"), {"a": akte_id})
    assert haushalt_id is not None
    konto_id = roh_konto(session, haushalt_id)
    assert (
        gesperrt(
            session,
            "INSERT INTO bestandteil (akte_id, kennung, art, konto_id, ursprungsbetrag)"
            " VALUES (:a, 'kosten_neu', 'kosten_vollstreckung', :k, 5)",
            a=akte_id,
            k=konto_id,
        )
        == GESPERRT
    )


def test_bestandteile_unveraenderlich(session: Session) -> None:
    akte_id, _ = irrtuemliche_akte(session)
    assert (
        gesperrt(
            session,
            "UPDATE bestandteil SET faellig_am = '2026-01-01' WHERE akte_id = :a",
            a=akte_id,
        )
        == GESPERRT
    )


def test_keine_zinsregeln(session: Session) -> None:
    akte_id, _ = irrtuemliche_akte(session)
    bestandteil_id = session.scalar(
        text("SELECT id FROM bestandteil WHERE akte_id = :a"), {"a": akte_id}
    )
    assert (
        gesperrt(
            session,
            "INSERT INTO zinsregel (bestandteil_id, typ) VALUES (:b, 'keine')",
            b=bestandteil_id,
        )
        == GESPERRT
    )


def test_zinsregeln_unveraenderlich(session: Session) -> None:
    haushalt_id = roh_haushalt(session)
    eigentuemer_id = person(session, haushalt_id)
    glaeubiger_id = lege_glaeubiger_an(
        session, haushalt_id=haushalt_id, angelegt_von=eigentuemer_id, name="Muster Inkasso"
    )
    akte_id = lege_akte_an(
        session, haushalt_id=haushalt_id, eigentuemer_id=eigentuemer_id, glaeubiger_id=glaeubiger_id
    )
    lege_bestandteil_an(
        session,
        akte_id=akte_id,
        bestandteil=Bestandteil(
            kennung="hauptforderung", art=Bestandteilart.HAUPTFORDERUNG, betrag=Decimal("50.00")
        ),
    )
    bestandteil_id = session.scalar(
        text("SELECT id FROM bestandteil WHERE akte_id = :a"), {"a": akte_id}
    )
    session.execute(
        text("INSERT INTO zinsregel (bestandteil_id, typ) VALUES (:b, 'keine')"),
        {"b": bestandteil_id},
    )
    for buchung_id in offene_buchungen(session, akte_id):
        storniere(session, buchung_id=buchung_id)
    session.flush()
    ereignis(session, akte_id, "akte_irrtuemlich")
    assert (
        gesperrt(
            session, "UPDATE zinsregel SET bis = NULL WHERE bestandteil_id = :b", b=bestandteil_id
        )
        == GESPERRT
    )
    assert (
        gesperrt(session, "DELETE FROM zinsregel WHERE bestandteil_id = :b", b=bestandteil_id)
        == GESPERRT
    )


def test_andere_akten_unberuehrt(session: Session) -> None:
    irrtuemliche_akte(session)
    andere = gebuchte_akte(session)
    ereignis_id = ereignis(session, andere, "anerkenntnis")
    session.execute(text("DELETE FROM ereignis WHERE id = :e"), {"e": ereignis_id})
    session.flush()


def test_trigger_feuern_immer(owner_engine: Engine) -> None:
    zeilen = katalog(
        owner_engine,
        "SELECT tgname, tgenabled FROM pg_trigger WHERE tgname = ANY(:namen) ORDER BY tgname",
        namen=list(TRIGGER),
    )
    assert zeilen == [(name, "A") for name in sorted(TRIGGER)]


def test_rueckweg(admin_url: URL) -> None:
    with neue_testdatenbank(admin_url) as datenbank:
        owner = erzeuge_engine(datenbank.owner_url)
        try:
            leere_audit_log(owner)
            with owner.begin() as verbindung:
                command.downgrade(alembic_config(verbindung), "0012")
            assert katalog(
                owner,
                "SELECT count(*) FROM pg_trigger WHERE tgname = ANY(:namen)",
                namen=list(TRIGGER),
            ) == [(0,)]
            assert katalog(
                owner,
                "SELECT count(*) FROM pg_proc WHERE proname LIKE 'verbindlichkeiten_%irrtuemlich%'",
            ) == [(0,)]
            migriere(datenbank.owner_url)
            assert katalog(owner, "SELECT version_num FROM alembic_version") == [(HEAD,)]
        finally:
            owner.dispose()
