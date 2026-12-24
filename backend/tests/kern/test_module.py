# SPDX-License-Identifier: AGPL-3.0-or-later
"""Module laden: ohne installiertes Modul scheitert der Kern laut (CLAUDE.md, Modulgrenzen).

Die Tests ersetzen ``entry_points`` nur im Test; das installierte Paket bleibt unverändert.
Sie brauchen weder Netzwerk noch Datenbank.
"""

import io
import sys
from importlib.metadata import EntryPoints
from pathlib import Path

import pytest
from sqlalchemy.orm import sessionmaker

from app.api import erzeuge_app
from app.kern import module
from app.kern.module import GRUPPE, ModuleFehlenError, lade_module
from app.kern.sicherung.__main__ import main
from app.kern.sicherung.wiederherstellen import stelle_wieder_her


@pytest.fixture
def ohne_module(monkeypatch: pytest.MonkeyPatch) -> None:
    """Als wäre kein Modul installiert: keine Einträge der Gruppe."""

    def keine(*, group: str) -> EntryPoints:
        assert group == GRUPPE
        return EntryPoints(())

    monkeypatch.setattr(module, "entry_points", keine)


@pytest.mark.usefixtures("ohne_module")
def test_ohne_module_scheitert_lade_module() -> None:
    with pytest.raises(ModuleFehlenError) as fehler:
        lade_module()
    meldung = str(fehler.value)
    assert "kein Modul der Gruppe finanzmanager.module installiert" in meldung
    assert "Backend-Paket neu installieren" in meldung
    assert "uv sync" in meldung


def test_mit_den_modulen_liefert_lade_module_ihre_namen() -> None:
    assert lade_module() == ("depot", "forderungen", "konten", "liquiditaet", "verbindlichkeiten")


@pytest.mark.usefixtures("ohne_module")
def test_wiederherstellung_beginnt_ohne_module_nicht(tmp_path: Path) -> None:
    """Die Wiederherstellung bricht ab, bevor sie die Sicherung oder eine Datenbank anfasst.
    Gäbe es diese Prüfung nicht, scheiterte sie an etwas anderem."""
    datei = tmp_path / "gibt-es-nicht.fmsicherung"
    with pytest.raises(ModuleFehlenError):
        stelle_wieder_her(
            datei,
            "geheim",
            admin_url="postgresql+psycopg://niemand@127.0.0.1:1/nirgends",
            owner_url="postgresql+psycopg://niemand@127.0.0.1:1/nirgends",
            ablage=None,
        )


@pytest.mark.usefixtures("ohne_module")
def test_befehlszeile_faengt_den_fehler_nicht_ab(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Der Befehl im Dienst ``werkzeug`` macht daraus keine Warnung: Der Fehler geht durch."""
    datei = tmp_path / "sicherung.fmsicherung"
    datei.write_bytes(b"keine echte Sicherung")
    for variable in ("FINANZMANAGER_MIGRATION_DATABASE_URL", "FINANZMANAGER_ADMIN_DATABASE_URL"):
        monkeypatch.setenv(variable, "postgresql+psycopg://niemand@127.0.0.1:1/nirgends")
    monkeypatch.setattr(sys, "stdin", io.StringIO("geheim\n"))
    with pytest.raises(ModuleFehlenError):
        main(["wiederherstellen", str(datei)])
    assert datei.read_bytes() == b"keine echte Sicherung"


@pytest.mark.usefixtures("ohne_module")
def test_ohne_module_startet_die_api_nicht() -> None:
    """Die Web-API findet ihre Module nur über ``lade_module()``; ohne Modul baut sie keine App,
    auch wenn Module im Prozess schon importiert sind."""
    with pytest.raises(ModuleFehlenError):
        erzeuge_app(sitzungen=sessionmaker())
