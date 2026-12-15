# SPDX-License-Identifier: AGPL-3.0-or-later
"""Migration 0027: Vertreter und Aktenzeichen einer Akte (Fachkonzept Kap. 4.5, 11.1; E-59).

Geprüft werden der Übertrag des bisherigen Aktenzeichens des Gläubigers, die Regeln der
Spalten, die nur die Datenbank durchsetzt, die Rechte der Laufzeitrolle und der Rückweg. Alle
Daten sind erfunden.
"""

import uuid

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
from tests.migrations.test_0008_dokumente import RECHTE, katalog, roh_akte

CHIFFRAT = bytes(29)  # kürzestes Chiffrat: ein Byte Text, Nonce und Tag


def haushalt_der_akte(sitzung: Session, akte_id: uuid.UUID) -> uuid.UUID:
    return sitzung.execute(
        text("SELECT haushalt_id FROM akte WHERE id = :a"), {"a": akte_id}
    ).scalar_one()


def roh_vertreter(sitzung: Session, haushalt_id: uuid.UUID, **werte: object) -> uuid.UUID:
    zeile: dict[str, object] = {"art": "inkasso", "name": "Beispiel Inkasso", **werte}
    spalten = ", ".join(zeile)
    platzhalter = ", ".join(f":{name}" for name in zeile)
    return sitzung.execute(
        text(
            f"INSERT INTO vertreter (haushalt_id, angelegt_von, {spalten})"  # noqa: S608 - Spaltennamen aus diesem Test
            f" VALUES (:h, :b, {platzhalter}) RETURNING id"
        ),
        {"h": haushalt_id, "b": person(sitzung, haushalt_id), **zeile},
    ).scalar_one()


def roh_aktenzeichen(sitzung: Session, akte_id: uuid.UUID, **werte: object) -> None:
    """Aktenzeichen roh einfügen; ohne Angaben Stelle ``glaeubiger`` und „AZ-1“."""
    zeile: dict[str, object] = {
        "haushalt_id": haushalt_der_akte(sitzung, akte_id),
        "stelle": "glaeubiger",
        "aktenzeichen": "AZ-1",
        "vertreter_id": None,
        **werte,
    }
    sitzung.execute(
        text(
            "INSERT INTO akte_aktenzeichen (haushalt_id, akte_id, stelle, aktenzeichen,"
            " vertreter_id) VALUES (:haushalt_id, :a, :stelle, :aktenzeichen, :vertreter_id)"
        ),
        {"a": akte_id, **zeile},
    )


def setze_alt(sitzung: Session, akte_id: uuid.UUID, aktenzeichen: str | None) -> None:
    sitzung.execute(
        text("UPDATE akte SET aktenzeichen_glaeubiger = :z WHERE id = :a"),
        {"a": akte_id, "z": aktenzeichen},
    )


def test_aktenzeichen_des_glaeubigers_wird_erste_zeile(admin_url: URL) -> None:
    """E-59: Das bisherige Aktenzeichen wird die erste Zeile mit der Stelle ``glaeubiger``;
    Steuerzeichen werden zu einem Leerzeichen, der Rand fällt weg, leer ergibt keine Zeile."""
    with neue_testdatenbank(admin_url) as datenbank:
        owner = erzeuge_engine(datenbank.owner_url)
        try:
            with owner.begin() as verbindung:
                command.downgrade(alembic_config(verbindung), "0026")
            with Session(owner) as sitzung:
                haushalt_id = roh_haushalt(sitzung)
                akten = {
                    alt: roh_akte(sitzung, haushalt_id)
                    for alt in ("AZ 4711/25", " AZ\r\n12\t3 ", "  ", "", None, "Ä" * 300)
                }
                for alt, akte_id in akten.items():
                    setze_alt(sitzung, akte_id, alt)
                sitzung.commit()
            migriere(datenbank.owner_url)
            zeilen = dict(
                katalog(
                    owner,
                    "SELECT akte_id, aktenzeichen FROM akte_aktenzeichen"
                    " WHERE stelle = 'glaeubiger' AND vertreter_id IS NULL",
                )
            )
            assert zeilen == {
                akten["AZ 4711/25"]: "AZ 4711/25",
                akten[" AZ\r\n12\t3 "]: "AZ 12 3",
                akten["Ä" * 300]: "Ä" * 300,
            }
            assert katalog(owner, "SELECT count(*) FROM akte_aktenzeichen") == [(3,)]
            assert katalog(
                owner,
                "SELECT count(*) FROM akte_aktenzeichen AS z JOIN akte AS a ON a.id = z.akte_id"
                " WHERE z.angelegt_am = a.angelegt_am AND z.haushalt_id = a.haushalt_id",
            ) == [(3,)]
            assert katalog(
                owner,
                "SELECT count(*) FROM information_schema.columns"
                " WHERE table_name = 'akte' AND column_name = 'aktenzeichen_glaeubiger'",
            ) == [(0,)]
        finally:
            owner.dispose()


def test_zu_langes_aktenzeichen_bricht_ab(admin_url: URL) -> None:
    """Die Migration kürzt nicht; sie bricht ab und lässt alles beim Alten."""
    with neue_testdatenbank(admin_url) as datenbank:
        owner = erzeuge_engine(datenbank.owner_url)
        try:
            with owner.begin() as verbindung:
                command.downgrade(alembic_config(verbindung), "0026")
            with Session(owner) as sitzung:
                setze_alt(sitzung, roh_akte(sitzung, roh_haushalt(sitzung)), "A" * 301)
                sitzung.commit()
            with pytest.raises(DBAPIError) as fehler:
                migriere(datenbank.owner_url)
            assert sqlstate(fehler.value) == "55000"
            assert katalog(owner, "SELECT version_num FROM alembic_version") == [("0026",)]
            assert katalog(owner, "SELECT char_length(aktenzeichen_glaeubiger) FROM akte") == [
                (301,)
            ]
        finally:
            owner.dispose()


@pytest.mark.parametrize(
    ("werte", "regel"),
    [
        ({"art": "erwerber"}, "ck_vertreter_art"),
        ({"name": ""}, "ck_vertreter_name"),
        ({"name": "Kanzlei\nBeispiel"}, "ck_vertreter_name"),
        ({"ansprechpartner": "a" * 301}, "ck_vertreter_ansprechpartner"),
        ({"telefon": "0123\t456"}, "ck_vertreter_telefon"),
        ({"email": ""}, "ck_vertreter_email"),
        ({"notiz": CHIFFRAT}, "ck_vertreter_texte_version"),
        ({"schluesselversion": 1}, "ck_vertreter_texte_version"),
        ({"notiz": CHIFFRAT, "schluesselversion": 0}, "ck_vertreter_schluesselversion"),
        ({"notiz": bytes(28), "schluesselversion": 1}, "ck_vertreter_notiz_laenge"),
        ({"notiz": bytes(80_029), "schluesselversion": 1}, "ck_vertreter_notiz_laenge"),
    ],
)
def test_regeln_des_vertreters(owner_engine: Engine, werte: dict[str, object], regel: str) -> None:
    with Session(owner_engine) as sitzung:
        haushalt_id = roh_haushalt(sitzung)
        with pytest.raises(DBAPIError) as fehler:
            roh_vertreter(sitzung, haushalt_id, **werte)
        sitzung.rollback()
    assert sqlstate(fehler.value) == "23514"
    assert constraint_name(fehler.value) == regel


@pytest.mark.parametrize("art", ["inkasso", "rechtsanwalt", "sonstige"])
def test_laengste_angaben_des_vertreters(owner_engine: Engine, art: str) -> None:
    with Session(owner_engine) as sitzung:
        zeile = "\N{GRINNING FACE}" * 300
        roh_vertreter(
            sitzung,
            roh_haushalt(sitzung),
            art=art,
            name=zeile,
            anschrift="Weg 1\n" * 100,
            ansprechpartner=zeile,
            telefon=zeile,
            email=zeile,
            notiz=bytes(80_028),
            schluesselversion=1,
        )
        sitzung.rollback()


@pytest.mark.parametrize(
    ("werte", "regel"),
    [
        ({"stelle": "inkasso"}, "ck_akte_aktenzeichen_stelle"),
        ({"stelle": "vertreter"}, "ck_akte_aktenzeichen_vertreter_bei_stelle"),
        ({"aktenzeichen": ""}, "ck_akte_aktenzeichen_aktenzeichen"),
        ({"aktenzeichen": "AZ\n1"}, "ck_akte_aktenzeichen_aktenzeichen"),
        ({"aktenzeichen": "A" * 301}, "ck_akte_aktenzeichen_aktenzeichen"),
    ],
)
def test_regeln_des_aktenzeichens(owner_engine: Engine, werte: dict[str, str], regel: str) -> None:
    with Session(owner_engine) as sitzung:
        akte_id = roh_akte(sitzung, roh_haushalt(sitzung))
        with pytest.raises(DBAPIError) as fehler:
            roh_aktenzeichen(sitzung, akte_id, **werte)
        sitzung.rollback()
    assert sqlstate(fehler.value) == "23514"
    assert constraint_name(fehler.value) == regel


def test_vertreter_nur_bei_der_stelle_vertreter(owner_engine: Engine) -> None:
    with Session(owner_engine) as sitzung:
        akte_id = roh_akte(sitzung, roh_haushalt(sitzung))
        vertreter_id = roh_vertreter(sitzung, haushalt_der_akte(sitzung, akte_id))
        roh_aktenzeichen(sitzung, akte_id, stelle="vertreter", vertreter_id=vertreter_id)
        with pytest.raises(DBAPIError) as fehler:
            roh_aktenzeichen(sitzung, akte_id, stelle="gericht", vertreter_id=vertreter_id)
        sitzung.rollback()
    assert constraint_name(fehler.value) == "ck_akte_aktenzeichen_vertreter_bei_stelle"


@pytest.mark.parametrize("fremd", ["akte", "vertreter"])
def test_akte_und_vertreter_im_selben_haushalt(owner_engine: Engine, fremd: str) -> None:
    """Zusammengesetzte Fremdschlüssel: Ein Aktenzeichen verbindet nie zwei Haushalte."""
    with Session(owner_engine) as sitzung:
        akte_id = roh_akte(sitzung, roh_haushalt(sitzung))
        anderer = roh_haushalt(sitzung)
        werte: dict[str, object] = (
            {"haushalt_id": anderer}
            if fremd == "akte"
            else {"stelle": "vertreter", "vertreter_id": roh_vertreter(sitzung, anderer)}
        )
        with pytest.raises(DBAPIError) as fehler:
            roh_aktenzeichen(sitzung, akte_id, **werte)
        sitzung.rollback()
    assert sqlstate(fehler.value) == "23503"
    assert constraint_name(fehler.value) == f"fk_akte_aktenzeichen_haushalt_id_{fremd}"


def test_mit_der_akte_verschwinden_ihre_aktenzeichen(owner_engine: Engine) -> None:
    with Session(owner_engine) as sitzung:
        akte_id = roh_akte(sitzung, roh_haushalt(sitzung))
        vertreter_id = roh_vertreter(sitzung, haushalt_der_akte(sitzung, akte_id))
        roh_aktenzeichen(sitzung, akte_id)
        roh_aktenzeichen(sitzung, akte_id, stelle="vertreter", vertreter_id=vertreter_id)
        sitzung.execute(text("DELETE FROM akte WHERE id = :a"), {"a": akte_id})
        assert sitzung.execute(text("SELECT count(*) FROM akte_aktenzeichen")).scalar_one() == 0
        assert sitzung.execute(text("SELECT count(*) FROM vertreter")).scalar_one() == 1
        sitzung.rollback()


@pytest.mark.parametrize(
    ("tabelle", "erlaubt", "aenderbar"),
    [
        (
            "vertreter",
            {"SELECT", "INSERT"},
            [
                ("anschrift",),
                ("ansprechpartner",),
                ("art",),
                ("email",),
                ("name",),
                ("notiz",),
                ("schluesselversion",),
                ("telefon",),
            ],
        ),
        ("akte_aktenzeichen", {"SELECT", "INSERT", "DELETE"}, []),
    ],
)
def test_rechte_der_laufzeitrolle(
    owner_engine: Engine, tabelle: str, erlaubt: set[str], aenderbar: list[tuple[str]]
) -> None:
    """Vertreter werden nicht gelöscht; ein Aktenzeichen wird angelegt oder gelöscht, nie
    geändert (E-59)."""
    for recht in RECHTE:
        zeilen = katalog(
            owner_engine,
            "SELECT has_table_privilege(:rolle, :tabelle, :recht)",
            rolle=APP_ROLE,
            tabelle=f"public.{tabelle}",
            recht=recht,
        )
        assert zeilen == [(recht in erlaubt,)], (tabelle, recht)
    spalten = katalog(
        owner_engine,
        "SELECT attname FROM pg_attribute WHERE attrelid = CAST(:tabelle AS regclass)"
        " AND attnum > 0 AND NOT attisdropped"
        " AND has_column_privilege(:rolle, attrelid, attnum, 'UPDATE') ORDER BY attname",
        rolle=APP_ROLE,
        tabelle=f"public.{tabelle}",
    )
    assert spalten == aenderbar, tabelle


def test_rueckweg_mit_einem_aktenzeichen_je_akte(admin_url: URL) -> None:
    with neue_testdatenbank(admin_url) as datenbank:
        owner = erzeuge_engine(datenbank.owner_url)
        try:
            with Session(owner) as sitzung:
                haushalt_id = roh_haushalt(sitzung)
                mit = roh_akte(sitzung, haushalt_id)
                ohne = roh_akte(sitzung, haushalt_id)
                roh_aktenzeichen(sitzung, mit, aktenzeichen="AZ 4711/25")
                sitzung.commit()
            with owner.begin() as verbindung:
                command.downgrade(alembic_config(verbindung), "0026")
            assert dict(katalog(owner, "SELECT id, aktenzeichen_glaeubiger FROM akte")) == {
                mit: "AZ 4711/25",
                ohne: None,
            }
            assert katalog(
                owner,
                "SELECT count(*) FROM information_schema.tables"
                " WHERE table_name IN ('vertreter', 'akte_aktenzeichen')",
            ) == [(0,)]
            migriere(datenbank.owner_url)
            assert katalog(owner, "SELECT version_num FROM alembic_version") == [(HEAD,)]
            assert katalog(owner, "SELECT aktenzeichen FROM akte_aktenzeichen") == [("AZ 4711/25",)]
        finally:
            owner.dispose()


@pytest.mark.parametrize("fall", ["vertreter", "wechsel", "stelle", "zwei"])
def test_rueckweg_bricht_ab(admin_url: URL, fall: str) -> None:
    """Der Rückweg verlöre Vertreter, Wechsel oder Aktenzeichen; er bricht ab."""
    with neue_testdatenbank(admin_url) as datenbank:
        owner = erzeuge_engine(datenbank.owner_url)
        try:
            with Session(owner) as sitzung:
                akte_id = roh_akte(sitzung, roh_haushalt(sitzung))
                if fall == "vertreter":
                    roh_vertreter(sitzung, haushalt_der_akte(sitzung, akte_id))
                elif fall == "wechsel":
                    sitzung.execute(
                        text(
                            "INSERT INTO ereignis (akte_id, typ, datum, details) VALUES"
                            " (:a, 'vertreterwechsel', '2025-03-01', '{\"vertreter\": null}')"
                        ),
                        {"a": akte_id},
                    )
                elif fall == "stelle":
                    roh_aktenzeichen(sitzung, akte_id, stelle="gericht")
                else:
                    roh_aktenzeichen(sitzung, akte_id, aktenzeichen="AZ-1")
                    roh_aktenzeichen(sitzung, akte_id, aktenzeichen="AZ-2")
                sitzung.commit()
            with pytest.raises(DBAPIError) as fehler, owner.begin() as verbindung:
                command.downgrade(alembic_config(verbindung), "0026")
            assert sqlstate(fehler.value) == "55000"
            assert katalog(owner, "SELECT version_num FROM alembic_version") == [(HEAD,)]
        finally:
            owner.dispose()
