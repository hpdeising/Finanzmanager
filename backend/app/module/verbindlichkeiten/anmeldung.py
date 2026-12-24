# SPDX-License-Identifier: AGPL-3.0-or-later
"""Alle Anmeldungen des Moduls Verbindlichkeiten beim Kern; Ziel seines Entry Points.

``lade_module()`` lädt diese Datei in jedem Prozess, der die Anmeldungen braucht: Web-API,
Schlüsselwechsel (in der Web-API) und Wiederherstellung im Dienst ``werkzeug``. Der Import von
``db`` meldet Tabellen für das Audit-Log und verschlüsselte Spalten an, der von ``api`` Router
und Dashboard-Widgets, der von ``austausch`` die Schnittstellen zu anderen
Modulen (E-72), der von ``werkzeuge`` die lesenden Werkzeuge des MCP-Servers (E-64).
"""

from app.module.verbindlichkeiten import api, austausch, db, uebernahme, werkzeuge

__all__ = ["api", "austausch", "db", "uebernahme", "werkzeuge"]
