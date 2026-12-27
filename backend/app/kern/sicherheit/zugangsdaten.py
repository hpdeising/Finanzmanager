# SPDX-License-Identifier: AGPL-3.0-or-later
"""Tabellen der Module mit Zugangsdaten für fremde Dienste (Fachkonzept 11.1, E-66, E-73).

Ein Modul, das für eine Person etwa einen API-Schlüssel speichert, meldet seine Tabelle hier an,
beim Import wie seine Router und Texte; der Kern importiert dafür kein Modul. Ihre Zeilen löscht
der Kern in denselben Fällen wie die Einrichtung des Chats: bei „Passwort vergessen“, beim
Entfernen oder Deaktivieren der Person und nach einer Wiederherstellung. Was die Person selbst
entfernt, löscht das Modul.
"""

import uuid
from typing import Final

from sqlalchemy import Connection, Table, delete
from sqlalchemy.orm import Session


class Zugangsdatenregister:
    """Angemeldete Tabellen; dieselbe Anmeldung zweimal ist harmlos."""

    def __init__(self) -> None:
        self._tabellen: dict[str, Table] = {}

    def melde_an(self, tabelle: Table) -> None:
        """``tabelle`` gehört je Zeile genau einer Person, in der Spalte ``benutzer_id``."""
        if "benutzer_id" not in tabelle.c:
            msg = f"Der Tabelle {tabelle.name} fehlt die Spalte benutzer_id."
            raise ValueError(msg)
        self._tabellen[tabelle.name] = tabelle

    def tabellen(self) -> tuple[str, ...]:
        return tuple(sorted(self._tabellen))

    def loesche(self, session: Session, benutzer_id: uuid.UUID) -> None:
        """Alle Zugangsdaten der Person löschen, ohne Commit."""
        for name in self.tabellen():
            tabelle = self._tabellen[name]
            session.execute(delete(tabelle).where(tabelle.c.benutzer_id == benutzer_id))

    def loesche_alle(self, verbindung: Connection) -> None:
        """Alle Zugangsdaten aller Personen löschen, etwa nach einer Wiederherstellung."""
        for name in self.tabellen():
            verbindung.execute(delete(self._tabellen[name]))


# Das Register des laufenden Prozesses; Module melden sich beim Import an.
REGISTER: Final = Zugangsdatenregister()
