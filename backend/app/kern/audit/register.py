# SPDX-License-Identifier: AGPL-3.0-or-later
"""Anmeldung der protokollierten Tabellen (Fachkonzept 4.5, E-55).

Jedes Modul meldet beim Kern an, welche seiner Tabellen das Audit-Log protokolliert, mit der
Spalte, die die Entität bezeichnet, und den Spalten, deren Änderung kein Eintrag ist. Die
Trigger selbst legen Migrationen an; ein Test prüft, dass Datenbank und Register
übereinstimmen.
"""

import re
from dataclasses import dataclass
from typing import Final

from app.kern.audit.modelle import AKTIONEN

_NAME: Final = re.compile(r"[a-z][a-z0-9_]*")
AKTIONEN_ALLE: Final = frozenset(AKTIONEN)


@dataclass(frozen=True, slots=True)
class Protokolliert:
    """Eine protokollierte Tabelle.

    ``entitaet`` ist die Spalte mit der ID der Entität (UUID). Bei Verknüpfungstabellen ist
    das die Seite, zu der die Verknüpfung gehört, etwa ``akte_id``. ``ohne`` nennt Spalten,
    deren Änderung allein keinen Eintrag erzeugt, etwa die Sperre nach Fehlversuchen: Sie
    gehört zur Anmeldung, und Anmeldungen stehen nicht im Audit-Log (P-24). ``aktionen``
    nennt, was protokolliert wird; am Haushalt nur Änderungen, etwa der Betriebsart.
    """

    tabelle: str
    entitaet: str = "id"
    ohne: frozenset[str] = frozenset()
    aktionen: frozenset[str] = AKTIONEN_ALLE

    def __post_init__(self) -> None:
        for name in (self.tabelle, self.entitaet, *self.ohne):
            if _NAME.fullmatch(name) is None:
                msg = f"Ungültiger Name einer Tabelle oder Spalte: {name!r}."
                raise ValueError(msg)
        if not self.aktionen or not self.aktionen <= AKTIONEN_ALLE:
            msg = f"Aktionen müssen aus {sorted(AKTIONEN_ALLE)} stammen."
            raise ValueError(msg)


class Protokollregister:
    """Angemeldete Tabellen; dieselbe Anmeldung zweimal ist harmlos, eine andere ein Fehler."""

    def __init__(self) -> None:
        self._tabellen: dict[str, Protokolliert] = {}

    def melde_an(self, eintrag: Protokolliert) -> None:
        vorhanden = self._tabellen.get(eintrag.tabelle)
        if vorhanden is not None and vorhanden != eintrag:
            msg = f"Die Tabelle {eintrag.tabelle} ist schon anders angemeldet."
            raise ValueError(msg)
        self._tabellen[eintrag.tabelle] = eintrag

    def tabellen(self) -> tuple[Protokolliert, ...]:
        return tuple(sorted(self._tabellen.values(), key=lambda e: e.tabelle))


# Das Register der laufenden Anwendung; Kern und Module melden sich beim Import an.
REGISTER: Final = Protokollregister()

# Tabellen des Kerns (Kap. 11.1): Benutzer, Betriebsart, Passwörter und
# Wiederherstellungsschlüssel (nur „geändert“), Zugänge von Sprachmodellen (Freischalten und
# Widerruf, M9c), Einrichtungen des Chats (M9d), Dokumente und Importe. Der Haushalt entsteht
# einmal bei der Einrichtung; protokolliert wird seine Änderung, etwa der Betriebsart.
for _eintrag in (
    Protokolliert("haushalt", aktionen=frozenset({"aendern"})),
    Protokolliert("benutzer", ohne=frozenset({"heimnetz_gesperrt_bis"})),
    Protokolliert("schluessel_umschlag", entitaet="benutzer_id"),
    Protokolliert("benutzerschluessel", entitaet="benutzer_id"),
    Protokolliert("dek_umschlag", entitaet="benutzer_id"),
    Protokolliert("sprachmodell_zugang", entitaet="benutzer_id"),
    Protokolliert("chat_einrichtung", entitaet="benutzer_id", ohne=frozenset({"geaendert_am"})),
    Protokolliert("einladung"),
    Protokolliert("schluesselwechsel"),
    Protokolliert("dokument"),
    Protokolliert("csv_profil"),
    Protokolliert("import_lauf"),
    Protokolliert("import_zeile"),
    Protokolliert("import_zeile_buchung", entitaet="zeile_id"),
):
    REGISTER.melde_an(_eintrag)
