# SPDX-License-Identifier: AGPL-3.0-or-later
"""Tabelle ``dokument`` (Fachkonzept 4.5, 11.1; Migration 0008).

Kern-Tabelle; sie verweist nur auf Kern-Tabellen (E-17). Der Inhalt liegt verschlüsselt in der
Ablage (``ablage.py``), nicht in der Datenbank. Welche Akte oder welches Ereignis ein Dokument
belegt, hält das Modul in eigenen Tabellen fest. Die Laufzeitrolle legt Dokumente an und löscht
sie (Entscheidung vom 08.12.2026); ändern kann sie keines.
"""

import uuid
from datetime import datetime

from sqlalchemy import CheckConstraint, DateTime, ForeignKey, Integer, LargeBinary, Text, func
from sqlalchemy.orm import Mapped, mapped_column

from app.kern.db import Basis

DATEIARTEN = ("pdf", "jpeg", "png")
HOECHSTGROESSE = 20 * 1024 * 1024
"""Größte Datei in Byte: 20 MiB (Entscheidung vom 08.12.2026)."""


class Dokument(Basis):
    __tablename__ = "dokument"
    __table_args__ = (
        CheckConstraint("art IN (" + ", ".join(f"'{art}'" for art in DATEIARTEN) + ")", name="art"),
        CheckConstraint(
            "char_length(dateiname) BETWEEN 1 AND 255 AND dateiname = btrim(dateiname)"
            " AND dateiname !~ '[[:cntrl:]/\\\\]'",
            name="dateiname_format",
        ),
        CheckConstraint("octet_length(sha256) = 32", name="sha256_laenge"),
        CheckConstraint(f"groesse BETWEEN 1 AND {HOECHSTGROESSE}", name="groesse"),
        CheckConstraint("schluesselversion >= 1", name="schluesselversion"),
    )

    id: Mapped[uuid.UUID] = mapped_column(
        primary_key=True, default=uuid.uuid4, server_default=func.gen_random_uuid()
    )
    haushalt_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("haushalt.id"), index=True)
    art: Mapped[str] = mapped_column(Text)
    dateiname: Mapped[str] = mapped_column(Text)
    sha256: Mapped[bytes] = mapped_column(LargeBinary)
    """SHA-256 des Klartexts; geprüft nach jedem Entschlüsseln."""
    groesse: Mapped[int] = mapped_column(Integer)
    """Größe des Klartexts in Byte."""
    schluesselversion: Mapped[int] = mapped_column(Integer)
    angelegt_am: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )
