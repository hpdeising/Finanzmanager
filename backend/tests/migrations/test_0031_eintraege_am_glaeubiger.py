# SPDX-License-Identifier: AGPL-3.0-or-later
"""Migration 0031: Einträge und Dokumente am Gläubiger (Fachkonzept Kap. 4.5, 11.1; E-57).

Geprüft werden die Regeln für Ereignisse ohne Akte, die Tabelle ``glaeubiger_dokument``, die
Prüfung der Belege durch den Trigger, die Rechte der Laufzeitrolle und der Rückweg. Die
Datenbank sieht nur Bytes; ob ein Text sich öffnen lässt, prüft sie nicht. Alle Daten sind
erfunden.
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
from tests.migrations.test_0008_dokumente import (
    RECHTE,
    anzahl,
    belegen,
    katalog,
    roh_akte,
    roh_dokument,
    roh_ereignis,
    zuordnen,
)

TEXT = bytes(40)  # Platzhalter für Nonce, Chiffrat und Tag


def roh_glaeubiger(sitzung: Session, haushalt_id: uuid.UUID) -> uuid.UUID:
    return sitzung.execute(
        text(
            "INSERT INTO glaeubiger (haushalt_id, angelegt_von, name)"
            " VALUES (:h, :b, 'Beispiel Inkasso') RETURNING id"
        ),
        {"h": haushalt_id, "b": person(sitzung, haushalt_id)},
    ).scalar_one()


def eintrag(
    sitzung: Session,
    *,
    glaeubiger: uuid.UUID | None,
    eigentuemer: uuid.UUID | None,
    akte: uuid.UUID | None = None,
    typ: str = "schriftverkehr",
) -> uuid.UUID:
    """Ereignis roh einfügen; ohne Weiteres ein Schriftverkehr am Gläubiger."""
    schriftverkehr = typ == "schriftverkehr"
    return sitzung.execute(
        text(
            "INSERT INTO ereignis (akte_id, glaeubiger_id, eigentuemer_id, typ, datum, details,"
            " text, schluesselversion)"
            " VALUES (:a, :g, :e, :typ, '2026-04-02', CAST(:details AS jsonb), :text, :version)"
            " RETURNING id"
        ),
        {
            "a": akte,
            "g": glaeubiger,
            "e": eigentuemer,
            "typ": typ,
            "details": '{"richtung": "eingehend"}' if schriftverkehr else "{}",
            "text": TEXT if schriftverkehr else None,
            "version": 1 if schriftverkehr else None,
        },
    ).scalar_one()


def am_glaeubiger(
    sitzung: Session, glaeubiger: uuid.UUID, dokument: uuid.UUID, eigentuemer: uuid.UUID
) -> None:
    sitzung.execute(
        text(
            "INSERT INTO glaeubiger_dokument (glaeubiger_id, dokument_id, eigentuemer_id)"
            " VALUES (:g, :d, :e)"
        ),
        {"g": glaeubiger, "d": dokument, "e": eigentuemer},
    )


@pytest.fixture
def sitzung(owner_engine: Engine) -> Iterator[Session]:
    with Session(owner_engine) as sitzung:
        yield sitzung
        sitzung.rollback()


@pytest.fixture
def haushalt(sitzung: Session) -> uuid.UUID:
    return roh_haushalt(sitzung)


@pytest.fixture
def glaeubiger(sitzung: Session, haushalt: uuid.UUID) -> uuid.UUID:
    return roh_glaeubiger(sitzung, haushalt)


def test_schriftverkehr_am_glaeubiger_ohne_akte(
    sitzung: Session, haushalt: uuid.UUID, glaeubiger: uuid.UUID
) -> None:
    ereignis = eintrag(sitzung, glaeubiger=glaeubiger, eigentuemer=person(sitzung, haushalt))
    zeile = sitzung.execute(
        text("SELECT akte_id, glaeubiger_id FROM ereignis WHERE id = :e"), {"e": ereignis}
    ).one()
    assert tuple(zeile) == (None, glaeubiger)


@pytest.mark.parametrize(
    ("angaben", "regel"),
    [
        ({"mit_akte": True}, "ck_ereignis_akte_oder_glaeubiger"),
        ({"glaeubiger": False, "eigentuemer": False}, "ck_ereignis_akte_oder_glaeubiger"),
        ({"eigentuemer": False}, "ck_ereignis_eigentuemer_am_glaeubiger"),
        ({"typ": "anerkenntnis"}, "ck_ereignis_ohne_akte_nur_schriftverkehr"),
    ],
    ids=["akte-und-glaeubiger", "weder-noch", "ohne-eigentuemer", "anderer-typ"],
)
def test_regeln_fuer_eintraege_am_glaeubiger(
    sitzung: Session,
    haushalt: uuid.UUID,
    glaeubiger: uuid.UUID,
    angaben: dict[str, object],
    regel: str,
) -> None:
    akte = roh_akte(sitzung, haushalt) if angaben.get("mit_akte") else None
    with pytest.raises(DBAPIError) as fehler:
        eintrag(
            sitzung,
            akte=akte,
            glaeubiger=glaeubiger if angaben.get("glaeubiger", True) else None,
            eigentuemer=person(sitzung, haushalt) if angaben.get("eigentuemer", True) else None,
            typ=str(angaben.get("typ", "schriftverkehr")),
        )
    assert sqlstate(fehler.value) == "23514"
    assert constraint_name(fehler.value) == regel


def test_ereignis_der_akte_hat_keinen_eigentuemer(sitzung: Session, haushalt: uuid.UUID) -> None:
    with pytest.raises(DBAPIError) as fehler:
        eintrag(
            sitzung,
            akte=roh_akte(sitzung, haushalt),
            glaeubiger=None,
            eigentuemer=person(sitzung, haushalt),
        )
    assert constraint_name(fehler.value) == "ck_ereignis_eigentuemer_am_glaeubiger"


def test_eigentuemer_aus_dem_haushalt_des_glaeubigers(
    sitzung: Session, glaeubiger: uuid.UUID
) -> None:
    fremd = person(sitzung, roh_haushalt(sitzung))
    with pytest.raises(DBAPIError) as fehler:
        eintrag(sitzung, glaeubiger=glaeubiger, eigentuemer=fremd)
    assert sqlstate(fehler.value) == "23503"
    assert constraint_name(fehler.value) == "ereignis_eigentuemer_haushalt"


@pytest.mark.parametrize("spalte", ["glaeubiger_id", "eigentuemer_id", "akte_id"])
def test_zuordnung_eines_ereignisses_aendert_sich_nie(
    sitzung: Session, haushalt: uuid.UUID, glaeubiger: uuid.UUID, spalte: str
) -> None:
    ich = person(sitzung, haushalt)
    ereignis = eintrag(sitzung, glaeubiger=glaeubiger, eigentuemer=ich)
    neu = {
        "glaeubiger_id": roh_glaeubiger(sitzung, haushalt),
        "eigentuemer_id": ich,
        "akte_id": roh_akte(sitzung, haushalt),
    }[spalte]
    if spalte == "eigentuemer_id":
        neu = sitzung.execute(
            text(
                "INSERT INTO benutzer (haushalt_id, anmeldename, passwort_hash)"
                " VALUES (:h, 'zweite', '$argon2id$attrappe') RETURNING id"
            ),
            {"h": haushalt},
        ).scalar_one()
    with pytest.raises(DBAPIError) as fehler:
        sitzung.execute(
            text(f"UPDATE ereignis SET {spalte} = :n WHERE id = :e"),  # noqa: S608
            {"n": neu, "e": ereignis},
        )
    assert constraint_name(fehler.value) == "ereignis_zuordnung_fest"


def test_ereignis_der_akte_bleibt_bei_seiner_akte(sitzung: Session, haushalt: uuid.UUID) -> None:
    ereignis = roh_ereignis(sitzung, roh_akte(sitzung, haushalt))
    with pytest.raises(DBAPIError) as fehler:
        sitzung.execute(
            text("UPDATE ereignis SET akte_id = :a WHERE id = :e"),
            {"a": roh_akte(sitzung, haushalt), "e": ereignis},
        )
    assert constraint_name(fehler.value) == "ereignis_zuordnung_fest"


def test_text_und_datum_lassen_sich_aendern(
    sitzung: Session, haushalt: uuid.UUID, glaeubiger: uuid.UUID
) -> None:
    ereignis = eintrag(sitzung, glaeubiger=glaeubiger, eigentuemer=person(sitzung, haushalt))
    sitzung.execute(
        text(
            "UPDATE ereignis SET text = :t, schluesselversion = 2, datum = '2026-04-03'"
            " WHERE id = :e"
        ),
        {"t": bytes(41), "e": ereignis},
    )


def test_dokument_am_glaeubiger_mit_beleg(
    sitzung: Session, haushalt: uuid.UUID, glaeubiger: uuid.UUID
) -> None:
    ich = person(sitzung, haushalt)
    dokument = roh_dokument(sitzung, haushalt)
    am_glaeubiger(sitzung, glaeubiger, dokument, ich)
    ereignis = eintrag(sitzung, glaeubiger=glaeubiger, eigentuemer=ich)
    belegen(sitzung, None, ereignis, dokument)  # type: ignore[arg-type]
    sitzung.execute(text("DELETE FROM dokument WHERE id = :d"), {"d": dokument})
    assert (anzahl(sitzung, "glaeubiger_dokument"), anzahl(sitzung, "ereignis_beleg")) == (0, 0)
    assert anzahl(sitzung, "ereignis") == 1


def test_mit_dem_eintrag_verschwindet_sein_beleg(
    sitzung: Session, haushalt: uuid.UUID, glaeubiger: uuid.UUID
) -> None:
    ich = person(sitzung, haushalt)
    dokument = roh_dokument(sitzung, haushalt)
    am_glaeubiger(sitzung, glaeubiger, dokument, ich)
    ereignis = eintrag(sitzung, glaeubiger=glaeubiger, eigentuemer=ich)
    belegen(sitzung, None, ereignis, dokument)  # type: ignore[arg-type]
    sitzung.execute(text("DELETE FROM ereignis WHERE id = :e"), {"e": ereignis})
    assert (anzahl(sitzung, "glaeubiger_dokument"), anzahl(sitzung, "ereignis_beleg")) == (1, 0)


def test_dokument_nie_an_akte_und_glaeubiger(
    sitzung: Session, haushalt: uuid.UUID, glaeubiger: uuid.UUID
) -> None:
    ich = person(sitzung, haushalt)
    akte = roh_akte(sitzung, haushalt)
    erst_akte, erst_glaeubiger = roh_dokument(sitzung, haushalt), roh_dokument(sitzung, haushalt)
    zuordnen(sitzung, akte, erst_akte)
    am_glaeubiger(sitzung, glaeubiger, erst_glaeubiger, ich)
    with pytest.raises(DBAPIError) as fehler, sitzung.begin_nested():
        am_glaeubiger(sitzung, glaeubiger, erst_akte, ich)
    assert sqlstate(fehler.value) == "23505"
    assert constraint_name(fehler.value) == "dokument_akte_oder_glaeubiger"
    with pytest.raises(DBAPIError) as fehler:
        zuordnen(sitzung, akte, erst_glaeubiger)
    assert constraint_name(fehler.value) == "dokument_akte_oder_glaeubiger"


def test_dokument_an_genau_einem_glaeubiger(
    sitzung: Session, haushalt: uuid.UUID, glaeubiger: uuid.UUID
) -> None:
    ich = person(sitzung, haushalt)
    dokument = roh_dokument(sitzung, haushalt)
    am_glaeubiger(sitzung, glaeubiger, dokument, ich)
    with pytest.raises(DBAPIError) as fehler:
        am_glaeubiger(sitzung, roh_glaeubiger(sitzung, haushalt), dokument, ich)
    assert constraint_name(fehler.value) == "uq_glaeubiger_dokument_dokument_id"


@pytest.mark.parametrize("fremd", ["dokument", "eigentuemer"])
def test_dokument_am_glaeubiger_im_selben_haushalt(
    sitzung: Session, haushalt: uuid.UUID, glaeubiger: uuid.UUID, fremd: str
) -> None:
    anderer = roh_haushalt(sitzung)
    dokument = roh_dokument(sitzung, anderer if fremd == "dokument" else haushalt)
    eigentuemer = person(sitzung, anderer if fremd == "eigentuemer" else haushalt)
    with pytest.raises(DBAPIError) as fehler:
        am_glaeubiger(sitzung, glaeubiger, dokument, eigentuemer)
    assert sqlstate(fehler.value) == "23503"
    assert constraint_name(fehler.value) == "glaeubiger_dokument_haushalt"


@pytest.mark.parametrize("fall", ["anderer-glaeubiger", "dokument-der-akte", "mit-akte"])
def test_beleg_am_glaeubiger_nur_mit_seinem_dokument(
    sitzung: Session, haushalt: uuid.UUID, glaeubiger: uuid.UUID, fall: str
) -> None:
    ich = person(sitzung, haushalt)
    akte = roh_akte(sitzung, haushalt)
    ereignis = eintrag(sitzung, glaeubiger=glaeubiger, eigentuemer=ich)
    dokument = roh_dokument(sitzung, haushalt)
    if fall == "dokument-der-akte":
        zuordnen(sitzung, akte, dokument)
    else:
        am_glaeubiger(
            sitzung,
            roh_glaeubiger(sitzung, haushalt) if fall == "anderer-glaeubiger" else glaeubiger,
            dokument,
            ich,
        )
    with pytest.raises(DBAPIError) as fehler:
        belegen(sitzung, akte if fall == "mit-akte" else None, ereignis, dokument)  # type: ignore[arg-type]
    assert sqlstate(fehler.value) == "23503"
    assert constraint_name(fehler.value) == "ereignis_beleg_zuordnung"


def test_ereignis_der_akte_nimmt_kein_dokument_am_glaeubiger(
    sitzung: Session, haushalt: uuid.UUID, glaeubiger: uuid.UUID
) -> None:
    akte = roh_akte(sitzung, haushalt)
    dokument = roh_dokument(sitzung, haushalt)
    am_glaeubiger(sitzung, glaeubiger, dokument, person(sitzung, haushalt))
    with pytest.raises(DBAPIError) as fehler:
        belegen(sitzung, akte, roh_ereignis(sitzung, akte), dokument)
    assert constraint_name(fehler.value) == "ereignis_beleg_zuordnung"


def test_irrtuemlich_geschlossene_akte_sperrt_keinen_eintrag_am_glaeubiger(
    sitzung: Session, haushalt: uuid.UUID, glaeubiger: uuid.UUID
) -> None:
    """Die Sperre aus E-46 gilt der Akte; ein Eintrag ohne Akte bleibt änderbar."""
    akte = sitzung.execute(
        text(
            "INSERT INTO akte (haushalt_id, eigentuemer_id, glaeubiger_id)"
            " VALUES (:h, :b, :g) RETURNING id"
        ),
        {"h": haushalt, "b": person(sitzung, haushalt), "g": glaeubiger},
    ).scalar_one()
    sitzung.execute(
        text("INSERT INTO ereignis (akte_id, typ, datum) VALUES (:a, 'akte_irrtuemlich', now())"),
        {"a": akte},
    )
    ereignis = eintrag(sitzung, glaeubiger=glaeubiger, eigentuemer=person(sitzung, haushalt))
    sitzung.execute(text("UPDATE ereignis SET datum = '2026-04-05' WHERE id = :e"), {"e": ereignis})
    sitzung.execute(text("DELETE FROM ereignis WHERE id = :e"), {"e": ereignis})


def test_rechte_der_laufzeitrolle(owner_engine: Engine) -> None:
    """Dokumente am Gläubiger werden angelegt; gelöscht nur mit dem Dokument (E-57)."""
    erlaubt = {"SELECT", "INSERT"}
    for recht in RECHTE:
        zeilen = katalog(
            owner_engine,
            "SELECT has_table_privilege(:rolle, 'public.glaeubiger_dokument', :recht)",
            rolle=APP_ROLE,
            recht=recht,
        )
        assert zeilen == [(recht in erlaubt,)], recht


def _rueckweg(owner: Engine) -> None:
    with owner.begin() as verbindung:
        command.downgrade(alembic_config(verbindung), "0030")


def test_rueckweg_ohne_eintraege_am_glaeubiger(admin_url: URL) -> None:
    with neue_testdatenbank(admin_url) as datenbank:
        owner = erzeuge_engine(datenbank.owner_url)
        try:
            with Session(owner) as sitzung:
                haushalt = roh_haushalt(sitzung)
                akte = roh_akte(sitzung, haushalt)
                dokument = roh_dokument(sitzung, haushalt)
                zuordnen(sitzung, akte, dokument)
                belegen(sitzung, akte, roh_ereignis(sitzung, akte), dokument)
                sitzung.commit()
            _rueckweg(owner)
            assert katalog(
                owner,
                "SELECT count(*) FROM information_schema.columns"
                " WHERE table_name = 'ereignis'"
                " AND column_name IN ('glaeubiger_id', 'eigentuemer_id')"
                " OR table_name = 'glaeubiger_dokument'",
            ) == [(0,)]
            assert katalog(
                owner,
                "SELECT conname FROM pg_constraint"
                " WHERE conrelid = 'public.ereignis_beleg'::regclass AND contype = 'f'"
                " ORDER BY conname",
            ) == [
                ("fk_ereignis_beleg_akte_id_akte_dokument",),
                ("fk_ereignis_beleg_akte_id_ereignis",),
            ]
            assert katalog(owner, "SELECT count(*) FROM ereignis_beleg") == [(1,)]
            migriere(datenbank.owner_url)
            assert katalog(owner, "SELECT version_num FROM alembic_version") == [(HEAD,)]
        finally:
            owner.dispose()


@pytest.mark.parametrize("was", ["eintrag", "dokument"])
def test_rueckweg_bricht_ab_wenn_er_etwas_loeschen_wuerde(admin_url: URL, was: str) -> None:
    with neue_testdatenbank(admin_url) as datenbank:
        owner = erzeuge_engine(datenbank.owner_url)
        try:
            with Session(owner) as sitzung:
                haushalt = roh_haushalt(sitzung)
                glaeubiger = roh_glaeubiger(sitzung, haushalt)
                ich = person(sitzung, haushalt)
                if was == "eintrag":
                    eintrag(sitzung, glaeubiger=glaeubiger, eigentuemer=ich)
                else:
                    am_glaeubiger(sitzung, glaeubiger, roh_dokument(sitzung, haushalt), ich)
                sitzung.commit()
            with pytest.raises(DBAPIError) as fehler:
                _rueckweg(owner)
            assert sqlstate(fehler.value) == "55000"
            assert katalog(owner, "SELECT version_num FROM alembic_version") == [(HEAD,)]
        finally:
            owner.dispose()
