# SPDX-License-Identifier: AGPL-3.0-or-later
"""Benutzer und Sitzung (Fachkonzept 4.5, 11.1; Migration 0006).

Kern-Tabellen; sie verweisen nur auf Kern-Tabellen (E-17). Die Rechte der Laufzeitrolle setzt
die Migration: Benutzer werden nie gelöscht, an ihnen ändern sich nur Passwort-Hash,
Fehlversuche und Sperre; an einer Sitzung nur der Zeitpunkt der letzten Aktivität.
"""

import uuid
from datetime import datetime

from sqlalchemy import (
    CheckConstraint,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    Text,
    UniqueConstraint,
    func,
)
from sqlalchemy import text as sql_text
from sqlalchemy.orm import Mapped, mapped_column

from app.kern.db import Basis


class Benutzer(Basis):
    __tablename__ = "benutzer"
    __table_args__ = (
        UniqueConstraint("id", "haushalt_id"),
        CheckConstraint(
            "char_length(anmeldename) BETWEEN 1 AND 100"
            " AND anmeldename = btrim(anmeldename)"
            " AND anmeldename !~ '[[:cntrl:]]'",
            name="anmeldename_format",
        ),
        CheckConstraint("passwort_hash LIKE '$argon2id$%'", name="passwort_argon2id"),
        CheckConstraint("fehlversuche >= 0", name="fehlversuche_nicht_negativ"),
        Index(
            "uq_benutzer_anmeldename",
            "haushalt_id",
            func.lower(sql_text("anmeldename")),
            unique=True,
        ),
    )

    id: Mapped[uuid.UUID] = mapped_column(
        primary_key=True, default=uuid.uuid4, server_default=func.gen_random_uuid()
    )
    haushalt_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("haushalt.id"))
    anmeldename: Mapped[str] = mapped_column(Text)
    passwort_hash: Mapped[str] = mapped_column(Text)
    fehlversuche: Mapped[int] = mapped_column(Integer, server_default=sql_text("0"))
    gesperrt_bis: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    angelegt_am: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )


class Sitzung(Basis):
    """Serverseitige Sitzung; gespeichert ist nur der SHA-256 des Tokens."""

    __tablename__ = "sitzung"
    __table_args__ = (
        CheckConstraint("token_hash ~ '^[0-9a-f]{64}$'", name="token_hash_format"),
        CheckConstraint("csrf_token ~ '^[0-9a-f]{64}$'", name="csrf_token_format"),
        CheckConstraint("zuletzt_aktiv >= angelegt_am", name="aktiv_nach_beginn"),
    )

    token_hash: Mapped[str] = mapped_column(Text, primary_key=True)
    benutzer_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("benutzer.id"), index=True)
    csrf_token: Mapped[str] = mapped_column(Text)
    angelegt_am: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )
    zuletzt_aktiv: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )
