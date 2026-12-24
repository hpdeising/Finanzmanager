# SPDX-License-Identifier: AGPL-3.0-or-later
"""Tabellen des Moduls Depot (Fachkonzept Kap. 4.2, 4.5; E-71, E-62).

Depots und Wertpapiere gehören dem, der sie anlegt, und nur er sieht sie, in jeder Betriebsart.
Namen und Notizen sind mit dem DEK verschlüsselt (angemeldet in ``db.texte``).
"""

import uuid
from datetime import date, datetime
from decimal import Decimal
from enum import StrEnum
from typing import Final

from sqlalchemy import (
    CheckConstraint,
    Date,
    DateTime,
    ForeignKey,
    ForeignKeyConstraint,
    Index,
    Integer,
    LargeBinary,
    Text,
    UniqueConstraint,
    func,
)
from sqlalchemy import text as sql_text
from sqlalchemy.orm import Mapped, mapped_column

from app.kern.db import Basis, BetragTyp, StueckTyp
from app.kern.rhythmus import Rhythmus
from app.module.depot.bestand import Vorgangsart, Wertpapierart

NAME_LAENGE: Final = 300
NOTIZ_LAENGE: Final = 20_000


def _werte(aufzaehlung: type[StrEnum]) -> str:
    return ", ".join(f"'{wert.value}'" for wert in aufzaehlung)


def _uuid_pk() -> Mapped[uuid.UUID]:
    return mapped_column(
        primary_key=True, default=uuid.uuid4, server_default=func.gen_random_uuid()
    )


def _angelegt_am() -> Mapped[datetime]:
    return mapped_column(DateTime(timezone=True), server_default=func.now())


class DepotZeile(Basis):
    """Ein Depot bei einer Bank mit seinem Konto im Buchungskern."""

    __tablename__ = "depot"
    __table_args__ = (
        ForeignKeyConstraint(
            ["eigentuemer_id", "haushalt_id"], ["benutzer.id", "benutzer.haushalt_id"]
        ),
        UniqueConstraint("id", "eigentuemer_id"),
        CheckConstraint("schluesselversion >= 1", name="schluesselversion"),
    )

    id: Mapped[uuid.UUID] = _uuid_pk()
    haushalt_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("haushalt.id"), index=True)
    eigentuemer_id: Mapped[uuid.UUID] = mapped_column(index=True)
    konto_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("konto.id"), unique=True)
    name: Mapped[bytes] = mapped_column(LargeBinary)
    bank: Mapped[bytes | None] = mapped_column(LargeBinary)
    schluesselversion: Mapped[int] = mapped_column(Integer)
    geschlossen_am: Mapped[date | None] = mapped_column(Date)
    angelegt_am: Mapped[datetime] = _angelegt_am()


class WertpapierZeile(Basis):
    """Ein Wertpapier, wie es der Eigentümer für alle seine Depots führt."""

    __tablename__ = "wertpapier"
    __table_args__ = (
        ForeignKeyConstraint(
            ["eigentuemer_id", "haushalt_id"], ["benutzer.id", "benutzer.haushalt_id"]
        ),
        UniqueConstraint("eigentuemer_id", "isin"),
        UniqueConstraint("id", "eigentuemer_id"),
        CheckConstraint("isin ~ '^[A-Z]{2}[A-Z0-9]{9}[0-9]$'", name="isin"),
        CheckConstraint(f"art IN ({_werte(Wertpapierart)})", name="art"),
        CheckConstraint("schluesselversion >= 1", name="schluesselversion"),
    )

    id: Mapped[uuid.UUID] = _uuid_pk()
    haushalt_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("haushalt.id"), index=True)
    eigentuemer_id: Mapped[uuid.UUID]
    isin: Mapped[str] = mapped_column(Text)
    name: Mapped[bytes] = mapped_column(LargeBinary)
    schluesselversion: Mapped[int] = mapped_column(Integer)
    art: Mapped[str] = mapped_column(Text)
    angelegt_am: Mapped[datetime] = _angelegt_am()


class DepotVorgang(Basis):
    """Ein Vorgang im Depot (Kap. 5.7). Er wird nie geändert oder gelöscht, nur storniert; eine
    Korrektur ist Storno und neue Zeile mit derselben Laufnummer, wenn der Tag bleibt."""

    __tablename__ = "depot_vorgang"
    __table_args__ = (
        Index(
            "uq_depot_vorgang_laufnummer",
            "depot_id",
            "laufnummer",
            unique=True,
            postgresql_where=sql_text("storniert_am IS NULL"),
        ),
        CheckConstraint(f"art IN ({_werte(Vorgangsart)})", name="art"),
        CheckConstraint(
            "wertpapier_id IS NOT NULL OR art IN ('gebuehr', 'steuer')", name="wertpapier"
        ),
        CheckConstraint(
            "(art IN ('kauf', 'verkauf', 'einbuchung', 'ausbuchung')) = (stueck IS NOT NULL)"
            " AND (stueck IS NULL OR stueck > 0)",
            name="stueck",
        ),
        CheckConstraint(
            "(art IN ('kauf', 'verkauf', 'ausschuettung')) = (betrag IS NOT NULL)"
            " AND (betrag IS NULL OR betrag > 0)",
            name="betrag",
        ),
        CheckConstraint(
            "gebuehr >= 0 AND (gebuehr = 0"
            " OR art IN ('kauf', 'verkauf', 'ausschuettung', 'gebuehr'))"
            " AND (art <> 'gebuehr' OR gebuehr > 0)",
            name="gebuehr",
        ),
        CheckConstraint(
            "(steuer = 0 OR art IN ('kauf', 'verkauf', 'ausschuettung', 'steuer'))"
            " AND (art <> 'steuer' OR steuer <> 0)",
            name="steuer",
        ),
        CheckConstraint(
            "(art = 'teilung') = (verhaeltnis_neu IS NOT NULL)"
            " AND (verhaeltnis_neu IS NULL) = (verhaeltnis_alt IS NULL)"
            " AND (verhaeltnis_neu IS NULL OR (verhaeltnis_neu > 0 AND verhaeltnis_alt > 0))",
            name="verhaeltnis",
        ),
        CheckConstraint(
            "art = 'einbuchung' OR (einstand IS NULL AND angeschafft_am IS NULL)",
            name="nur_einbuchung",
        ),
        CheckConstraint("einstand IS NULL OR einstand >= 0", name="einstand"),
        CheckConstraint("angeschafft_am IS NULL OR angeschafft_am <= tag", name="angeschafft_am"),
        CheckConstraint(
            "(fremdwaehrung IS NULL OR fremdwaehrung ~ '^[A-Z]{3}$')"
            " AND (umrechnungskurs IS NULL"
            " OR (umrechnungskurs > 0 AND fremdwaehrung IS NOT NULL))",
            name="fremdwaehrung",
        ),
        CheckConstraint("schluesselversion >= 1", name="schluesselversion"),
        CheckConstraint("(schluesselversion IS NULL) = (notiz IS NULL)", name="texte_version"),
        CheckConstraint("storniert_am IS NULL OR buchung_id IS NULL", name="geltende_buchung"),
    )

    id: Mapped[uuid.UUID] = _uuid_pk()
    depot_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("depot.id"), index=True)
    wertpapier_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("wertpapier.id"), index=True)
    art: Mapped[str] = mapped_column(Text)
    tag: Mapped[date] = mapped_column(Date)
    laufnummer: Mapped[int] = mapped_column(Integer)
    stueck: Mapped[Decimal | None] = mapped_column(StueckTyp)
    betrag: Mapped[Decimal | None] = mapped_column(BetragTyp)
    gebuehr: Mapped[Decimal] = mapped_column(BetragTyp)
    steuer: Mapped[Decimal] = mapped_column(BetragTyp)
    verhaeltnis_neu: Mapped[Decimal | None] = mapped_column(StueckTyp)
    verhaeltnis_alt: Mapped[Decimal | None] = mapped_column(StueckTyp)
    einstand: Mapped[Decimal | None] = mapped_column(BetragTyp)
    angeschafft_am: Mapped[date | None] = mapped_column(Date)
    fremdwaehrung: Mapped[str | None] = mapped_column(Text)
    umrechnungskurs: Mapped[Decimal | None] = mapped_column(StueckTyp)
    notiz: Mapped[bytes | None] = mapped_column(LargeBinary)
    schluesselversion: Mapped[int | None] = mapped_column(Integer)
    buchung_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("buchung.id"), unique=True)
    storniert_am: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    angelegt_am: Mapped[datetime] = _angelegt_am()


class KursZeile(Basis):
    """Kurs in Euro je Stück, bei einer Anleihe in Prozent des Nennwerts; je Tag einer."""

    __tablename__ = "kurs"
    __table_args__ = (
        UniqueConstraint("wertpapier_id", "tag"),
        CheckConstraint("kurs >= 0", name="kurs"),
    )

    id: Mapped[uuid.UUID] = _uuid_pk()
    wertpapier_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("wertpapier.id", ondelete="CASCADE")
    )
    tag: Mapped[date] = mapped_column(Date)
    kurs: Mapped[Decimal] = mapped_column(StueckTyp)


class SparplanZeile(Basis):
    """Regelmäßiger Kauf; er meldet seine Raten an den Zahlungsplan und bucht nichts (E-71)."""

    __tablename__ = "sparplan"
    __table_args__ = (
        CheckConstraint("betrag > 0", name="betrag"),
        CheckConstraint(f"rhythmus IN ({_werte(Rhythmus)})", name="rhythmus"),
        CheckConstraint("ende IS NULL OR ende >= beginn", name="zeitraum"),
    )

    id: Mapped[uuid.UUID] = _uuid_pk()
    depot_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("depot.id"), index=True)
    wertpapier_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("wertpapier.id"), index=True)
    betrag: Mapped[Decimal] = mapped_column(BetragTyp)
    rhythmus: Mapped[str] = mapped_column(Text)
    beginn: Mapped[date] = mapped_column(Date)
    ende: Mapped[date | None] = mapped_column(Date)
    angelegt_am: Mapped[datetime] = _angelegt_am()
