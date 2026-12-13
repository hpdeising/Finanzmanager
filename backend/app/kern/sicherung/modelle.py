# SPDX-License-Identifier: AGPL-3.0-or-later
"""Tabellen ``sicherungsschluessel``, ``sicherungsauftrag`` und ``sicherungsstand``.

Kern-Tabellen (Fachkonzept 4.5, 11.1, E-44); sie verweisen nur auf den Haushalt (E-17). Den
Sicherungsschlüssel (Migration 0010) legt die Laufzeitrolle an und liest ihn; ersetzt wird er
nur beim Schlüsselwechsel (E-52, Migration 0022), gelöscht nie. Aufträge an den
Sicherungsdienst (Migration 0014) legt sie an und liest sie; ändern darf sie nur der Dienst.
Den Stand der Sicherung (Migration 0016) liest sie nur; schreiben darf ihn allein die
Eigentümerrolle (E-19).
"""

import uuid
from datetime import datetime
from typing import Final, Literal

from sqlalchemy import CheckConstraint, DateTime, ForeignKey, LargeBinary, Text, func
from sqlalchemy import text as sql_text
from sqlalchemy.orm import Mapped, mapped_column

from app.kern.db import Basis


class Sicherungsschluessel(Basis):
    __tablename__ = "sicherungsschluessel"
    __table_args__ = (
        CheckConstraint("octet_length(oeffentlich) = 32", name="oeffentlich_laenge"),
        CheckConstraint("octet_length(privat) = 60", name="privat_laenge"),
    )

    haushalt_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("haushalt.id"), primary_key=True)
    oeffentlich: Mapped[bytes] = mapped_column(LargeBinary)
    """Öffentlicher Schlüssel (X25519, roh); verschlüsselt jede Sicherung."""
    privat: Mapped[bytes] = mapped_column(LargeBinary)
    """Privater Schlüssel, mit dem DEK umschlossen (Nonce, Chiffrat, Tag)."""
    angelegt_am: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )


Anlass = Literal[
    "passwort_geaendert",
    "passwort_zurueckgesetzt",
    "wiederherstellungsschluessel_bestaetigt",
    "einladung_angenommen",
    "schluesselwechsel_beendet",
]
Status = Literal["offen", "laeuft", "fertig", "fehlgeschlagen"]

_ERGEBNIS: Final = (
    "(status = 'offen' AND begonnen_am IS NULL AND beendet_am IS NULL"
    " AND datei IS NULL AND fehler IS NULL)"
    " OR (status = 'laeuft' AND begonnen_am IS NOT NULL AND beendet_am IS NULL"
    " AND datei IS NULL AND fehler IS NULL)"
    " OR (status = 'fertig' AND begonnen_am IS NOT NULL AND beendet_am IS NOT NULL"
    " AND datei IS NOT NULL AND fehler IS NULL)"
    " OR (status = 'fehlgeschlagen' AND begonnen_am IS NOT NULL AND beendet_am IS NOT NULL"
    " AND datei IS NULL AND fehler IS NOT NULL)"
)


class Sicherungsauftrag(Basis):
    """Auftrag an den Dienst ``sicherung`` (Fachkonzept 11.1, E-44; Migration 0014).

    Die Laufzeitrolle legt ihn mit ``haushalt_id`` und ``anlass`` an und liest ihn; Status,
    Zeitpunkte und Ergebnis setzt nur der Dienst mit der Eigentümerrolle.
    """

    __tablename__ = "sicherungsauftrag"
    __table_args__ = (
        CheckConstraint(
            "anlass IN ('passwort_geaendert', 'passwort_zurueckgesetzt',"
            " 'wiederherstellungsschluessel_bestaetigt', 'einladung_angenommen',"
            " 'schluesselwechsel_beendet')",
            name="anlass",
        ),
        CheckConstraint(_ERGEBNIS, name="ergebnis"),
    )

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, server_default=func.gen_random_uuid())
    haushalt_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("haushalt.id"))
    anlass: Mapped[str] = mapped_column(Text)
    status: Mapped[str] = mapped_column(Text, server_default=sql_text("'offen'"))
    angelegt_am: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )
    begonnen_am: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    beendet_am: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    datei: Mapped[str | None] = mapped_column(Text)
    """Nur der Dateiname der Sicherung, kein Pfad."""
    fehler: Mapped[str | None] = mapped_column(Text)
    """Meldung für die Oberfläche; nennt keine Inhalte."""


Ergebnis = Literal["erfolg", "ziel_ohne_markierung", "fehlgeschlagen"]


class SicherungsstandZeile(Basis):
    """Letzter Versuch und letzte gelungene Sicherung je Haushalt (Fachkonzept 11.1).

    Migration 0016. Keine Inhalte, Pfade oder Fehlertexte.
    """

    __tablename__ = "sicherungsstand"
    __table_args__ = (
        CheckConstraint(
            "ergebnis IN ('erfolg', 'ziel_ohne_markierung', 'fehlgeschlagen')", name="ergebnis"
        ),
        CheckConstraint(
            "(ergebnis = 'erfolg' AND erfolg_am IS NOT NULL AND erfolg_am = versuch_am)"
            " OR (ergebnis <> 'erfolg' AND (erfolg_am IS NULL OR erfolg_am <= versuch_am))",
            name="erfolg",
        ),
    )

    haushalt_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("haushalt.id"), primary_key=True)
    versuch_am: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    ergebnis: Mapped[str] = mapped_column(Text)
    erfolg_am: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
