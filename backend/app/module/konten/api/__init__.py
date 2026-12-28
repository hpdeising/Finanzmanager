# SPDX-License-Identifier: AGPL-3.0-or-later
"""API-Router des Moduls Konten; der Import meldet sie beim Kern an."""

from app.kern.web.routerregister import REGISTER, Modulrouter
from app.module.konten.api.auszuege import router as auszugs_router
from app.module.konten.api.gegenseiten import router as gegenseiten_router
from app.module.konten.api.routen import router
from app.module.konten.api.wechselkurse import router as wechselkurs_router

REGISTER.melde_an(Modulrouter("konten.konten", router, reihenfolge=200))
REGISTER.melde_an(Modulrouter("konten.wechselkurse", wechselkurs_router, reihenfolge=201))
REGISTER.melde_an(Modulrouter("konten.auszuege", auszugs_router, reihenfolge=202))
REGISTER.melde_an(Modulrouter("konten.gegenseiten", gegenseiten_router, reihenfolge=203))

__all__ = ["auszugs_router", "gegenseiten_router", "router", "wechselkurs_router"]
