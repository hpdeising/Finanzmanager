# SPDX-License-Identifier: AGPL-3.0-or-later
"""Alle Anmeldungen des Moduls Konten beim Kern; Ziel seines Entry Points.

``db`` meldet Tabellen für das Audit-Log und verschlüsselte Spalten an, ``api`` den Router,
``austausch`` Vermögenslage und Geldbestände, ``wiederkehrend`` die Regelzahlungen. Der
MCP-Server und der Chat bekommen kein Werkzeug für Konten (Kap. 11.1).
"""

from app.module.konten import api, austausch, db, wiederkehrend

__all__ = ["api", "austausch", "db", "wiederkehrend"]
