# SPDX-License-Identifier: AGPL-3.0-or-later
"""API-Router des Moduls Liquidität.

Der Import meldet das Dashboard-Widget des Moduls beim Kern an (Kap. 10).
"""

from app.module.liquiditaet.api.routen import router

__all__ = ["router"]
