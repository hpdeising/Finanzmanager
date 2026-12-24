# SPDX-License-Identifier: AGPL-3.0-or-later
"""Schemas der Schnittstelle des Moduls Forderungen (Fachkonzept Kap. 4.5, 5, 9; E-70).

Beträge stehen als Text, nie als JSON-Zahl (CLAUDE.md, Geld); Daten als ``YYYY-MM-DD``.
"""

import uuid
from datetime import date, datetime

from pydantic import BaseModel, ConfigDict, Field

from app.kern.dokumente import Dateiart
from app.kern.web import Betragstext, Dezimaltext, PostanschriftDaten
from app.module.forderungen.db import (
    ANSCHRIFT_LAENGE,
    NAME_LAENGE,
    NOTIZ_LAENGE,
    Forderungstitelart,
)
from app.module.forderungen.erledigung import Erledigung
from app.module.forderungen.inhalt import Forderungszustand
from app.rechenwerk import (
    Anrechnungsregel,
    Bestandteilart,
    Ereignistyp,
    Erlassumfang,
    Gruppe,
    Tageszaehlung,
    Teilung,
    Zahltag,
    Zinsbeginn,
    Zinsregeltyp,
)
from app.rechenwerk.verjaehrung import Neubeginnwahl, Ruecklastschriftwahl, Werktagswahl

_NICHT_LESBAR = "Ein Text lässt sich nicht öffnen; er ist dann null."


class _Eingabe(BaseModel):
    model_config = ConfigDict(extra="forbid")


class Angelegt(BaseModel):
    id: uuid.UUID


# --- Schuldner ----------------------------------------------------------------------------------


class SchuldnerEingabe(_Eingabe):
    """Alle Angaben werden mit dem DEK verschlüsselt."""

    name: str = Field(min_length=1, max_length=NAME_LAENGE)
    anschrift: str | None = Field(default=None, max_length=ANSCHRIFT_LAENGE)
    kontakt: str | None = Field(default=None, max_length=ANSCHRIFT_LAENGE)
    notiz: str | None = Field(default=None, max_length=NOTIZ_LAENGE)


class SchuldnerAusgabe(BaseModel):
    id: uuid.UUID
    name: str | None
    anschrift: str | None
    kontakt: str | None
    notiz: str | None
    nicht_lesbar: bool = Field(description=_NICHT_LESBAR)


# --- Forderung ----------------------------------------------------------------------------------


class ZinsregelSchema(_Eingabe):
    typ: Zinsregeltyp
    ab: date | None = None
    bis: date | None = None
    aufschlag: Dezimaltext | None = None
    satz: Dezimaltext | None = None


class ForderungsbestandteilEingabe(_Eingabe):
    art: Bestandteilart
    betrag: Betragstext
    bezeichnung: str | None = Field(default=None, max_length=NAME_LAENGE)
    entstanden_am: date | None = None
    faellig_am: date | None = None
    kenntnis_am: date | None = None
    zinsregeln: list[ZinsregelSchema] = Field(default_factory=list[ZinsregelSchema], max_length=50)


class ForderungsbestandteilAenderung(_Eingabe):
    """Was sich ohne Storno ändern lässt; Art, Betrag und Entstehung sind gebucht."""

    bezeichnung: str | None = Field(default=None, max_length=NAME_LAENGE)
    faellig_am: date | None = None
    kenntnis_am: date | None = None
    zinsregeln: list[ZinsregelSchema] = Field(default_factory=list[ZinsregelSchema], max_length=50)


class Rechenvorgaben(_Eingabe):
    """Wie gerechnet wird, und die Wahl bei offenen Fragen zur Verjährung.

    ``frueheres_ende`` rechnet alle zulässigen Antworten und zeigt das früheste Ende.
    """

    anrechnung: Anrechnungsregel = Anrechnungsregel.BGB_367
    reihenfolge: list[Gruppe] | None = Field(default=None, max_length=3)
    tageszaehlung: Tageszaehlung = Tageszaehlung.ACT_365
    zinsbeginn: Zinsbeginn = Zinsbeginn.GENANNTER_TAG
    zahltag: Zahltag = Zahltag.ALTER_BETRAG
    teilung: Teilung = Teilung.KALENDER
    p01: Werktagswahl = Werktagswahl.FRUEHERES_ENDE
    p02: Neubeginnwahl = Neubeginnwahl.FRUEHERES_ENDE
    p17: Ruecklastschriftwahl = Ruecklastschriftwahl.FRUEHERES_ENDE


class ForderungAenderung(_Eingabe):
    schuldner_id: uuid.UUID
    bezeichnung: str = Field(min_length=1, max_length=NAME_LAENGE)
    rechtsgrund: str | None = Field(default=None, max_length=NAME_LAENGE)
    notiz: str | None = Field(default=None, max_length=NOTIZ_LAENGE)
    vorgaben: Rechenvorgaben = Field(default_factory=Rechenvorgaben)


class ForderungEingabe(_Eingabe):
    """Eine neue Forderung, gegen einen vorhandenen oder einen neuen Schuldner."""

    schuldner_id: uuid.UUID | None = None
    schuldner: SchuldnerEingabe | None = None
    bezeichnung: str = Field(min_length=1, max_length=NAME_LAENGE)
    rechtsgrund: str | None = Field(default=None, max_length=NAME_LAENGE)
    notiz: str | None = Field(default=None, max_length=NOTIZ_LAENGE)
    vorgaben: Rechenvorgaben = Field(default_factory=Rechenvorgaben)
    bestandteile: list[ForderungsbestandteilEingabe] = Field(min_length=1, max_length=50)


class ForderungKurz(BaseModel):
    """Eine Zeile der Liste, gerechnet zum heutigen Tag."""

    id: uuid.UUID
    schuldner_id: uuid.UUID
    schuldner_name: str | None
    bezeichnung: str | None
    nicht_lesbar: bool = Field(description=_NICHT_LESBAR)
    zustand: Forderungszustand
    offen: Betragstext | None
    verjaehrt_ab: date | None = Field(
        description="Letzter Tag vor Eintritt der Verjährung, früheste Annahme über alles Offene."
    )
    naechste_wiedervorlage: date | None


class ForderungsbestandteilAusgabe(BaseModel):
    id: uuid.UUID
    kennung: str
    bezeichnung: str | None
    nicht_lesbar: bool = Field(description=_NICHT_LESBAR)
    art: Bestandteilart
    betrag: Betragstext
    entstanden_am: date | None
    faellig_am: date | None
    kenntnis_am: date | None
    zinsregeln: list[ZinsregelSchema]
    storniert_am: date | None


class ForderungsereignisAusgabe(BaseModel):
    """Eine Zahlung oder ein Ereignis ohne Buchung."""

    id: uuid.UUID
    typ: str
    datum: date
    storniert: bool
    betrag: Betragstext | None
    rate: Betragstext | None
    umfang: Erlassumfang | None
    bestandteile: list[str]
    versaeumnisurteil: bool
    gericht_land: str | None
    titel_id: uuid.UUID | None


class ForderungstitelEingabe(_Eingabe):
    art: Forderungstitelart
    stelle: str | None = Field(default=None, max_length=NAME_LAENGE)
    aktenzeichen: str | None = Field(default=None, max_length=NAME_LAENGE)
    land: str | None = Field(default=None, max_length=2)
    erlassen_am: date | None = None


class ForderungstitelAusgabe(BaseModel):
    id: uuid.UUID
    art: Forderungstitelart
    stelle: str | None
    aktenzeichen: str | None
    nicht_lesbar: bool = Field(description=_NICHT_LESBAR)
    land: str | None
    erlassen_am: date | None


class ForderungswiedervorlageEingabe(_Eingabe):
    betreff: str = Field(min_length=1, max_length=NAME_LAENGE)
    faellig_am: date
    notiz: str | None = Field(default=None, max_length=NOTIZ_LAENGE)
    erledigt_am: date | None = None


class ForderungswiedervorlageAusgabe(BaseModel):
    id: uuid.UUID
    betreff: str | None
    notiz: str | None
    nicht_lesbar: bool = Field(description=_NICHT_LESBAR)
    faellig_am: date
    erledigt_am: date | None


class ForderungsdokumentAusgabe(BaseModel):
    id: uuid.UUID
    art: Dateiart
    dateiname: str
    groesse: int
    angelegt_am: datetime
    entwurf: bool = Field(description="Ein abgelegtes Schreiben, kein hochgeladenes Dokument.")
    bezeichnung: str | None
    nicht_lesbar: bool = Field(description=_NICHT_LESBAR)
    datum_schreiben: date | None
    versendet_am: date | None


class ForderungsschriftstueckEingabe(_Eingabe):
    bezeichnung: str | None = Field(default=None, max_length=NAME_LAENGE)
    datum_schreiben: date | None = None
    versendet_am: date | None = None


# --- Berechnung ---------------------------------------------------------------------------------


class ForderungsabschnittAusgabe(BaseModel):
    """Ein Zeitraum mit gleichem Betrag und Satz im Rechenweg."""

    bestandteil: str
    von: date
    bis: date
    gruende: list[str]
    tage: int
    tagesbasis: int
    basis: Betragstext
    basiszins: Dezimaltext | None
    satz: Dezimaltext
    zins: Betragstext


class ForderungsanrechnungAusgabe(BaseModel):
    """Was eine Zahlung oder ein Verzicht auf einen Teil anrechnet; ohne Teil ist es zu viel."""

    datum: date
    verzicht: bool
    bestandteil: str | None
    gruppe: Gruppe | None
    betrag: Betragstext
    offen_danach: Betragstext | None


class ForderungsberechnungAusgabe(BaseModel):
    hauptforderung: Betragstext
    zinsen: Betragstext
    kosten: Betragstext
    offen: Betragstext
    ueberzahlung: Betragstext
    abschnitte: list[ForderungsabschnittAusgabe]
    anrechnungen: list[ForderungsanrechnungAusgabe]


class ForderungsverjaehrungAusgabe(BaseModel):
    """Verjährung eines Teils mit dem frühesten Ende der zulässigen Annahmen.

    Ist davon nichts mehr offen, sagt ``erledigung``, wodurch; Daten und Gründe fehlen dann.
    """

    gegenstand: str
    bestandteil: str
    norm: str
    beginn: date | None
    ende: date | None
    hemmungstage: int
    neubeginn: date | None
    warnen_ab: date | None
    fehlt: str | None
    hinweise: list[str]
    gruende: list[str] = Field(description="Offene Fragen, von denen das Ende abhängt.")
    erledigung: Erledigung | None


class ForderungAusgabe(BaseModel):
    id: uuid.UUID
    stichtag: date
    schuldner: SchuldnerAusgabe
    bezeichnung: str | None
    rechtsgrund: str | None
    notiz: str | None
    nicht_lesbar: bool = Field(description=_NICHT_LESBAR)
    vorgaben: Rechenvorgaben
    eroeffnet_am: date
    irrtuemlich_am: date | None
    zustand: Forderungszustand
    laufende_rate: Betragstext | None
    berechnung: ForderungsberechnungAusgabe | None
    verjaehrung: list[ForderungsverjaehrungAusgabe] | None
    verjaehrung_hinweis: str
    hinweise: list[str]
    bestandteile: list[ForderungsbestandteilAusgabe]
    ereignisse: list[ForderungsereignisAusgabe]
    titel: list[ForderungstitelAusgabe]
    wiedervorlagen: list[ForderungswiedervorlageAusgabe]
    dokumente: list[ForderungsdokumentAusgabe]


# --- Buchen und Erfassen ----------------------------------------------------------------------


class ForderungszahlungEingabe(_Eingabe):
    datum: date = Field(description="Tag des Eingangs.")
    betrag: Betragstext


class ForderungsereignisEingabe(_Eingabe):
    """Ein Ereignis ohne Buchung.

    ``zurueckgegeben`` gibt es nur bei ``zahlung``: eine Zahlung, die zurückging. Sie mindert den
    offenen Betrag nicht.
    """

    typ: Ereignistyp
    datum: date
    zurueckgegeben: bool = False
    rate: Betragstext | None = None
    umfang: Erlassumfang | None = None
    betrag: Betragstext | None = None
    bestandteile: list[str] = Field(default_factory=list[str], max_length=50)
    versaeumnisurteil: bool = False
    gericht_land: str | None = Field(default=None, max_length=2)
    titel_id: uuid.UUID | None = None


class ForderungGeschlossen(BaseModel):
    stornos: int


# --- Schreiben ----------------------------------------------------------------------------------


class ForderungsschreibenVorbelegung(BaseModel):
    empfaenger: PostanschriftDaten


class ForderungsschreibenEingabe(_Eingabe):
    absender: PostanschriftDaten
    empfaenger: PostanschriftDaten
    stichtag: date | None = Field(default=None, description="Ohne Angabe der heutige Tag.")
    zahlbar_bis: date | None = None
    zahlungsweg: str | None = Field(default=None, max_length=NAME_LAENGE)
