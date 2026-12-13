# SPDX-License-Identifier: AGPL-3.0-or-later
"""Sichern und Wiederherstellen gegen echtes PostgreSQL 18 (Fachkonzept 11.1, E-44).

Jeder Test bekommt eine eigene Datenbank, weil die Wiederherstellung Datenbanken umbenennt.
``pg_dump`` und ``pg_restore`` (ab Version 18) kommen aus ``FINANZMANAGER_TEST_PG_BIN``;
fehlt die Variable, schlagen die Tests fehl, statt übersprungen zu werden (CLAUDE.md). Die
Fixtures stehen in ``conftest.py``.
Alle Daten sind erfunden.
"""

import io
import stat
import sys
import uuid
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any

import pytest
from sqlalchemy import URL, text
from sqlalchemy.exc import DBAPIError
from sqlalchemy.orm import Session

from app.kern.db import erzeuge_engine
from app.kern.dokumente import Ablage, lege_dokument_an
from app.kern.haushalt import lege_haushalt_an
from app.kern.sicherheit import (
    Benutzer,
    Benutzerschluessel,
    Fehlversuch,
    GeraeteSperre,
    aendere_passwort,
    lade_ein,
    lege_benutzer_an,
    stelle_dek_zu,
)
from app.kern.sicherheit.schluessel import neues_benutzerschluesselpaar
from app.kern.sicherung import (
    MARKIERUNG,
    GeheimnisFalschError,
    PruefungFehlgeschlagenError,
    SicherungNichtMoeglichError,
    SicherungUngueltigError,
    erstelle_sicherung,
)
from app.kern.sicherung.__main__ import GEHEIMNIS_FALSCH, main
from app.kern.sicherung.format import Kopf, dateiname, oeffne, schreibe
from tests.anmeldung import GUENSTIG, PASSWORT
from tests.datenbank import HEAD, neue_testdatenbank
from tests.kern.dokumente.beispiele import PNG
from tests.kern.sicherung.instanz import NEUES_PASSWORT, T0, Instanz, buche_einmal, stelle_her

pytestmark = pytest.mark.usefixtures("pg_bin")


def sichere(instanz: Instanz, zeitpunkt: datetime = T0) -> Path:
    return erstelle_sicherung(
        owner_url=instanz.datenbank.owner_url,
        ablage=instanz.ablage,
        ziel=instanz.ziel,
        zeitpunkt=zeitpunkt,
    ).pfad


def aendere_bestand(instanz: Instanz) -> None:
    """Nach der Sicherung: eine Buchung und ein Dokument mehr."""
    with instanz.sitzung() as session:
        buche_einmal(session, instanz.haushalt_id, "7.00")
        lege_dokument_an(
            session,
            Ablage(instanz.ablage),
            haushalt_id=instanz.haushalt_id,
            dek=instanz.dek,
            dateiname="Nachtrag.png",
            daten=PNG,
        )
        session.commit()


BUCHUNGEN = "SELECT id, erfasst_am, erfasst_txid::text FROM buchung ORDER BY id"
POSTINGS = "SELECT id, buchung_id, konto_id, betrag FROM posting ORDER BY id"
DOKUMENTE = "SELECT id, sha256 FROM dokument ORDER BY id"


def stand(instanz: Instanz) -> tuple[list[Any], list[Any], list[Any], dict[str, bytes]]:
    return (
        instanz.zeilen(BUCHUNGEN),
        instanz.zeilen(POSTINGS),
        instanz.zeilen(DOKUMENTE),
        instanz.dateien(),
    )


def datenbanken(instanz: Instanz) -> list[str]:
    engine = erzeuge_engine(instanz.admin_url)
    try:
        with engine.connect() as verbindung:
            return list(
                verbindung.execute(
                    text("SELECT datname FROM pg_database WHERE datname LIKE :praefix || '%'"),
                    {"praefix": instanz.datenbank.name},
                ).scalars()
            )
    finally:
        engine.dispose()


def test_rundlauf(instanz: Instanz) -> None:
    vorher = stand(instanz)
    datei = sichere(instanz)
    assert datei.name == dateiname(T0)
    assert stat.S_IMODE(datei.stat().st_mode) == 0o600
    aendere_bestand(instanz)
    assert stand(instanz) != vorher

    stelle_her(instanz, datei)

    # Dieselben Buchungen mit unverändertem erfasst_am und erfasst_txid (E-44), dieselben
    # Dokumente und genau ihre Dateien, Byte für Byte.
    assert stand(instanz) == vorher
    for pfad in instanz.ablage.iterdir():
        assert stat.S_IMODE(pfad.stat().st_mode) == 0o600
    assert instanz.zeilen("SELECT count(*) FROM sitzung") == [(0,)]
    owner = erzeuge_engine(instanz.datenbank.owner_url)
    try:
        with owner.connect() as verbindung:
            revision = verbindung.execute(text("SELECT version_num FROM alembic_version"))
            assert revision.scalar_one() == HEAD
    finally:
        owner.dispose()
    assert datenbanken(instanz) == [instanz.datenbank.name]
    assert sorted(p.name for p in instanz.ablage.iterdir() if p.is_dir()) == []


def test_sperren_nach_fehlversuchen_werden_nicht_gesichert(instanz: Instanz) -> None:
    """Zähler und Sperren je Gerät gehören zum Betrieb dieses Rechners (Fachkonzept 11.1)."""
    with instanz.sitzung() as session:
        session.add(GeraeteSperre(benutzer_id=instanz.benutzer_id, geraet="lokal", fehlversuche=3))
        session.add(Fehlversuch(benutzer_id=instanz.benutzer_id, zeitpunkt=T0))
        session.commit()
    datei = sichere(instanz)
    stelle_her(instanz, datei)
    assert instanz.zeilen("SELECT count(*) FROM geraetesperre") == [(0,)]
    assert instanz.zeilen("SELECT count(*) FROM fehlversuch") == [(0,)]


def test_einladungen_werden_nicht_gesichert(instanz: Instanz) -> None:
    """Sonst öffnete ein einmal gesehener Code den Umschlag in einer älteren Sicherung (E-51)."""
    with instanz.sitzung() as session:
        lade_ein(
            session,
            verwalter=session.get_one(Benutzer, instanz.benutzer_id),
            dek=instanz.dek,
            betriebsart="haushalt_gemeinsam",
            hasher=GUENSTIG,
            zeitpunkt=T0,
        )
        session.commit()
    datei = sichere(instanz)
    assert instanz.zeilen("SELECT count(*) FROM einladung") == [(1,)]
    stelle_her(instanz, datei)
    assert instanz.zeilen("SELECT count(*) FROM einladung") == [(0,)]


def test_nach_der_wiederherstellung_gelten_rechte_und_trigger(instanz: Instanz) -> None:
    datei = sichere(instanz)
    stelle_her(instanz, datei)
    with instanz.sitzung() as session:
        buche_einmal(session, instanz.haushalt_id, "1.00")
        session.commit()
    with pytest.raises(DBAPIError), instanz.app.begin() as verbindung:
        verbindung.execute(text("UPDATE buchung SET text = 'geändert'"))
    with pytest.raises(DBAPIError), instanz.app.begin() as verbindung:
        verbindung.execute(text("DELETE FROM posting"))


def test_wiederherstellungsschluessel_oeffnet_auch(instanz: Instanz) -> None:
    vorher = stand(instanz)
    datei = sichere(instanz)
    aendere_bestand(instanz)
    stelle_her(instanz, datei, instanz.wiederherstellungsschluessel.lower().replace("-", " "))
    assert stand(instanz) == vorher


def test_kopf_traegt_schluesselpaar_und_zustellung(instanz: Instanz) -> None:
    """Version 2: Umschläge des privaten Schlüssels und die HPKE-Umschläge des DEK, nur von
    aktiven Benutzern (E-51, E-56)."""
    with instanz.sitzung() as session:
        weg = lege_benutzer_an(
            session,
            haushalt_id=instanz.haushalt_id,
            anmeldename="max",
            passwort=NEUES_PASSWORT,
            hasher=GUENSTIG,
        )
        _, oeffentlich = neues_benutzerschluesselpaar()
        session.add(Benutzerschluessel(benutzer_id=weg.id, oeffentlich=oeffentlich))
        session.flush()
        stelle_dek_zu(
            session,
            benutzer_id=weg.id,
            haushalt_id=instanz.haushalt_id,
            dek=instanz.dek,
            schluesselversion=1,
        )
        weg.deaktiviert_am = T0
        session.commit()
    with oeffne(sichere(instanz)) as inhalt:
        kopf = inhalt.kopf
    assert kopf.version == 2
    assert sorted((u.benutzer_id, u.art, u.inhalt) for u in kopf.umschlaege) == [
        (instanz.benutzer_id, "passwort", "privat"),
        (instanz.benutzer_id, "wiederherstellung", "privat"),
    ]
    assert [(d.benutzer_id, d.schluesselversion) for d in kopf.dek_umschlaege] == [
        (instanz.benutzer_id, 1)
    ]


def test_falsches_geheimnis_aendert_nichts(instanz: Instanz) -> None:
    datei = sichere(instanz)
    aendere_bestand(instanz)
    nachher = stand(instanz)
    with pytest.raises(GeheimnisFalschError, match="damalige Passwort"):
        stelle_her(instanz, datei, "Falsches-Passwort-1")
    assert stand(instanz) == nachher
    assert datenbanken(instanz) == [instanz.datenbank.name]


def test_aeltere_sicherung_oeffnet_nur_das_damalige_passwort(instanz: Instanz) -> None:
    datei = sichere(instanz)
    with instanz.sitzung() as session:
        benutzer = session.get_one(Benutzer, instanz.benutzer_id)
        aendere_passwort(
            session,
            benutzer=benutzer,
            passwort=PASSWORT,
            neues_passwort=NEUES_PASSWORT,
            hasher=GUENSTIG,
            zeitpunkt=T0 + timedelta(hours=1),
        )
        session.commit()
    with pytest.raises(GeheimnisFalschError):
        stelle_her(instanz, datei, NEUES_PASSWORT)
    stelle_her(instanz, datei, PASSWORT)
    neu = sichere(instanz, T0 + timedelta(hours=2))
    with pytest.raises(GeheimnisFalschError):
        stelle_her(instanz, neu, NEUES_PASSWORT)


def verfaelsche(datei: Path, ziel: Path, *, kopf: Kopf | None = None, kippe: bool = False) -> Path:
    """Sicherung neu packen: mit anderem Kopf oder einem gekippten Byte im ersten Dokument."""
    arbeit = ziel.parent / "arbeit"
    arbeit.mkdir(exist_ok=True)
    with oeffne(datei) as inhalt:
        kopf_bytes = inhalt.kopf_bytes if kopf is None else kopf.als_bytes()
        datenbank = inhalt.datenbank
        dokumente: list[tuple[uuid.UUID, Path]] = []
        for dokument_id, quelle in inhalt.dokumente():
            daten = bytearray(quelle.read())
            if kippe and not dokumente:
                daten[-1] ^= 1
            pfad = arbeit / str(dokument_id)
            pfad.write_bytes(bytes(daten))
            dokumente.append((dokument_id, pfad))
    with ziel.open("wb") as aus:
        schreibe(aus, kopf_bytes, datenbank, dokumente)
    return ziel


def test_gescheiterter_pruefllauf_schaltet_nicht_um(instanz: Instanz, tmp_path: Path) -> None:
    datei = verfaelsche(sichere(instanz), tmp_path / "kaputt.sicherung", kippe=True)
    aendere_bestand(instanz)
    nachher = stand(instanz)
    with pytest.raises(PruefungFehlgeschlagenError) as fehler:
        stelle_her(instanz, datei)
    assert any("entschlüsseln" in befund for befund in fehler.value.befunde)
    assert stand(instanz) == nachher
    assert datenbanken(instanz) == [instanz.datenbank.name]
    assert [p for p in instanz.ablage.iterdir() if p.is_dir()] == []


def test_veraenderter_kopf_oeffnet_den_dump_nicht(instanz: Instanz, tmp_path: Path) -> None:
    original = sichere(instanz)
    with oeffne(original) as inhalt:
        kopf = inhalt.kopf.model_copy(update={"erstellt_am": T0 + timedelta(days=1)})
    datei = verfaelsche(original, tmp_path / "kopf.sicherung", kopf=kopf)
    with pytest.raises(SicherungUngueltigError, match="beschädigt"):
        stelle_her(instanz, datei)


def test_neuere_version_abgelehnt(instanz: Instanz, tmp_path: Path) -> None:
    original = sichere(instanz)
    with oeffne(original) as inhalt:
        kopf = inhalt.kopf.model_copy(update={"revision": "9999"})
    datei = verfaelsche(original, tmp_path / "neu.sicherung", kopf=kopf)
    with pytest.raises(SicherungUngueltigError, match="neueren Version"):
        stelle_her(instanz, datei)


def test_ohne_sicherungsschluessel_keine_sicherung(admin_url: URL, tmp_path: Path) -> None:
    with neue_testdatenbank(admin_url) as datenbank:
        app = erzeuge_engine(datenbank.app_url)
        try:
            with Session(app) as session:
                lege_haushalt_an(session, betriebsart="einzel", bundesland="SH")
                session.commit()
        finally:
            app.dispose()
        (tmp_path / MARKIERUNG).write_text("", encoding="utf-8")
        with pytest.raises(SicherungNichtMoeglichError, match="Anmeldung"):
            erstelle_sicherung(owner_url=datenbank.owner_url, ablage=None, ziel=tmp_path)
        assert list(tmp_path.iterdir()) == [tmp_path / MARKIERUNG]


def test_fehlende_datei_bricht_die_sicherung_ab(instanz: Instanz) -> None:
    next(p for p in instanz.ablage.iterdir()).unlink()
    with pytest.raises(SicherungNichtMoeglichError, match="fehlt die Datei"):
        sichere(instanz)
    assert list(instanz.ziel.iterdir()) == [instanz.ziel / MARKIERUNG]


def test_sichern_wendet_die_aufbewahrung_an(instanz: Instanz) -> None:
    alt = [T0 - timedelta(days=n) for n in range(1, 10)]
    for zeitpunkt in alt:
        (instanz.ziel / dateiname(zeitpunkt)).write_bytes(b"alt")
    ergebnis = erstelle_sicherung(
        owner_url=instanz.datenbank.owner_url,
        ablage=instanz.ablage,
        ziel=instanz.ziel,
        zeitpunkt=T0,
    )
    assert ergebnis.dokumente == 2
    assert ergebnis.pfad.exists()
    # T0 ist Dienstag, 8.12.: täglich bleiben 8.12. bis 2.12.; wöchentlich decken die Wochen
    # 50 und 49 schon tägliche ab, Woche 48 behält den Sonntag 29.11. Es fallen 1.12. und 30.11.
    assert [p.name for p in ergebnis.geloescht] == [
        dateiname(T0 - timedelta(days=n)) for n in (8, 7)
    ]
    assert len(list(instanz.ziel.glob("finanzmanager-*.sicherung"))) == 8


def test_befehlszeile(
    instanz: Instanz, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.setenv(
        "FINANZMANAGER_MIGRATION_DATABASE_URL",
        instanz.datenbank.owner_url.render_as_string(hide_password=False),
    )
    monkeypatch.setenv(
        "FINANZMANAGER_ADMIN_DATABASE_URL", instanz.admin_url.render_as_string(hide_password=False)
    )
    monkeypatch.setenv("FINANZMANAGER_DOKUMENTE", str(instanz.ablage))
    monkeypatch.setenv("FINANZMANAGER_SICHERUNGEN", str(instanz.ziel))
    vorher = stand(instanz)
    assert main(["sichern"]) == 0
    datei = next(instanz.ziel.glob("finanzmanager-*.sicherung"))
    aendere_bestand(instanz)
    instanz.neu_verbinden()
    monkeypatch.setattr(sys, "stdin", io.StringIO(PASSWORT + "\n"))
    assert main(["wiederherstellen", str(datei)]) == 0
    instanz.neu_verbinden()
    assert stand(instanz) == vorher
    monkeypatch.setattr(sys, "stdin", io.StringIO("falsch\n"))
    assert main(["wiederherstellen", str(datei)]) == GEHEIMNIS_FALSCH
    assert "damalige" in capsys.readouterr().err
