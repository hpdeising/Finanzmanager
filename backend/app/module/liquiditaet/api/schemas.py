# SPDX-License-Identifier: AGPL-3.0-or-later
"""Schemas der Schnittstelle des Moduls Liquidität (Fachkonzept Kap. 4.5, 10; E-61).

Beträge und Quote stehen als Text, nie als JSON-Zahl (CLAUDE.md, Geld); Daten als
``YYYY-MM-DD``. Aus diesen Schemas entsteht die OpenAPI-Beschreibung, aus der die Oberfläche
ihre Typen erzeugt.
"""

import uuid
from datetime import date, datetime

from pydantic import BaseModel, ConfigDict, Field

from app.kern.web import Betragstext, Dezimaltext
from app.module.liquiditaet.db import NOTIZ_LAENGE


class StandEingabe(BaseModel):
    """Ein Liquiditätsstand: Werte des Nutzers, ohne Rechnung (E-61).

    Alle Werte und die Notiz sind optional, mindestens eines davon ist anzugeben. Die Notiz
    wird mit dem DEK verschlüsselt (E-62).
    """

    model_config = ConfigDict(extra="forbid")

    stichtag: date
    pfaendbares_einkommen: Betragstext | None = Field(
        default=None, description="Pfändbares Einkommen je Monat in Euro, nicht negativ."
    )
    einmalsumme: Betragstext | None = Field(
        default=None, description="Verfügbare Einmalsumme in Euro, nicht negativ."
    )
    quote_insolvenzplan: Dezimaltext | None = Field(
        default=None, description="Quote eines Insolvenzplans in Prozent, 0 bis 100."
    )
    notiz: str | None = Field(default=None, max_length=NOTIZ_LAENGE)


class Angelegt(BaseModel):
    id: uuid.UUID


class Standwerte(BaseModel):
    """Die Werte eines Stands ohne Notiz."""

    stichtag: date
    pfaendbares_einkommen: Betragstext | None
    einmalsumme: Betragstext | None
    quote_insolvenzplan: Dezimaltext | None


class StandAusgabe(Standwerte):
    """Ein Stand mit entschlüsselter Notiz (E-62)."""

    id: uuid.UUID
    notiz: str | None
    notiz_nicht_lesbar: bool = Field(
        description="Die Notiz lässt sich nicht öffnen; ``notiz`` ist dann null (E-62)."
    )
    eigen: bool = Field(description="Der Stand gehört dem angemeldeten Benutzer.")
    angelegt_am: datetime


class StandWidget(BaseModel):
    """Widget „Liquidität“: der jüngste eigene Stand, ohne Notiz und ohne Auswertung
    (Kap. 10); ``null``, solange es keinen gibt."""

    stand: Standwerte | None
