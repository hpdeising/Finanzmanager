# SPDX-License-Identifier: AGPL-3.0-or-later
"""Registrierung der Dashboard-Widgets (Fachkonzept Kap. 10).

Widgets sind registrierte Komponenten mit eigener API-Abfrage; ein Modul meldet sie beim Kern
an, ohne dass das Dashboard geändert wird (CLAUDE.md, Modulgrenzen).
"""

import pytest

from app.kern.dashboard import Widget, Widgetregister


def test_anmelden_und_sortieren() -> None:
    register = Widgetregister()
    register.melde_an(Widget("test.b", "B", "/api/test/b", reihenfolge=20))
    register.melde_an(Widget("test.a", "A", "/api/test/a", reihenfolge=10))
    register.melde_an(Widget("test.c", "C", "/api/test/c", reihenfolge=10))
    assert [w.kennung for w in register.widgets()] == ["test.a", "test.c", "test.b"]


def test_breit_meldet_das_modul_an() -> None:
    """Ohne Angabe ist ein Widget schmal; ``breit`` kommt mit der Anmeldung (Kap. 10)."""
    register = Widgetregister()
    register.melde_an(Widget("test.a", "A", "/api/test/a", reihenfolge=1))
    register.melde_an(Widget("test.b", "B", "/api/test/b", reihenfolge=2, breit=True))
    assert [w.breit for w in register.widgets()] == [False, True]
    with pytest.raises(ValueError, match="schon"):
        register.melde_an(Widget("test.a", "A", "/api/test/a", reihenfolge=1, breit=True))


def test_gleiche_anmeldung_zweimal_ist_harmlos() -> None:
    register = Widgetregister()
    widget = Widget("test.a", "A", "/api/test/a", reihenfolge=10)
    register.melde_an(widget)
    register.melde_an(widget)
    assert register.widgets() == (widget,)


def test_andere_anmeldung_unter_derselben_kennung() -> None:
    register = Widgetregister()
    register.melde_an(Widget("test.a", "A", "/api/test/a", reihenfolge=10))
    with pytest.raises(ValueError, match="schon"):
        register.melde_an(Widget("test.a", "Anders", "/api/test/a", reihenfolge=10))


@pytest.mark.parametrize(
    ("kennung", "pfad"),
    [("ohne_modul", "/api/x"), ("Test.Gross", "/api/x"), ("test.a", "kein/pfad")],
)
def test_ungueltige_angaben(kennung: str, pfad: str) -> None:
    """Kennung ``<modul>.<name>`` wie Rollen und Buchungsarten (E-17); Pfad unter /api/."""
    with pytest.raises(ValueError, match=r"Kennung|Pfad"):
        Widget(kennung, "Titel", pfad, reihenfolge=1)
