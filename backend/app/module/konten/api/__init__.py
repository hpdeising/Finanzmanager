# SPDX-License-Identifier: AGPL-3.0-or-later
"""API-Router des Moduls Konten; der Import meldet ihn beim Kern an."""

from app.kern.web.routerregister import REGISTER, Modulrouter
from app.module.konten.api.routen import router

REGISTER.melde_an(Modulrouter("konten.konten", router, reihenfolge=200))

__all__ = ["router"]
