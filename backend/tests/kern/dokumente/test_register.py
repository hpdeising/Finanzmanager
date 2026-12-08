# SPDX-License-Identifier: AGPL-3.0-or-later
"""Anmeldung von Vorlagen beim Kern (CLAUDE.md, Modulgrenzen; Fachkonzept Kap. 9)."""

from pathlib import Path

import pytest

from app.kern.dokumente import VORLAGEN_VERZEICHNIS, Vorlage, Vorlagenregister


def test_anmelden_und_finden() -> None:
    register = Vorlagenregister()
    vorlage = Vorlage("test.brief", "Brief", "test/brief.docx")
    register.melde_an(vorlage)
    register.melde_an(vorlage)
    assert register.vorlage("test.brief") is vorlage
    assert register.vorlagen() == (vorlage,)
    assert vorlage.pfad() == VORLAGEN_VERZEICHNIS / "test" / "brief.docx"
    assert vorlage.pfad(Path("/x")) == Path("/x/test/brief.docx")


def test_unbekannte_vorlage() -> None:
    with pytest.raises(LookupError, match=r"test\.fehlt"):
        Vorlagenregister().vorlage("test.fehlt")


def test_andere_anmeldung_unter_derselben_kennung() -> None:
    register = Vorlagenregister()
    register.melde_an(Vorlage("test.brief", "Brief", "test/brief.docx"))
    with pytest.raises(ValueError, match="schon"):
        register.melde_an(Vorlage("test.brief", "Anders", "test/brief.docx"))


@pytest.mark.parametrize(
    ("kennung", "datei"),
    [
        ("ohne_modul", "test/a.docx"),
        ("test.a", "anderes_modul/a.docx"),
        ("test.a", "test/../a.docx"),
        ("test.a", "/test/a.docx"),
        ("test.a", "test/a.txt"),
    ],
)
def test_ungueltige_angaben(kennung: str, datei: str) -> None:
    """Kennung ``<modul>.<name>`` (E-17); die Datei liegt im Ordner des Moduls."""
    with pytest.raises(ValueError, match=r"Kennung|Datei"):
        Vorlage(kennung, "Titel", datei)


def test_verzeichnis_der_vorlagen() -> None:
    assert VORLAGEN_VERZEICHNIS.name == "vorlagen"
    assert (VORLAGEN_VERZEICHNIS / "verbindlichkeiten").is_dir()
