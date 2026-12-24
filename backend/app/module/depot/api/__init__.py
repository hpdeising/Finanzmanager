# SPDX-License-Identifier: AGPL-3.0-or-later
"""API-Router des Moduls Depot; der Import meldet ihn beim Kern an."""

from app.kern.web.routerregister import REGISTER, Modulrouter
from app.module.depot.api.routen import router

REGISTER.melde_an(Modulrouter("depot.depots", router, reihenfolge=400))

__all__ = ["router"]
