# SPDX-License-Identifier: AGPL-3.0-or-later
"""Alle Anmeldungen des Moduls Depot beim Kern; Ziel seines Entry Points.

``db`` meldet Tabellen für das Audit-Log und verschlüsselte Spalten an, ``api`` die Router und das
Widget, ``austausch`` Vermögenslage, Zahlungsplan und Zuordnung von Umsätzen. Der MCP-Server und
der Chat bekommen kein Werkzeug für das Depot (Kap. 11.1).
"""

from app.module.depot import api, austausch, db

__all__ = ["api", "austausch", "db"]
