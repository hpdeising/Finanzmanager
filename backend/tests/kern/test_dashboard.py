# SPDX-License-Identifier: AGPL-3.0-or-later
"""Registrierung der Dashboard-Widgets (Fachkonzept Kap. 10).

Widgets sind registrierte Komponenten mit eigener API-Abfrage; ein Modul meldet sie beim Kern
an, ohne dass das Dashboard geändert wird (CLAUDE.md, Modulgrenzen).
"""

import pytest

from app.kern.dashboard import Bereich, Widget, Widgetregister


def widget(
    kennung: str,
    reihenfolge: int = 1,
    bereich: Bereich = Bereich.AUFGABEN,
    modulname: str | None = None,
    titel: str = "Titel",
) -> Widget:
    pfad = f"/api/{kennung.replace('.', '/')}"
    return Widget(kennung, titel, pfad, reihenfolge, bereich, modulname)


def test_anmelden_und_sortieren() -> None:
    register = Widgetregister()
    register.melde_an(widget("test.b", 20))
    register.melde_an(widget("test.a", 10))
    register.melde_an(widget("test.c", 10))
    assert [w.kennung for w in register.widgets()] == ["test.a", "test.c", "test.b"]


def test_bereich_geht_vor_reihenfolge() -> None:
    """Die Übersicht ordnet nach Bereich, erst darin nach Reihenfolge (Kap. 10)."""
    register = Widgetregister()
    register.melde_an(widget("test.system", 0, Bereich.SYSTEM))
    register.melde_an(widget("test.modul", 1, Bereich.MODUL, "Test"))
    register.melde_an(widget("test.lage", 2, Bereich.LAGE))
    register.melde_an(widget("test.tabelle", 3, Bereich.TABELLE))
    register.melde_an(widget("test.verlauf", 4, Bereich.VERLAUF))
    register.melde_an(widget("test.aufgaben", 5, Bereich.AUFGABEN))
    assert [w.bereich for w in register.widgets()] == list(Bereich)


def test_verlauf_steht_unter_den_aufgaben_und_ueber_den_tabellen() -> None:
    """Kap. 10, Entscheidung vom 28.12.2026 (E-83)."""
    assert list(Bereich)[:3] == [Bereich.AUFGABEN, Bereich.VERLAUF, Bereich.TABELLE]


def test_erfundenes_modul_meldet_widgets_ohne_aenderung_am_kern() -> None:
    """Ein neues Modul reiht sich allein durch seine Anmeldung ein; im Bereich ``modul`` bleiben
    die Widgets jedes Moduls beisammen, auch wenn sich die Reihenfolgen verschränken."""
    register = Widgetregister()
    register.melde_an(widget("alt.frist", 1))
    register.melde_an(widget("alt.summe", 5, Bereich.MODUL, "Altes Modul"))
    register.melde_an(widget("alt.status", 7, Bereich.MODUL, "Altes Modul"))
    register.melde_an(widget("sparziele.stand", 6, Bereich.MODUL, "Sparziele"))
    register.melde_an(widget("sparziele.faellig", 2))
    register.melde_an(widget("sparziele.ziele", 3, Bereich.TABELLE))
    register.melde_an(widget("sparziele.ruecklage", 4, Bereich.LAGE))
    assert [w.kennung for w in register.widgets()] == [
        "alt.frist",
        "sparziele.faellig",
        "sparziele.ziele",
        "sparziele.ruecklage",
        "alt.summe",
        "alt.status",
        "sparziele.stand",
    ]


@pytest.mark.parametrize(
    ("bereich", "modulname"),
    [(Bereich.MODUL, None), (Bereich.MODUL, ""), (Bereich.AUFGABEN, "Test")],
)
def test_modulname_gehoert_zum_bereich_modul(bereich: Bereich, modulname: str | None) -> None:
    with pytest.raises(ValueError, match="Modulnamen"):
        widget("test.a", bereich=bereich, modulname=modulname)


def test_ein_modul_hat_nur_einen_namen() -> None:
    register = Widgetregister()
    register.melde_an(widget("test.frist"))
    register.melde_an(widget("test.a", bereich=Bereich.MODUL, modulname="Test"))
    with pytest.raises(ValueError, match="anderen Namen"):
        register.melde_an(widget("test.b", bereich=Bereich.MODUL, modulname="Anders"))


def test_gleiche_anmeldung_zweimal_ist_harmlos() -> None:
    register = Widgetregister()
    eintrag = widget("test.a")
    register.melde_an(eintrag)
    register.melde_an(eintrag)
    assert register.widgets() == (eintrag,)


def test_andere_anmeldung_unter_derselben_kennung() -> None:
    register = Widgetregister()
    register.melde_an(widget("test.a"))
    with pytest.raises(ValueError, match="schon"):
        register.melde_an(widget("test.a", titel="Anders"))
    with pytest.raises(ValueError, match="schon"):
        register.melde_an(widget("test.a", bereich=Bereich.TABELLE))


@pytest.mark.parametrize(
    ("kennung", "pfad"),
    [("ohne_modul", "/api/x"), ("Test.Gross", "/api/x"), ("test.a", "kein/pfad")],
)
def test_ungueltige_angaben(kennung: str, pfad: str) -> None:
    """Kennung ``<modul>.<name>`` wie Rollen und Buchungsarten (E-17); Pfad unter /api/."""
    with pytest.raises(ValueError, match=r"Kennung|Pfad"):
        Widget(kennung, "Titel", pfad, reihenfolge=1, bereich=Bereich.AUFGABEN)
