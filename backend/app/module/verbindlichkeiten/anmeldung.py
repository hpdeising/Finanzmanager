# SPDX-License-Identifier: AGPL-3.0-or-later
"""Alle Anmeldungen des Moduls Verbindlichkeiten beim Kern; Ziel seines Entry Points.

``lade_module()`` lädt diese Datei in jedem Prozess, der die Anmeldungen braucht: Web-API,
Schlüsselwechsel (in der Web-API) und Wiederherstellung im Dienst ``werkzeug``. Der Import von
``db`` meldet Tabellen für das Audit-Log und verschlüsselte Spalten an, der von ``api`` Router
und Dashboard-Widgets.
"""

from app.module.verbindlichkeiten import api, db, uebernahme

__all__ = ["api", "db", "uebernahme"]
