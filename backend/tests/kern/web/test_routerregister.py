# SPDX-License-Identifier: AGPL-3.0-or-later
"""Anmeldung der Router von Modulen beim Kern (CLAUDE.md, Modulgrenzen)."""

import pytest
from fastapi import APIRouter

from app.kern.web.routerregister import Modulrouter, Routerregister


def test_router_kommen_nach_reihenfolge_und_kennung() -> None:
    register = Routerregister()
    b = Modulrouter("b.liste", APIRouter(prefix="/api/b"), reihenfolge=2)
    a2 = Modulrouter("a.zwei", APIRouter(prefix="/api/a"), reihenfolge=1)
    a1 = Modulrouter("a.eins", APIRouter(prefix="/api/a"), reihenfolge=1)
    for eintrag in (b, a2, a1):
        register.melde_an(eintrag)
    assert register.router() == (a1, a2, b)


def test_dieselbe_anmeldung_zweimal_ist_harmlos() -> None:
    register = Routerregister()
    eintrag = Modulrouter("a.liste", APIRouter(prefix="/api/a"), reihenfolge=1)
    register.melde_an(eintrag)
    register.melde_an(eintrag)
    assert register.router() == (eintrag,)


def test_ein_anderer_router_unter_derselben_kennung_ist_ein_fehler() -> None:
    register = Routerregister()
    register.melde_an(Modulrouter("a.liste", APIRouter(prefix="/api/a"), reihenfolge=1))
    with pytest.raises(ValueError, match=r"a\.liste"):
        register.melde_an(Modulrouter("a.liste", APIRouter(prefix="/api/a"), reihenfolge=1))


@pytest.mark.parametrize("kennung", ["liste", "A.liste", "a.b.c", "a-b.liste", ""])
def test_kennung_hat_die_form_modul_punkt_name(kennung: str) -> None:
    with pytest.raises(ValueError, match="Kennung"):
        Modulrouter(kennung, APIRouter(prefix="/api/a"), reihenfolge=1)


@pytest.mark.parametrize("prefix", ["", "/a", "/apix/a", "/api"])
def test_router_liegt_unter_api(prefix: str) -> None:
    with pytest.raises(ValueError, match="/api/"):
        Modulrouter("a.liste", APIRouter(prefix=prefix), reihenfolge=1)
