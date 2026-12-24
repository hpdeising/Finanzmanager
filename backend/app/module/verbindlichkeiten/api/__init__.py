# SPDX-License-Identifier: AGPL-3.0-or-later
"""API-Router des Moduls Verbindlichkeiten.

Der Import von ``dashboard`` meldet die Widgets des Moduls beim Kern an (Kap. 10). Die sieben
Router meldet das Modul hier beim Kern an; die Web-API bindet sie in dieser Reihenfolge ein.
"""

from app.kern.web.routerregister import REGISTER, Modulrouter
from app.module.verbindlichkeiten.api.auslesen import router as auslesen_router
from app.module.verbindlichkeiten.api.chat import router as chat_router
from app.module.verbindlichkeiten.api.dashboard import router as dashboard_router
from app.module.verbindlichkeiten.api.dokumente import router as dokumente_router
from app.module.verbindlichkeiten.api.routen import router
from app.module.verbindlichkeiten.api.schreiben import router as schreiben_router
from app.module.verbindlichkeiten.api.vorschlaege import router as vorschlaege_router

REGISTER.melde_an(Modulrouter("verbindlichkeiten.akten", router, reihenfolge=1))
REGISTER.melde_an(Modulrouter("verbindlichkeiten.dashboard", dashboard_router, reihenfolge=2))
REGISTER.melde_an(Modulrouter("verbindlichkeiten.dokumente", dokumente_router, reihenfolge=3))
REGISTER.melde_an(Modulrouter("verbindlichkeiten.schreiben", schreiben_router, reihenfolge=4))
REGISTER.melde_an(Modulrouter("verbindlichkeiten.vorschlaege", vorschlaege_router, reihenfolge=5))
REGISTER.melde_an(Modulrouter("verbindlichkeiten.chat", chat_router, reihenfolge=6))
REGISTER.melde_an(Modulrouter("verbindlichkeiten.auslesen", auslesen_router, reihenfolge=7))

__all__ = [
    "auslesen_router",
    "chat_router",
    "dashboard_router",
    "dokumente_router",
    "router",
    "schreiben_router",
    "vorschlaege_router",
]
