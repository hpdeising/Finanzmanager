# SPDX-License-Identifier: AGPL-3.0-or-later
"""Schemas der Schnittstelle des Moduls Liquidität (Fachkonzept Kap. 4.5, 5.6, 10; E-61,
E-69).

Beträge und Quote stehen als Text, nie als JSON-Zahl (CLAUDE.md, Geld); Daten als
``YYYY-MM-DD``. Aus diesen Schemas entsteht die OpenAPI-Beschreibung, aus der die Oberfläche
ihre Typen erzeugt.
"""

import uuid
from datetime import date, datetime

from pydantic import BaseModel, ConfigDict, Field

from app.kern.rhythmus import Rhythmus
from app.kern.web import Betragstext, Dezimaltext
from app.module.liquiditaet.db import (
    BEZEICHNUNG_LAENGE,
    NOTIZ_LAENGE,
    Postenrichtung,
)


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


class Tiefpunkt(BaseModel):
    """Der niedrigste Stand der Vorschau und sein erster Tag."""

    betrag: Betragstext
    tag: date


class StandWidget(BaseModel):
    """Widget „Liquidität“: der jüngste eigene Stand, ohne Notiz und ohne Auswertung, und der
    niedrigste Stand der eigenen Vorschau (Kap. 10); beides ``null``, solange es fehlt."""

    stand: Standwerte | None
    niedrigster: Tiefpunkt | None
    startbestand_unklar: bool = Field(
        description="Die Vorschau rechnet mit einem Bestand, dessen Stand unklar ist (E-78)."
    )


class ZusatzEingabe(BaseModel):
    """Eine zusätzliche Zahlung für „Was wäre, wenn“; sie wird nicht gespeichert (Kap. 5.6)."""

    model_config = ConfigDict(extra="forbid")

    richtung: Postenrichtung
    betrag: Betragstext = Field(description="In Euro, größer als null.")
    rhythmus: Rhythmus
    beginn: date = Field(description="Erste Fälligkeit; der Kalendertag gilt für alle weiteren.")
    ende: date | None = Field(
        default=None, description="Letzter Tag, an dem noch etwas fällig ist."
    )


class PostenEingabe(ZusatzEingabe):
    """Eine regelmäßige oder einmalige Einnahme oder Ausgabe."""

    bezeichnung: str = Field(min_length=1, max_length=BEZEICHNUNG_LAENGE)


class PostenAusgabe(BaseModel):
    id: uuid.UUID
    bezeichnung: str | None
    nicht_lesbar: bool = Field(
        description="Die Bezeichnung lässt sich nicht öffnen; sie ist dann null."
    )
    richtung: Postenrichtung
    betrag: Betragstext
    rhythmus: Rhythmus
    beginn: date
    ende: date | None


class PostenvorschlagAusgabe(BaseModel):
    """Was sich in den Daten eines Moduls wiederholt und noch kein Posten ist."""

    bezeichnung: str
    richtung: Postenrichtung
    betrag: Betragstext = Field(description="Der letzte Betrag.")
    schwankt: bool = Field(description="Die Beträge davor waren andere.")
    rhythmus: Rhythmus
    beginn: date = Field(description="Tag der letzten Zahlung; ab ihm zählt der Rhythmus.")
    quelle: str


class EinstellungEingabe(BaseModel):
    """Womit die Vorschau rechnet. Der Startbestand kommt von Hand oder aus Konten, nie aus
    beidem."""

    model_config = ConfigDict(extra="forbid")

    puffer: Betragstext = Field(description="Wird nicht verplant; nicht negativ.")
    startbestand: Betragstext | None = None
    startbestand_am: date | None = Field(
        default=None, description="Tag, zu dem der Betrag von Hand stimmt."
    )
    geldbestaende: list[str] = Field(
        default_factory=list, max_length=200, description="Kennungen der gewählten Konten."
    )
    quellen_ein: list[str] = Field(default_factory=list, max_length=50)
    quellen_aus: list[str] = Field(default_factory=list, max_length=50)


class GeldbestandAusgabe(BaseModel):
    kennung: str
    quelle_name: str
    bezeichnung: str
    betrag: Betragstext | None = Field(
        description="In Euro. Ohne Wechselkurs null; der Bestand ist dann nicht wählbar."
    )
    unklar: bool = Field(description="``betrag`` ist kein verlässlicher Stand.")
    teil_von: str | None = Field(
        description="Kennung des Bestands, in dem dieser enthalten ist; mit ihm zählt er mit."
    )
    gewaehlt: bool


class QuelleAusgabe(BaseModel):
    """Eine Quelle erwarteter Zahlungen."""

    kennung: str
    name: str
    richtung: Postenrichtung
    eingeschaltet: bool


class EinstellungAusgabe(BaseModel):
    puffer: Betragstext
    startbestand: Betragstext | None
    startbestand_am: date | None
    geldbestaende: list[GeldbestandAusgabe]
    quellen: list[QuelleAusgabe]


class MonatAusgabe(BaseModel):
    von: date
    bis: date
    voll: bool = Field(
        description="Voller Kalendermonat; der Rest des laufenden zählt nicht zum Durchschnitt."
    )
    einnahmen: Betragstext
    ausgaben: Betragstext
    ueberschuss: Betragstext
    stand: Betragstext = Field(description="Stand am Ende des Monats.")


class SchrittAusgabe(BaseModel):
    """Eine Zahlung und der Stand danach.

    Kommt sie in einem Monat mehrmals vor, steht sie in einer Zeile mit Anzahl und Summe.
    """

    von: date = Field(description="Tag der ersten Zahlung im Monat.")
    bis: date = Field(description="Tag der letzten Zahlung im Monat; oft derselbe wie ``von``.")
    anzahl: int
    richtung: Postenrichtung
    betrag: Betragstext = Field(description="Summe aller Zahlungen der Zeile.")
    herkunft: str
    quelle: str | None = Field(description="Name der Quelle; null bei einem eigenen Posten.")
    stand: Betragstext = Field(description="Stand nach der letzten Zahlung der Zeile.")


class DoppelungAusgabe(BaseModel):
    """Ein Posten mit demselben Betrag wie eine Zahlung aus einer Quelle."""

    posten: str
    quelle: str
    herkunft: str


class UnklarerStartbestand(BaseModel):
    """Gewählte Bestände, deren Betrag kein verlässlicher Stand ist (E-78). Gerechnet wird
    trotzdem mit ihm."""

    namen: list[str]
    betrag: Betragstext = Field(description="Summe dieser Bestände.")


class VorschauAusgabe(BaseModel):
    """Die Vorschau über den Rest des Monats und zwölf volle Monate mit ihrem Rechenweg."""

    leer: bool = Field(description="Es gibt weder Zahlungen noch einen Startbestand.")
    stichtag: date
    startbestand: Betragstext
    ohne_startbestand: bool = Field(description="Kein Startbestand gewählt; gerechnet ab null.")
    fehlende_bestaende: int = Field(description="Gewählte Konten, die es nicht mehr gibt.")
    bestaende_ohne_kurs: int = Field(
        description="Gewählte Konten, die ohne Wechselkurs nicht mitzählen."
    )
    startbestand_unklar: UnklarerStartbestand | None
    puffer: Betragstext
    frei_je_monat: Betragstext = Field(
        description="Einnahmen minus Ausgaben der zwölf vollen Monate, geteilt durch zwölf."
    )
    niedrigster: Tiefpunkt
    niedrigster_ohne_puffer: Betragstext = Field(
        description="Niedrigster Stand abzüglich des Puffers."
    )
    monate: list[MonatAusgabe]
    schritte: list[SchrittAusgabe]
    hinweis: str | None = Field(
        description="Zu „Was wäre, wenn“, wenn die zusätzliche Zahlung schon begonnen hat."
    )
    doppelungen: list[DoppelungAusgabe]
