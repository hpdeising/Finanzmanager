# SPDX-License-Identifier: AGPL-3.0-or-later
"""Alle Anmeldungen des Moduls Forderungen beim Kern; Ziel seines Entry Points.

``db`` meldet Tabellen für das Audit-Log und verschlüsselte Spalten an, ``api`` den Router,
``austausch`` Vermögenslage, Zahlungsplan und Zuordnung von Umsätzen, ``schreiben`` die Vorlagen.
Der MCP-Server und der Chat bekommen kein Werkzeug für Forderungen (Kap. 11.1).
"""

from app.module.forderungen import api, austausch, db, schreiben

__all__ = ["api", "austausch", "db", "schreiben"]
