# SPDX-License-Identifier: AGPL-3.0-or-later
"""API-Router des Moduls Liquidität.

Der Import meldet das Dashboard-Widget des Moduls beim Kern an (Kap. 10), dazu hier den Router.
Die Reihenfolge 100 stellt ihn hinter die Router von Verbindlichkeiten, ohne dass ein Modul das
andere kennt (wie beim Widget).
"""

from app.kern.web.routerregister import REGISTER, Modulrouter
from app.module.liquiditaet.api.routen import router

REGISTER.melde_an(Modulrouter("liquiditaet.staende", router, reihenfolge=100))

__all__ = ["router"]
