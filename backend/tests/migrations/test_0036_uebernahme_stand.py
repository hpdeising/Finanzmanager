# SPDX-License-Identifier: AGPL-3.0-or-later
"""Migration 0036: Übernahme mit Stand (Fachkonzept Kap. 4.5, 5.3; E-65).

Geprüft werden die neue Art ``nebenforderung_unaufgeteilt``, die individuelle Reihenfolge mit
der Gruppe ``nebenforderung``, der Titel ohne Stelle und Aktenzeichen und der Rückweg. Alle
Daten sind erfunden.
"""

import uuid
from collections.abc import Callable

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
from tests.migrations.test_0003_verbindlichkeiten import akte
from tests.migrations.test_0008_dokumente import katalog, roh_akte
from tests.migrations.test_0028_titel import roh_titel


def roh_bestandteil(sitzung: Session, akte_id: uuid.UUID, art: str) -> uuid.UUID:
    """Bestandteil roh einfügen, mit eigenem Konto."""
    haushalt_id = sitzung.execute(
        text("SELECT haushalt_id FROM akte WHERE id = :a"), {"a": akte_id}
    ).scalar_one()
    konto_id = sitzung.execute(
        text(
            "INSERT INTO konto (haushalt_id, kontoart, rolle, bezeichnung)"
            " VALUES (:h, 'passiv', 'verbindlichkeiten.hauptforderung', 'NF') RETURNING id"
        ),
        {"h": haushalt_id},
    ).scalar_one()
    return sitzung.execute(
        text(
            "INSERT INTO bestandteil (akte_id, kennung, art, konto_id, ursprungsbetrag)"
            " VALUES (:a, :art, :art, :k, 100) RETURNING id"
        ),
        {"a": akte_id, "art": art, "k": konto_id},
    ).scalar_one()


def test_nicht_aufgeteilte_nebenforderung(session: Session) -> None:
    _, akte_id = akte(session)
    roh_bestandteil(session, akte_id, "nebenforderung_unaufgeteilt")


def test_unbekannte_art_weiter_abgelehnt(session: Session) -> None:
    _, akte_id = akte(session)
    with pytest.raises(DBAPIError) as fehler:
        roh_bestandteil(session, akte_id, "nebenforderung")
    assert constraint_name(fehler.value) == "ck_bestandteil_art"


@pytest.mark.parametrize(
    "reihenfolge",
    [
        ["hauptforderung", "zinsen", "kosten"],
        ["nebenforderung", "kosten", "zinsen", "hauptforderung"],
        ["kosten", "zinsen", "hauptforderung", "nebenforderung"],
    ],
    ids=["ohne", "vorn", "hinten"],
)
def test_reihenfolge_mit_nebenforderung(session: Session, reihenfolge: list[str]) -> None:
    akte(session, anrechnung="individuell", reihenfolge=reihenfolge)


@pytest.mark.parametrize(
    "reihenfolge",
    [
        ["nebenforderung", "zinsen", "hauptforderung"],
        ["nebenforderung", "kosten", "zinsen", "hauptforderung", "nebenforderung"],
        ["nebenforderung", "nebenforderung", "kosten", "zinsen", "hauptforderung"],
        ["kosten", "kosten", "zinsen", "hauptforderung"],
        ["kosten", "zinsen", "hauptforderung", "sonstiges"],
    ],
    ids=["ohne-kosten", "doppelt-hinten", "doppelt-vorn", "kosten-doppelt", "fremd"],
)
def test_reihenfolge_nennt_jede_gruppe_genau_einmal(
    session: Session, reihenfolge: list[str]
) -> None:
    with pytest.raises(DBAPIError) as fehler:
        akte(session, anrechnung="individuell", reihenfolge=reihenfolge)
    assert constraint_name(fehler.value) == "ck_akte_reihenfolge_gruppen"


def test_titel_ohne_stelle_und_aktenzeichen(owner_session: Session) -> None:
    akte_id = roh_akte(owner_session, roh_haushalt(owner_session))
    roh_titel(owner_session, akte_id, stelle=None, aktenzeichen=None)


@pytest.mark.parametrize("spalte", ["stelle", "aktenzeichen"])
def test_angabe_im_titel_weiter_in_form(owner_session: Session, spalte: str) -> None:
    akte_id = roh_akte(owner_session, roh_haushalt(owner_session))
    with pytest.raises(DBAPIError) as fehler:
        roh_titel(owner_session, akte_id, **{spalte: ""})
    assert constraint_name(fehler.value) == f"ck_titel_{spalte}"


def _rueckweg(owner: Engine) -> None:
    with owner.begin() as verbindung:
        command.downgrade(alembic_config(verbindung), "0035")


def test_rueckweg_ohne_neue_angaben(admin_url: URL) -> None:
    with neue_testdatenbank(admin_url) as datenbank:
        owner = erzeuge_engine(datenbank.owner_url)
        try:
            with Session(owner) as sitzung:
                roh_titel(sitzung, roh_akte(sitzung, roh_haushalt(sitzung)))
                sitzung.commit()
            _rueckweg(owner)
            assert katalog(
                owner,
                "SELECT is_nullable FROM information_schema.columns"
                " WHERE table_name = 'titel' AND column_name IN ('stelle', 'aktenzeichen')",
            ) == [("NO",), ("NO",)]
            migriere(datenbank.owner_url)
            assert katalog(owner, "SELECT version_num FROM alembic_version") == [(HEAD,)]
        finally:
            owner.dispose()


def _titel_ohne_stelle(sitzung: Session) -> None:
    roh_titel(sitzung, roh_akte(sitzung, roh_haushalt(sitzung)), stelle=None)


def _nebenforderung(sitzung: Session) -> None:
    roh_bestandteil(
        sitzung, roh_akte(sitzung, roh_haushalt(sitzung)), "nebenforderung_unaufgeteilt"
    )


def _reihenfolge(sitzung: Session) -> None:
    akte(
        sitzung,
        anrechnung="individuell",
        reihenfolge=["nebenforderung", "kosten", "zinsen", "hauptforderung"],
    )


@pytest.mark.parametrize(
    "anlegen",
    [_titel_ohne_stelle, _nebenforderung, _reihenfolge],
    ids=["titel", "nebenforderung", "reihenfolge"],
)
def test_rueckweg_bricht_ab_solange_neue_angaben_bestehen(
    admin_url: URL, anlegen: Callable[[Session], None]
) -> None:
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
