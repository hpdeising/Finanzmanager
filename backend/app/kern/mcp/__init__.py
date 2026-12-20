# SPDX-License-Identifier: AGPL-3.0-or-later
"""MCP-Server des Kerns: Register der Werkzeuge und Einstieg ``finanzmanager-mcp`` (M9c, E-64).

Module melden ihre Werkzeuge über ``REGISTER`` an. Den Server startet ``server.main``.
"""

from app.kern.mcp.haushalt import HAUSHALT  # meldet das Werkzeug des Kerns an
from app.kern.mcp.register import (
    REGISTER,
    Aufruf,
    EingabeAbgelehntError,
    Ergebnis,
    Gelesen,
    NichtGefundenError,
    Werkzeug,
    Werkzeugregister,
)

__all__ = [
    "HAUSHALT",
    "REGISTER",
    "Aufruf",
    "EingabeAbgelehntError",
    "Ergebnis",
    "Gelesen",
    "NichtGefundenError",
    "Werkzeug",
    "Werkzeugregister",
]
