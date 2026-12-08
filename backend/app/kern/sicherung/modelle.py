# SPDX-License-Identifier: AGPL-3.0-or-later
"""Tabelle ``sicherungsschluessel`` (Fachkonzept 4.5, 11.1, E-44; Migration 0010).

Kern-Tabelle; sie verweist nur auf den Haushalt (E-17). Die Laufzeitrolle legt den Schlüssel
an und liest ihn; geändert oder gelöscht wird er nie.
"""

import uuid
from datetime import datetime

from sqlalchemy import CheckConstraint, DateTime, ForeignKey, LargeBinary, func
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
