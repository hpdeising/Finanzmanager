# SPDX-License-Identifier: AGPL-3.0-or-later
"""Markierung des Sicherungsziels (Fachkonzept 11.1).

Gesichert wird nur in ein Ziel, in dem die Markierung liegt. Fehlt sie, ist die Platte oder das
NAS nicht eingehängt, oder das Ziel ist falsch gewählt: keine Sicherung, eine deutliche
Meldung, und der Dienst läuft mit der üblichen Pause weiter. Die Markierung legen nur
``install.sh`` und ``ausprobieren`` an, nie der Dienst oder ``sichern``. Alle Daten sind erfunden.
"""

import re
import uuid
from collections.abc import Iterator
from datetime import timedelta
from pathlib import Path

import pytest
from sqlalchemy import Engine

from app.kern.db import erzeuge_engine
from app.kern.sicherheit.anmeldung import jetzt
from app.kern.sicherung import dienst
from app.kern.sicherung.__main__ import main
from app.kern.sicherung.auftrag import lege_auftrag_an, lies_auftrag
from app.kern.sicherung.erstellen import (
    MARKIERUNG,
    SicherungNichtMoeglichError,
    erstelle_sicherung,
)
from app.kern.sicherung.zeitplan import STANDARD_UHRZEIT
from tests.kern.sicherung.instanz import Instanz

pytestmark = pytest.mark.usefixtures("pg_bin")

REPO = Path(__file__).resolve().parents[4]
MELDUNG = "Ziel nicht eingehängt oder falsch gewählt"


@pytest.fixture
def ohne_markierung(instanz: Instanz) -> Instanz:
    (instanz.ziel / MARKIERUNG).unlink()
    return instanz


@pytest.fixture
def owner(instanz: Instanz) -> Iterator[Engine]:
    engine = erzeuge_engine(instanz.datenbank.owner_url)
    yield engine
    engine.dispose()


def test_name_der_markierung() -> None:
    assert MARKIERUNG == "finanzmanager-sicherungsziel.txt"


def test_ohne_markierung_keine_sicherung(ohne_markierung: Instanz) -> None:
    with pytest.raises(SicherungNichtMoeglichError, match=MELDUNG):
        erstelle_sicherung(
            owner_url=ohne_markierung.datenbank.owner_url,
            ablage=ohne_markierung.ablage,
            ziel=ohne_markierung.ziel,
        )
    assert list(ohne_markierung.ziel.iterdir()) == []


def test_meldung_ohne_pfad(ohne_markierung: Instanz) -> None:
    """Die Meldung landet im Auftrag und im Protokoll des Dienstes; sie nennt keinen Pfad."""
    with pytest.raises(SicherungNichtMoeglichError) as fehler:
        erstelle_sicherung(
            owner_url=ohne_markierung.datenbank.owner_url,
            ablage=None,
            ziel=ohne_markierung.ziel,
        )
    assert str(ohne_markierung.ziel) not in str(fehler.value)
    assert MARKIERUNG in str(fehler.value)


def test_mit_markierung_wird_gesichert(instanz: Instanz) -> None:
    ergebnis = erstelle_sicherung(
        owner_url=instanz.datenbank.owner_url, ablage=instanz.ablage, ziel=instanz.ziel
    )
    assert ergebnis.pfad.exists()
    # Die Aufbewahrung lässt die Markierung stehen.
    assert (instanz.ziel / MARKIERUNG).is_file()


def test_auftrag_scheitert_ohne_markierung(ohne_markierung: Instanz, owner: Engine) -> None:
    with ohne_markierung.sitzung() as session:
        auftrag_id = lege_auftrag_an(
            session, haushalt_id=ohne_markierung.haushalt_id, anlass="passwort_geaendert"
        )
        session.commit()

    ids: list[uuid.UUID] = dienst.bearbeite_auftraege(
        owner,
        owner_url=ohne_markierung.datenbank.owner_url,
        ablage=ohne_markierung.ablage,
        ziel=ohne_markierung.ziel,
    )

    assert ids == [auftrag_id]
    with ohne_markierung.sitzung() as session:
        stand = lies_auftrag(
            session, haushalt_id=ohne_markierung.haushalt_id, auftrag_id=auftrag_id
        )
    assert stand is not None
    assert stand.status == "fehlgeschlagen"
    assert stand.fehler is not None
    assert MELDUNG in stand.fehler
    # Der Dienst legt die Markierung nie selbst an.
    assert list(ohne_markierung.ziel.iterdir()) == []


def test_taeglich_ohne_markierung_pause_wie_bei_anderen_fehlschlaegen(
    ohne_markierung: Instanz, capsys: pytest.CaptureFixture[str]
) -> None:
    vorher = jetzt()
    nicht_vor = dienst.sichere_taeglich(
        owner_url=ohne_markierung.datenbank.owner_url,
        ablage=ohne_markierung.ablage,
        ziel=ohne_markierung.ziel,
        uhrzeit=STANDARD_UHRZEIT,
        nicht_vor=None,
    )
    assert nicht_vor is not None
    assert nicht_vor - vorher >= dienst.NEUER_TAGESVERSUCH - timedelta(seconds=1)
    ausgabe = capsys.readouterr().out
    assert f"Tägliche Sicherung gescheitert: {MELDUNG}" in ausgabe
    assert re.search(r"Nächster Versuch frühestens \d\d\.\d\d\.\d{4} \d\d:\d\d UTC\.", ausgabe)
    assert list(ohne_markierung.ziel.iterdir()) == []


def test_befehlszeile_sichern_ohne_markierung(
    ohne_markierung: Instanz, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv(
        "FINANZMANAGER_MIGRATION_DATABASE_URL",
        ohne_markierung.datenbank.owner_url.render_as_string(hide_password=False),
    )
    monkeypatch.setenv("FINANZMANAGER_DOKUMENTE", str(ohne_markierung.ablage))
    monkeypatch.setenv("FINANZMANAGER_SICHERUNGEN", str(ohne_markierung.ziel))
    with pytest.raises(SystemExit, match=MELDUNG):
        main(["sichern"])
    assert list(ohne_markierung.ziel.iterdir()) == []


@pytest.mark.parametrize(
    "skript",
    [
        # Für installieren.sh und ausprobieren.sh.
        "installer/gemeinsam/sicherungsziel.sh",
        "installer/gemeinsam/aktualisieren.sh",
        "ausprobieren.ps1",
        "sichern.sh",
        "sichern.ps1",
    ],
)
def test_skripte_nennen_dieselbe_markierung(skript: str) -> None:
    assert MARKIERUNG in (REPO / skript).read_text(encoding="utf-8")
