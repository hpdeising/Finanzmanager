# SPDX-License-Identifier: AGPL-3.0-or-later
"""Tabelle des Moduls Liquidität (Fachkonzept Kap. 4.5, E-61, E-62)."""

import uuid
from datetime import date, datetime
from decimal import Decimal
from typing import Final

from sqlalchemy import (
    CheckConstraint,
    Date,
    DateTime,
    ForeignKey,
    ForeignKeyConstraint,
    Integer,
    LargeBinary,
    UniqueConstraint,
    func,
)
from sqlalchemy.orm import Mapped, mapped_column

from app.kern.db import Basis, BetragTyp

NOTIZ_LAENGE: Final = 20_000
"""Höchstzahl der Zeichen einer Notiz, wie an Gläubiger und Wiedervorlage (Annahme)."""
QUOTE_HOECHSTENS: Final = 100
TEXTE: Final = ("notiz",)
_UEBERHANG: Final = 28  # Nonce (12 Byte) und Tag (16 Byte) von AES-256-GCM


class Liquiditaetsstand(Basis):
    """Datierter Stand mit Werten des Nutzers, ohne Rechnung (Kap. 1.2, 4.5; E-61).

    Er gehört dem, der ihn anlegt (``eigentuemer_id``); Eigentümer und Haushalt ändern sich nie
    (Rechte der Laufzeitrolle, Migration 0034). Je Eigentümer und Stichtag gibt es höchstens
    einen Stand. Pfändbares Einkommen je Monat und verfügbare Einmalsumme sind Beträge in
    ``NUMERIC(19,4)``, die Quote eines Insolvenzplans ein Wert des Nutzers in Prozent von 0 bis
    100; alle drei sind optional, wie die Notiz, aber mindestens eines davon ist angegeben. Die
    Notiz ist mit dem DEK verschlüsselt (E-62; angemeldet in ``db.texte``),
    ``schluesselversion`` ist ``NULL`` genau dann, wenn es keine Notiz gibt.
    """

    __tablename__ = "liquiditaetsstand"
    __table_args__ = (
        ForeignKeyConstraint(
            ["eigentuemer_id", "haushalt_id"], ["benutzer.id", "benutzer.haushalt_id"]
        ),
        UniqueConstraint("eigentuemer_id", "stichtag"),
        CheckConstraint("pfaendbares_einkommen >= 0", name="pfaendbares_einkommen"),
        CheckConstraint("einmalsumme >= 0", name="einmalsumme"),
        CheckConstraint(
            f"quote_insolvenzplan BETWEEN 0 AND {QUOTE_HOECHSTENS}", name="quote_insolvenzplan"
        ),
        CheckConstraint(
            "pfaendbares_einkommen IS NOT NULL OR einmalsumme IS NOT NULL"
            " OR quote_insolvenzplan IS NOT NULL OR notiz IS NOT NULL",
            name="angabe",
        ),
        CheckConstraint(
            f"octet_length(notiz) BETWEEN {_UEBERHANG + 1} AND {_UEBERHANG + 4 * NOTIZ_LAENGE}",
            name="notiz_laenge",
        ),
        CheckConstraint("schluesselversion >= 1", name="schluesselversion"),
        CheckConstraint("(schluesselversion IS NULL) = (notiz IS NULL)", name="texte_version"),
    )

    id: Mapped[uuid.UUID] = mapped_column(
        primary_key=True, default=uuid.uuid4, server_default=func.gen_random_uuid()
    )
    haushalt_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("haushalt.id"), index=True)
    eigentuemer_id: Mapped[uuid.UUID] = mapped_column(index=True)
    stichtag: Mapped[date] = mapped_column(Date)
    pfaendbares_einkommen: Mapped[Decimal | None] = mapped_column(BetragTyp)
    einmalsumme: Mapped[Decimal | None] = mapped_column(BetragTyp)
    quote_insolvenzplan: Mapped[Decimal | None] = mapped_column(BetragTyp)
    notiz: Mapped[bytes | None] = mapped_column(LargeBinary)
    schluesselversion: Mapped[int | None] = mapped_column(Integer)
    angelegt_am: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )
