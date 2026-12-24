# SPDX-License-Identifier: AGPL-3.0-or-later
"""Schemas der Schnittstelle des Moduls Konten (Fachkonzept Kap. 4.5, 8; E-68).

Beträge stehen als Text, nie als JSON-Zahl (CLAUDE.md, Geld); Daten als ``YYYY-MM-DD``.
"""

import uuid
from datetime import date, datetime

from pydantic import BaseModel, ConfigDict, Field

from app.kern.import_ import Format
from app.kern.web import Betragstext
from app.module.konten.db import (
    GEGENUEBER_LAENGE,
    NAME_LAENGE,
    NOTIZ_LAENGE,
    ZWECK_LAENGE,
    Herkunft,
    Kontotyp,
    Umsatzstand,
)
from app.module.konten.umsaetze import ZAEHLT

_NICHT_LESBAR = "Ein Text lässt sich nicht öffnen; er ist dann null."
_BETRAG = "Eingang positiv, Ausgang negativ."


class BankkontoEingabe(BaseModel):
    """Alle Angaben eines Kontos. Name, Bank und IBAN werden mit dem DEK verschlüsselt."""

    model_config = ConfigDict(extra="forbid")

    art: Kontotyp
    name: str = Field(min_length=1, max_length=NAME_LAENGE)
    bank: str | None = Field(default=None, max_length=NAME_LAENGE)
    iban: str | None = Field(default=None, max_length=50)
    anfangsbestand: Betragstext = Field(
        description="Stand am Anfang des Tages ``anfang_am``; ein offener Betrag ist negativ."
    )
    anfang_am: date
    sichtbar: bool = Field(
        default=False, description="Für alle im Haushalt sichtbar; ändern darf nur der Eigentümer."
    )
    geschlossen_am: date | None = None


class BankkontoAusgabe(BaseModel):
    id: uuid.UUID
    art: Kontotyp
    name: str | None
    bank: str | None
    iban: str | None
    nicht_lesbar: bool = Field(description=_NICHT_LESBAR)
    anfangsbestand: Betragstext
    anfang_am: date
    sichtbar: bool
    geschlossen_am: date | None
    eigen: bool = Field(description="Das Konto gehört der Person; nur dann darf sie es ändern.")
    stand: Betragstext = Field(description="Stand heute; ein offener Betrag ist negativ.")
    moegliche_dubletten: int = Field(description="Umsätze, die noch nicht mitzählen.")
    letzter_umsatz_am: date | None


class KontoAngelegt(BaseModel):
    id: uuid.UUID


class UmsatzEingabe(BaseModel):
    """Ein Umsatz von Hand. Alle Texte werden mit dem DEK verschlüsselt."""

    model_config = ConfigDict(extra="forbid")

    buchungstag: date
    betrag: Betragstext = Field(description=_BETRAG)
    gegenueber: str | None = Field(default=None, max_length=GEGENUEBER_LAENGE)
    gegen_iban: str | None = Field(default=None, max_length=50)
    verwendungszweck: str | None = Field(default=None, max_length=ZWECK_LAENGE)
    notiz: str | None = Field(default=None, max_length=NOTIZ_LAENGE)


class UmsatzNotiz(BaseModel):
    model_config = ConfigDict(extra="forbid")

    notiz: str | None = Field(max_length=NOTIZ_LAENGE)


class Dublettenentscheidung(BaseModel):
    model_config = ConfigDict(extra="forbid")

    ist_dublette: bool


class Umsatzsuche(BaseModel):
    """Filter der Umsatzliste; im Körper, weil Suchtexte nicht in Protokolle gehören."""

    model_config = ConfigDict(extra="forbid")

    konto_id: uuid.UUID | None = None
    import_id: uuid.UUID | None = None
    von: date | None = None
    bis: date | None = None
    suche: str | None = Field(default=None, max_length=200)
    staende: list[Umsatzstand] = Field(default=list(ZAEHLT), description="Vorgabe: was zählt.")
    seite: int = Field(default=1, ge=1)


class UmsatzAusgabe(BaseModel):
    id: uuid.UUID
    bankkonto_id: uuid.UUID
    buchungstag: date
    valuta: date | None
    betrag: Betragstext = Field(description=_BETRAG)
    gegenueber: str | None
    gegen_iban: str | None
    verwendungszweck: str | None
    notiz: str | None
    nicht_lesbar: bool = Field(description=_NICHT_LESBAR)
    herkunft: Herkunft
    stand: Umsatzstand
    eigen: bool


class UmsatzlisteAusgabe(BaseModel):
    """Eine Seite der Umsätze. Die Summen gelten für alle gebuchten Umsätze der Auswahl."""

    umsaetze: list[UmsatzAusgabe]
    anzahl: int
    je_seite: int
    eingaenge: Betragstext
    ausgaenge: Betragstext = Field(description="Negativ.")


class KontoimportAusgabe(BaseModel):
    """Ein Import in ein eigenes Konto mit dem Vergleich des Schlusssaldos (Kap. 8)."""

    id: uuid.UUID
    angelegt_am: datetime
    format: Format
    zeilen: int
    von: date
    bis: date
    gebucht: int
    moegliche_dubletten: int
    storniert: int
    schlusssaldo: Betragstext | None = Field(description="Laut Datei; ein Soll ist negativ.")
    schlusssaldo_am: date | None
    berechnet: Betragstext | None = Field(
        description="Berechneter Stand am Tag des Schlusssaldos; null, wenn es keinen gibt."
    )
