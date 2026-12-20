# SPDX-License-Identifier: AGPL-3.0-or-later
"""Audit-Log (Fachkonzept 4.5, 11.1, E-55; Migration 0019).

Kern-Tabelle. Sie verweist auf Haushalt und Benutzer; auf die protokollierte Entität nur
allgemein über ``entitaet_typ`` und ``entitaet_id``, ohne Fremdschlüssel (E-17). Gespeichert
werden Zeitpunkt, Benutzer, Art des Zugangs, Entität, Aktion und bei einer Änderung die Namen
der geänderten Felder, nie Werte. Geschrieben wird sie von Triggern; die Laufzeitrolle liest
und fügt ein, ändert und löscht nichts.
"""

import uuid
from datetime import datetime
from typing import Final

from sqlalchemy import (
    ARRAY,
    BigInteger,
    CheckConstraint,
    DateTime,
    ForeignKey,
    ForeignKeyConstraint,
    Identity,
    Text,
    func,
)
from sqlalchemy import text as sql_text
from sqlalchemy.orm import Mapped, mapped_column

from app.kern.db import Basis

ANLEGEN: Final = "anlegen"
"""Aktion beim Anlegen; mit dem Zugang eines Sprachmodells für jeden Vorschlag (E-64)."""
AKTIONEN: Final = (ANLEGEN, "aendern", "loeschen")
"""Aktionen, die Trigger eintragen; Module melden ihre Tabellen mit diesen an."""
WIEDERHERSTELLEN: Final = "wiederherstellen"
"""Aktion, die nur die Wiederherstellung selbst einträgt, mit dem Zugang ``wiederherstellung``:
einmal für den Haushalt und je Benutzer, den sie nach seinem Entfernen zurückbringt
(Fachkonzept 11.1, E-56; Migration 0023)."""
LESEN: Final = "lesen"
"""Aktion, die nur der Zugang eines Sprachmodells einträgt, für jeden lesenden Werkzeugaufruf
(Fachkonzept 11.1, E-64; Migration 0038). Lesende Zugriffe von Personen stehen nicht darin
(P-24)."""
SPRACHMODELL: Final = "sprachmodell"
# Arten des Zugangs: die Anmeldung einer Person, die Wiederherstellung einer Sicherung und ab M9c
# der Zugang eines Sprachmodells (E-64).
ZUGAENGE: Final = ("anmeldung", "wiederherstellung", SPRACHMODELL)


def _werte_in(spalte: str, werte: tuple[str, ...]) -> str:
    return f"{spalte} IN ({', '.join(repr(w) for w in werte)})"


class AuditEintrag(Basis):
    """Ein Eintrag im Audit-Log; nur anhängend (E-55)."""

    __tablename__ = "audit_log"
    __table_args__ = (
        ForeignKeyConstraint(
            ["benutzer_id", "haushalt_id"], ["benutzer.id", "benutzer.haushalt_id"]
        ),
        CheckConstraint(_werte_in("aktion", (*AKTIONEN, WIEDERHERSTELLEN, LESEN)), name="aktion"),
        CheckConstraint(_werte_in("zugang", ZUGAENGE), name="zugang"),
        CheckConstraint(
            "(aktion = 'wiederherstellen') = (zugang = 'wiederherstellung')",
            name="wiederherstellung",
        ),
        CheckConstraint(
            "(aktion <> 'lesen' OR zugang = 'sprachmodell')"
            " AND (zugang <> 'sprachmodell' OR aktion IN ('lesen', 'anlegen'))",
            name="sprachmodell",
        ),
        CheckConstraint(
            "(aktion = 'aendern') = (felder IS NOT NULL)"
            " AND (felder IS NULL OR cardinality(felder) > 0)",
            name="felder_nur_bei_aenderung",
        ),
    )

    id: Mapped[int] = mapped_column(BigInteger, Identity(always=True), primary_key=True)
    haushalt_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("haushalt.id"), index=True)
    benutzer_id: Mapped[uuid.UUID] = mapped_column(index=True)
    zugang: Mapped[str] = mapped_column(Text, server_default=sql_text("'anmeldung'"))
    zeitpunkt: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    entitaet_typ: Mapped[str] = mapped_column(Text)
    """Name der Tabelle, z. B. ``akte``."""
    entitaet_id: Mapped[uuid.UUID] = mapped_column()
    """Bei Verknüpfungstabellen die Seite, zu der die Verknüpfung gehört (Kap. 4.5)."""
    aktion: Mapped[str] = mapped_column(Text)
    felder: Mapped[list[str] | None] = mapped_column(ARRAY(Text))
    """Namen der geänderten Felder, nur bei ``aendern``; nie Werte."""
