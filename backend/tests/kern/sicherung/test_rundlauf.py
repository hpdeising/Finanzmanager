# SPDX-License-Identifier: AGPL-3.0-or-later
"""Sichern und Wiederherstellen gegen echtes PostgreSQL 18 (Fachkonzept 11.1, E-44).

Jeder Test bekommt eine eigene Datenbank, weil die Wiederherstellung Datenbanken umbenennt.
``pg_dump`` und ``pg_restore`` (ab Version 18) kommen aus ``FINANZMANAGER_TEST_PG_BIN``;
fehlt die Variable, schlagen die Tests fehl, statt übersprungen zu werden (CLAUDE.md).
Alle Daten sind erfunden.
"""

import io
import os
import stat
import sys
import uuid
from collections.abc import Iterator
from dataclasses import dataclass
from datetime import UTC, date, datetime, timedelta
from decimal import Decimal
from pathlib import Path
from typing import Any

import pytest
from sqlalchemy import URL, Engine, text
from sqlalchemy.exc import DBAPIError
from sqlalchemy.orm import Session

from app.kern.db import erzeuge_engine
from app.kern.dokumente import Ablage, lege_dokument_an
from app.kern.haushalt import lege_haushalt_an
from app.kern.ledger import PostingEingabe, buche, lege_konto_an, storniere
from app.kern.sicherheit import (
    Benutzer,
    aendere_passwort,
    lege_benutzer_an,
    lege_schluessel_an,
    starte_sitzung,
)
from app.kern.sicherung import (
    PG_BIN_VARIABLE,
    GeheimnisFalschError,
    PruefungFehlgeschlagenError,
    SicherungNichtMoeglichError,
    SicherungUngueltigError,
    erstelle_sicherung,
    stelle_sicherungsschluessel_sicher,
    stelle_wieder_her,
)
from app.kern.sicherung.__main__ import main
from app.kern.sicherung.format import Kopf, dateiname, oeffne, schreibe
from tests.anmeldung import ANMELDENAME, GUENSTIG, PASSWORT
from tests.datenbank import HEAD, Sitzungsdatenbank, neue_testdatenbank
from tests.kern.dokumente.beispiele import JPEG, PDF, PNG

TEST_PG_BIN_VARIABLE = "FINANZMANAGER_TEST_PG_BIN"
T0 = datetime(2026, 12, 8, 12, 0, tzinfo=UTC)
NEUES_PASSWORT = "Bratkartoffeln-mit-Ei"


@pytest.fixture(autouse=True)
def pg_bin(monkeypatch: pytest.MonkeyPatch) -> str:
    verzeichnis = os.environ.get(TEST_PG_BIN_VARIABLE)
    if not verzeichnis:
        pytest.fail(
            f"{TEST_PG_BIN_VARIABLE} fehlt: Verzeichnis mit pg_dump und pg_restore ab Version 18"
            " (CONTRIBUTING.md, Abschnitt „Test-Datenbank“). Nicht übersprungen (CLAUDE.md).",
            pytrace=False,
        )
    monkeypatch.setenv(PG_BIN_VARIABLE, verzeichnis)
    return verzeichnis


@dataclass
class Instanz:
    datenbank: Sitzungsdatenbank
    admin_url: URL
    ablage: Path
    ziel: Path
    app: Engine
    haushalt_id: uuid.UUID
    benutzer_id: uuid.UUID
    dek: bytes
    wiederherstellungsschluessel: str

    def sitzung(self) -> Session:
        return Session(self.app)

    def zeilen(self, sql: str) -> list[Any]:
        with self.app.connect() as verbindung:
            return list(verbindung.execute(text(sql)).all())

    def dateien(self) -> dict[str, bytes]:
        return {p.name: p.read_bytes() for p in self.ablage.iterdir() if p.is_file()}

    def neu_verbinden(self) -> None:
        """Nach dem Umschalten sind die alten Verbindungen beendet."""
        self.app.dispose()


def buche_einmal(session: Session, haushalt_id: uuid.UUID, betrag: str) -> uuid.UUID:
    a = lege_konto_an(
        session, haushalt_id=haushalt_id, kontoart="passiv", rolle="test.a", bezeichnung="A"
    )
    b = lege_konto_an(
        session, haushalt_id=haushalt_id, kontoart="aktiv", rolle="test.b", bezeichnung="B"
    )
    return buche(
        session,
        haushalt_id=haushalt_id,
        art="test.buchung",
        wertstellung=date(2026, 3, 2),
        postings=[
            PostingEingabe(konto_id=a.id, betrag=Decimal(betrag)),
            PostingEingabe(konto_id=b.id, betrag=-Decimal(betrag)),
        ],
    ).id


@pytest.fixture
def instanz(admin_url: URL, tmp_path: Path) -> Iterator[Instanz]:
    with neue_testdatenbank(admin_url) as datenbank:
        ablage = tmp_path / "dokumente"
        ablage.mkdir(mode=0o700)
        ziel = tmp_path / "sicherungen"
        ziel.mkdir()
        app = erzeuge_engine(datenbank.app_url)
        try:
            with Session(app) as session:
                haushalt = lege_haushalt_an(session, betriebsart="einzel", bundesland="SH")
                benutzer = lege_benutzer_an(
                    session,
                    haushalt_id=haushalt.id,
                    anmeldename=ANMELDENAME,
                    passwort=PASSWORT,
                    hasher=GUENSTIG,
                )
                zugang = lege_schluessel_an(
                    session, benutzer=benutzer, passwort=PASSWORT, hasher=GUENSTIG, zeitpunkt=T0
                )
                assert zugang.wiederherstellungsschluessel is not None
                stelle_sicherungsschluessel_sicher(session, haushalt_id=haushalt.id, dek=zugang.dek)
                starte_sitzung(session, benutzer_id=benutzer.id, dek=zugang.dek, zeitpunkt=T0)
                original = buche_einmal(session, haushalt.id, "123.45")
                storniere(session, buchung_id=original)
                for name, daten in (("Titel.pdf", PDF), ("Brief.jpg", JPEG)):
                    lege_dokument_an(
                        session,
                        Ablage(ablage),
                        haushalt_id=haushalt.id,
                        dek=zugang.dek,
                        dateiname=name,
                        daten=daten,
                    )
                session.commit()
                ids = (haushalt.id, benutzer.id)
            yield Instanz(
                datenbank=datenbank,
                admin_url=admin_url,
                ablage=ablage,
                ziel=ziel,
                app=app,
                haushalt_id=ids[0],
                benutzer_id=ids[1],
                dek=zugang.dek,
                wiederherstellungsschluessel=zugang.wiederherstellungsschluessel,
            )
        finally:
            app.dispose()


def sichere(instanz: Instanz, zeitpunkt: datetime = T0) -> Path:
    return erstelle_sicherung(
        owner_url=instanz.datenbank.owner_url,
        ablage=instanz.ablage,
        ziel=instanz.ziel,
        zeitpunkt=zeitpunkt,
    ).pfad


def stelle_her(instanz: Instanz, datei: Path, geheimnis: str = PASSWORT) -> None:
    instanz.neu_verbinden()
    stelle_wieder_her(
        datei,
        geheimnis,
        admin_url=instanz.admin_url,
        owner_url=instanz.datenbank.owner_url,
        ablage=instanz.ablage,
    )
    instanz.neu_verbinden()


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
            neues_passwort=NEUES_PASSWORT,
            dek=instanz.dek,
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
        with pytest.raises(SicherungNichtMoeglichError, match="Anmeldung"):
            erstelle_sicherung(owner_url=datenbank.owner_url, ablage=None, ziel=tmp_path)
        assert list(tmp_path.iterdir()) == []


def test_fehlende_datei_bricht_die_sicherung_ab(instanz: Instanz) -> None:
    next(p for p in instanz.ablage.iterdir()).unlink()
    with pytest.raises(SicherungNichtMoeglichError, match="fehlt die Datei"):
        sichere(instanz)
    assert list(instanz.ziel.iterdir()) == []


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
    assert len(list(instanz.ziel.iterdir())) == 8


def test_befehlszeile(instanz: Instanz, monkeypatch: pytest.MonkeyPatch) -> None:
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
    datei = next(instanz.ziel.iterdir())
    aendere_bestand(instanz)
    instanz.neu_verbinden()
    monkeypatch.setattr(sys, "stdin", io.StringIO(PASSWORT + "\n"))
    assert main(["wiederherstellen", str(datei)]) == 0
    instanz.neu_verbinden()
    assert stand(instanz) == vorher
    monkeypatch.setattr(sys, "stdin", io.StringIO("falsch\n"))
    with pytest.raises(SystemExit, match="damalige"):
        main(["wiederherstellen", str(datei)])
