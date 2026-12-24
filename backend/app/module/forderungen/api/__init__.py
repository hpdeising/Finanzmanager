# SPDX-License-Identifier: AGPL-3.0-or-later
"""API-Router des Moduls Forderungen; der Import meldet ihn beim Kern an."""

from app.kern.web.routerregister import REGISTER, Modulrouter
from app.module.forderungen.api.routen import router

REGISTER.melde_an(Modulrouter("forderungen.forderungen", router, reihenfolge=300))

__all__ = ["router"]
