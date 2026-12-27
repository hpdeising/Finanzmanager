# SPDX-License-Identifier: AGPL-3.0-or-later
"""API-Router des Moduls Depot; der Import meldet sie beim Kern an."""

from app.kern.web.routerregister import REGISTER, Modulrouter
from app.module.depot.api.auszuege import router as auszuege
from app.module.depot.api.kursabruf import router as kursabruf
from app.module.depot.api.routen import router

REGISTER.melde_an(Modulrouter("depot.depots", router, reihenfolge=400))
REGISTER.melde_an(Modulrouter("depot.kursabruf", kursabruf, reihenfolge=410))
REGISTER.melde_an(Modulrouter("depot.auszuege", auszuege, reihenfolge=420))

__all__ = ["auszuege", "kursabruf", "router"]
