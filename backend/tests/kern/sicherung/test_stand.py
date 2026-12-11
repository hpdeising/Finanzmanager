# SPDX-License-Identifier: AGPL-3.0-or-later
"""Stand der Sicherung und Warnung in der Oberfläche (Fachkonzept 11.1, E-19).

Nach jedem Versuch, ob vom Dienst (täglich, auf Auftrag) oder mit ``sichern``, steht Zeitpunkt
und Ergebnis in ``sicherungsstand``. Gewarnt wird nach einem gescheiterten Versuch, wenn die
letzte Sicherung älter als 36 Stunden ist oder wenn es noch keine gibt. Eine Wiederherstellung
übernimmt den Stand des laufenden Bestands, nicht den aus der Zeit der Sicherung. Alle Daten
sind erfunden.
"""

import shutil
import uuid
from collections.abc import Iterator
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest
from sqlalchemy import Engine, text

from app.kern.db import erzeuge_engine
from app.kern.sicherung import dienst
from app.kern.sicherung.__main__ import main
from app.kern.sicherung.auftrag import lege_auftrag_an
from app.kern.sicherung.erstellen import MARKIERUNG
from app.kern.sicherung.stand import (
    GRENZE,
    Ergebnis,
    Sicherungsstand,
    lies_sicherungsstand,
    warnung,
)
from app.kern.sicherung.zeitplan import STANDARD_UHRZEIT
from tests.anmeldung import PASSWORT
from tests.kern.sicherung.instanz import Instanz, stelle_her

T = datetime(2026, 12, 11, 9, 0, tzinfo=UTC)


# --- Warnung (ohne Datenbank) -----------------------------------------------------------------


def test_grenze_ist_fest() -> None:
    assert timedelta(hours=36) == GRENZE


def test_ohne_stand_keine_sicherung() -> None:
    assert warnung(None, T) == "keine"


@pytest.mark.parametrize(
    ("alter", "erwartet"),
    [
        (timedelta(0), None),
        (timedelta(hours=35, minutes=59), None),
        (timedelta(hours=36), None),
        (timedelta(hours=36, seconds=1), "veraltet"),
        (timedelta(days=10), "veraltet"),
    ],
)
def test_nach_erfolg_warnt_erst_nach_36_stunden(alter: timedelta, erwartet: str | None) -> None:
    stand = Sicherungsstand(versuch_am=T - alter, ergebnis="erfolg", erfolg_am=T - alter)
    assert warnung(stand, T) == erwartet


@pytest.mark.parametrize("ergebnis", ["fehlgeschlagen", "ziel_ohne_markierung"])
def test_nach_fehlschlag_sofort(ergebnis: Ergebnis) -> None:
    stand = Sicherungsstand(versuch_am=T, ergebnis=ergebnis, erfolg_am=T - timedelta(minutes=5))
    assert warnung(stand, T) == ergebnis


def test_fehlschlag_ohne_je_eine_sicherung_nennt_den_grund() -> None:
    stand = Sicherungsstand(versuch_am=T, ergebnis="ziel_ohne_markierung", erfolg_am=None)
    assert warnung(stand, T) == "ziel_ohne_markierung"


# --- Vermerk durch Dienst und Befehlszeile ----------------------------------------------------


@pytest.fixture
def owner(instanz: Instanz) -> Iterator[Engine]:
    engine = erzeuge_engine(instanz.datenbank.owner_url)
    yield engine
    engine.dispose()


def stand(instanz: Instanz) -> Sicherungsstand | None:
    """Gelesen mit der Laufzeitrolle, wie von der Oberfläche."""
    with instanz.sitzung() as session:
        return lies_sicherungsstand(session, haushalt_id=instanz.haushalt_id)


def beauftrage(instanz: Instanz) -> uuid.UUID:
    with instanz.sitzung() as session:
        auftrag_id = lege_auftrag_an(
            session, haushalt_id=instanz.haushalt_id, anlass="passwort_geaendert"
        )
        session.commit()
    return auftrag_id


def bearbeite(instanz: Instanz, owner: Engine) -> None:
    beauftrage(instanz)
    dienst.bearbeite_auftraege(
        owner, owner_url=instanz.datenbank.owner_url, ablage=instanz.ablage, ziel=instanz.ziel
    )


def sichere_taeglich(instanz: Instanz) -> datetime | None:
    return dienst.sichere_taeglich(
        owner_url=instanz.datenbank.owner_url,
        ablage=instanz.ablage,
        ziel=instanz.ziel,
        uhrzeit=STANDARD_UHRZEIT,
        nicht_vor=None,
    )


def sicherungen(instanz: Instanz) -> list[Path]:
    return sorted(instanz.ziel.glob("finanzmanager-*.sicherung"))


def befehlszeile(instanz: Instanz, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv(
        "FINANZMANAGER_MIGRATION_DATABASE_URL",
        instanz.datenbank.owner_url.render_as_string(hide_password=False),
    )
    monkeypatch.setenv("FINANZMANAGER_DOKUMENTE", str(instanz.ablage))
    monkeypatch.setenv("FINANZMANAGER_SICHERUNGEN", str(instanz.ziel))


def test_vor_der_ersten_sicherung_kein_stand(instanz: Instanz) -> None:
    assert stand(instanz) is None


def test_auftrag_vermerkt_den_erfolg(instanz: Instanz, owner: Engine) -> None:
    vorher = dienst.jetzt()
    bearbeite(instanz, owner)

    vermerkt = stand(instanz)
    assert vermerkt is not None
    assert vermerkt.ergebnis == "erfolg"
    assert vermerkt.erfolg_am == vermerkt.versuch_am
    assert vermerkt.erfolg_am is not None
    assert vermerkt.erfolg_am >= vorher - timedelta(seconds=1)
    assert warnung(vermerkt, dienst.jetzt()) is None


def test_ohne_markierung_bleibt_die_letzte_sicherung(instanz: Instanz, owner: Engine) -> None:
    bearbeite(instanz, owner)
    erfolg = stand(instanz)
    assert erfolg is not None
    (instanz.ziel / MARKIERUNG).unlink()

    bearbeite(instanz, owner)

    vermerkt = stand(instanz)
    assert vermerkt is not None
    assert vermerkt.ergebnis == "ziel_ohne_markierung"
    assert vermerkt.erfolg_am == erfolg.erfolg_am
    assert vermerkt.versuch_am >= erfolg.versuch_am
    assert warnung(vermerkt, dienst.jetzt()) == "ziel_ohne_markierung"


def test_gescheiterter_auftrag(instanz: Instanz, owner: Engine) -> None:
    next(p for p in instanz.ablage.iterdir()).unlink()

    bearbeite(instanz, owner)

    vermerkt = stand(instanz)
    assert vermerkt is not None
    assert (vermerkt.ergebnis, vermerkt.erfolg_am) == ("fehlgeschlagen", None)
    assert warnung(vermerkt, dienst.jetzt()) == "fehlgeschlagen"


def test_unerwarteter_fehler_im_auftrag(
    instanz: Instanz, owner: Engine, monkeypatch: pytest.MonkeyPatch
) -> None:
    def kaputt(**_: object) -> None:
        raise ValueError("Inhalt, der nicht in die Tabelle gehört")

    monkeypatch.setattr(dienst, "erstelle_sicherung", kaputt)

    bearbeite(instanz, owner)

    vermerkt = stand(instanz)
    assert vermerkt is not None
    assert vermerkt.ergebnis == "fehlgeschlagen"


def test_taegliche_sicherung(instanz: Instanz) -> None:
    assert sichere_taeglich(instanz) is None

    vermerkt = stand(instanz)
    assert vermerkt is not None
    assert vermerkt.ergebnis == "erfolg"


def test_taegliche_sicherung_ohne_markierung(instanz: Instanz) -> None:
    (instanz.ziel / MARKIERUNG).unlink()

    assert sichere_taeglich(instanz) is not None

    vermerkt = stand(instanz)
    assert vermerkt is not None
    assert (vermerkt.ergebnis, vermerkt.erfolg_am) == ("ziel_ohne_markierung", None)


def test_taegliche_sicherung_mit_unerreichbarem_ziel(instanz: Instanz) -> None:
    """Schon das Nachsehen im Ziel scheitert (NAS weg): ein gescheiterter Versuch."""
    shutil.rmtree(instanz.ziel)

    assert sichere_taeglich(instanz) is not None

    vermerkt = stand(instanz)
    assert vermerkt is not None
    assert vermerkt.ergebnis == "fehlgeschlagen"


def test_nicht_faellige_taegliche_sicherung_vermerkt_nichts(instanz: Instanz) -> None:
    (instanz.ziel / f"finanzmanager-{dienst.jetzt():%Y%m%dT%H%M%SZ}.sicherung").write_bytes(b"x")

    assert sichere_taeglich(instanz) is None

    assert stand(instanz) is None


def test_befehlszeile_vermerkt_den_erfolg(
    instanz: Instanz, monkeypatch: pytest.MonkeyPatch
) -> None:
    befehlszeile(instanz, monkeypatch)

    assert main(["sichern"]) == 0

    vermerkt = stand(instanz)
    assert vermerkt is not None
    assert vermerkt.ergebnis == "erfolg"


def test_befehlszeile_ohne_markierung(instanz: Instanz, monkeypatch: pytest.MonkeyPatch) -> None:
    befehlszeile(instanz, monkeypatch)
    (instanz.ziel / MARKIERUNG).unlink()

    with pytest.raises(SystemExit, match="Ziel nicht eingehängt"):
        main(["sichern"])

    vermerkt = stand(instanz)
    assert vermerkt is not None
    assert vermerkt.ergebnis == "ziel_ohne_markierung"


def test_befehlszeile_gescheitert(instanz: Instanz, monkeypatch: pytest.MonkeyPatch) -> None:
    befehlszeile(instanz, monkeypatch)
    next(p for p in instanz.ablage.iterdir()).unlink()

    with pytest.raises(SystemExit, match="fehlt die Datei"):
        main(["sichern"])

    vermerkt = stand(instanz)
    assert vermerkt is not None
    assert vermerkt.ergebnis == "fehlgeschlagen"


# --- Wiederherstellung ------------------------------------------------------------------------


def test_wiederherstellung_behaelt_den_laufenden_stand(instanz: Instanz, owner: Engine) -> None:
    """Die ältere Sicherung bringt nicht ihren eigenen, veralteten Stand mit."""
    bearbeite(instanz, owner)
    [aeltere] = sicherungen(instanz)
    with owner.begin() as verbindung:
        verbindung.execute(
            text(
                "UPDATE sicherungsstand SET versuch_am = now(), ergebnis = 'erfolg',"
                " erfolg_am = now()"
            )
        )
    laufend = stand(instanz)
    assert laufend is not None
    owner.dispose()

    stelle_her(instanz, aeltere, PASSWORT)

    assert stand(instanz) == laufend


def test_wiederherstellung_ohne_laufenden_stand(instanz: Instanz, owner: Engine) -> None:
    """Kennt der laufende Bestand keinen Stand, warnt die Oberfläche: noch keine Sicherung."""
    bearbeite(instanz, owner)
    [datei] = sicherungen(instanz)
    with owner.begin() as verbindung:
        verbindung.execute(text("DELETE FROM sicherungsstand"))
    owner.dispose()

    stelle_her(instanz, datei, PASSWORT)

    assert stand(instanz) is None


def test_wiederherstellungsprobe_aendert_den_stand_nicht(
    instanz: Instanz, owner: Engine, monkeypatch: pytest.MonkeyPatch
) -> None:
    bearbeite(instanz, owner)
    [datei] = sicherungen(instanz)
    vorher = stand(instanz)
    befehlszeile(instanz, monkeypatch)
    monkeypatch.setenv(
        "FINANZMANAGER_ADMIN_DATABASE_URL",
        instanz.admin_url.render_as_string(hide_password=False),
    )
    monkeypatch.setattr("sys.stdin", _Eingabe(PASSWORT))

    assert main(["wiederherstellen", "--nur-pruefen", str(datei)]) == 0

    assert stand(instanz) == vorher


class _Eingabe:
    def __init__(self, zeile: str) -> None:
        self._zeile = zeile

    def isatty(self) -> bool:
        return False

    def readline(self) -> str:
        return self._zeile + "\n"
