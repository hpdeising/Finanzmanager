# SPDX-License-Identifier: AGPL-3.0-or-later
"""Tabellen der Wechselkurse (Fachkonzept Kap. 4.5, 5.9; E-75, E-77)."""

import uuid
from datetime import date, datetime
from decimal import Decimal
from typing import Final

from sqlalchemy import CheckConstraint, Date, DateTime, ForeignKey, Integer, Text, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from app.kern.audit import REGISTER, Protokolliert
from app.kern.db import Basis, StueckTyp

_FREMD: Final = "waehrung ~ '^[A-Z]{3}$' AND waehrung <> 'EUR'"


class WechselkursZeile(Basis):
    """Euro-Referenzkurs der EZB: Einheiten der Währung je Euro (Kap. 5.7, 5.9; E-75).

    Öffentlich und gemeinsam für die Installation. Gespeichert werden immer alle Währungen eines
    Tages, damit die Tabelle nicht verrät, welche gebraucht werden.
    """

    __tablename__ = "wechselkurs"
    __table_args__ = (
        CheckConstraint("kurs > 0", name="kurs"),
        CheckConstraint(_FREMD, name="waehrung"),
    )

    tag: Mapped[date] = mapped_column(Date, primary_key=True)
    waehrung: Mapped[str] = mapped_column(Text, primary_key=True)
    kurs: Mapped[Decimal] = mapped_column(StueckTyp)


class WechselkursStandZeile(Basis):
    """Höchstens eine Zeile: Von ``von`` bis ``bis`` liegen die Referenzkurse lückenlos vor.

    ``versuch_tag`` ist der Tag des letzten Versuchs von selbst, ``geladen_tag`` der des letzten
    erfolgreichen Ladens.
    """

    __tablename__ = "wechselkurs_stand"
    __table_args__ = (
        CheckConstraint("id = 1", name="id"),
        CheckConstraint(
            "num_nulls(von, bis, geladen_tag) IN (0, 3) AND (von IS NULL OR von <= bis)",
            name="zeitraum",
        ),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=False)
    von: Mapped[date | None] = mapped_column(Date)
    bis: Mapped[date | None] = mapped_column(Date)
    versuch_tag: Mapped[date | None] = mapped_column(Date)
    geladen_tag: Mapped[date | None] = mapped_column(Date)


class WechselkursZustimmung(Basis):
    """Zustimmung einer Person, Wechselkurse bei der EZB zu laden; sie gilt für alle Module
    (Kap. 11.1; E-75, E-77)."""

    __tablename__ = "wechselkurs_zustimmung"

    benutzer_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("benutzer.id"), primary_key=True)
    seit: Mapped[datetime] = mapped_column(DateTime(timezone=True))


class EigenerWechselkurs(Basis):
    """Kurs, den eine Person selbst einträgt, in Einheiten je Euro; er gilt nur für sie
    (Kap. 5.9; E-77)."""

    __tablename__ = "wechselkurs_eigen"
    __table_args__ = (
        UniqueConstraint("benutzer_id", "waehrung", "tag"),
        CheckConstraint("kurs > 0", name="kurs"),
        CheckConstraint(_FREMD, name="waehrung"),
    )

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    benutzer_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("benutzer.id"))
    waehrung: Mapped[str] = mapped_column(Text)
    tag: Mapped[date] = mapped_column(Date)
    kurs: Mapped[Decimal] = mapped_column(StueckTyp)


# Das Audit-Log nennt nur Felder, nie Werte (Kap. 11.1; E-55). Die öffentlichen Kurse der EZB
# stehen nicht darin.
for _eintrag in (
    Protokolliert("wechselkurs_zustimmung", entitaet="benutzer_id"),
    Protokolliert("wechselkurs_eigen", entitaet="benutzer_id"),
):
    REGISTER.melde_an(_eintrag)
