# SPDX-License-Identifier: AGPL-3.0-or-later
"""API-Router des Moduls Verbindlichkeiten.

Der Import von ``dashboard`` meldet die Widgets des Moduls beim Kern an (Kap. 10).
"""

from app.module.verbindlichkeiten.api.dashboard import router as dashboard_router
from app.module.verbindlichkeiten.api.dokumente import router as dokumente_router
from app.module.verbindlichkeiten.api.routen import router
from app.module.verbindlichkeiten.api.schreiben import router as schreiben_router

__all__ = ["dashboard_router", "dokumente_router", "router", "schreiben_router"]
