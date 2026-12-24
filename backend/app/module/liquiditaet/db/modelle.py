# SPDX-License-Identifier: AGPL-3.0-or-later
"""Tabellen des Moduls Liquidität (Fachkonzept Kap. 4.5, E-61, E-62, E-69)."""

import uuid
from datetime import date, datetime
from decimal import Decimal
from enum import StrEnum
from typing import Final

from sqlalchemy import (
    ARRAY,
    CheckConstraint,
    Date,
    DateTime,
    ForeignKey,
    ForeignKeyConstraint,
    Integer,
    LargeBinary,
    Text,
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

BEZEICHNUNG_LAENGE: Final = 200


class Postenrichtung(StrEnum):
    EINNAHME = "einnahme"
    AUSGABE = "ausgabe"


class Rhythmus(StrEnum):
    MONATLICH = "monatlich"
    VIERTELJAEHRLICH = "vierteljaehrlich"
    HALBJAEHRLICH = "halbjaehrlich"
    JAEHRLICH = "jaehrlich"
    EINMALIG = "einmalig"


def _werte(aufzaehlung: type[StrEnum]) -> str:
    return ", ".join(f"'{wert.value}'" for wert in aufzaehlung)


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


class Liquiditaetsposten(Basis):
    """Regelmäßige oder einmalige Einnahme oder Ausgabe (Kap. 4.5, E-69).

    Er gehört dem, der ihn anlegt, und nur der sieht ihn, in jeder Betriebsart. ``beginn`` ist
    zugleich die erste Fälligkeit; nach ``ende`` gibt es keine mehr (Kap. 5.6).
    """

    __tablename__ = "liquiditaet_posten"
    __table_args__ = (
        ForeignKeyConstraint(
            ["eigentuemer_id", "haushalt_id"], ["benutzer.id", "benutzer.haushalt_id"]
        ),
        CheckConstraint(f"richtung IN ({_werte(Postenrichtung)})", name="richtung"),
        CheckConstraint(f"rhythmus IN ({_werte(Rhythmus)})", name="rhythmus"),
        CheckConstraint("betrag > 0", name="betrag"),
        CheckConstraint("ende >= beginn", name="ende"),
        CheckConstraint("rhythmus <> 'einmalig' OR ende IS NULL", name="einmalig_ohne_ende"),
        CheckConstraint("schluesselversion >= 1", name="schluesselversion"),
    )

    id: Mapped[uuid.UUID] = mapped_column(
        primary_key=True, default=uuid.uuid4, server_default=func.gen_random_uuid()
    )
    haushalt_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("haushalt.id"), index=True)
    eigentuemer_id: Mapped[uuid.UUID] = mapped_column(index=True)
    bezeichnung: Mapped[bytes] = mapped_column(LargeBinary)
    schluesselversion: Mapped[int] = mapped_column(Integer)
    richtung: Mapped[str] = mapped_column(Text)
    betrag: Mapped[Decimal] = mapped_column(BetragTyp)
    rhythmus: Mapped[str] = mapped_column(Text)
    beginn: Mapped[date] = mapped_column(Date)
    ende: Mapped[date | None] = mapped_column(Date)
    angelegt_am: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )


class Liquiditaetseinstellung(Basis):
    """Womit die Vorschau einer Person rechnet; höchstens eine je Person (Kap. 4.5, E-69).

    Der Startbestand steht von Hand mit seinem Tag in ``startbestand`` oder kommt aus den
    ``geldbestaende``, nie beides; ohne beides rechnet die Vorschau ab null. Die Listen enthalten
    nur Kennungen aus den Registern des Kerns (E-72), keine Namen. ``quellen_ein`` und
    ``quellen_aus`` halten fest, was die Person entschieden hat; für jede andere Quelle gilt die
    Vorgabe nach ihrer Richtung.
    """

    __tablename__ = "liquiditaet_einstellung"
    __table_args__ = (
        ForeignKeyConstraint(
            ["eigentuemer_id", "haushalt_id"], ["benutzer.id", "benutzer.haushalt_id"]
        ),
        CheckConstraint("puffer >= 0", name="puffer"),
        CheckConstraint(
            "(startbestand IS NULL) = (startbestand_am IS NULL)", name="startbestand_mit_tag"
        ),
        CheckConstraint(
            "startbestand IS NULL OR cardinality(geldbestaende) = 0", name="ein_startbestand"
        ),
        CheckConstraint("NOT quellen_ein && quellen_aus", name="quellen_eindeutig"),
    )

    eigentuemer_id: Mapped[uuid.UUID] = mapped_column(primary_key=True)
    haushalt_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("haushalt.id"), index=True)
    puffer: Mapped[Decimal] = mapped_column(BetragTyp)
    startbestand: Mapped[Decimal | None] = mapped_column(BetragTyp)
    startbestand_am: Mapped[date | None] = mapped_column(Date)
    geldbestaende: Mapped[list[str]] = mapped_column(ARRAY(Text))
    quellen_ein: Mapped[list[str]] = mapped_column(ARRAY(Text))
    quellen_aus: Mapped[list[str]] = mapped_column(ARRAY(Text))
