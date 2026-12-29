# SPDX-License-Identifier: AGPL-3.0-or-later
"""Schemas des Kursabrufs (Fachkonzept Kap. 4.5, 5.7, 11.1; E-73, E-75).

Den API-Schlüssel gibt es nur in der Eingabe; keine Antwort enthält ihn, auch nicht gekürzt.
"""

import uuid
from datetime import date, datetime
from typing import Annotated

from pydantic import BaseModel, ConfigDict, Field

from app.kern.web import Dezimaltext
from app.module.depot.api.auszuege_schemas import AuszugMitKuerzel
from app.module.depot.api.schemas import AbgerufeneKurseAusgabe, UmrechnungAusgabe
from app.module.depot.bestand import Vorgangsart
from app.module.depot.db import Quellenart
from app.module.depot.kursabruf.einrichtung import (
    HOECHSTLAENGE_KENNUNG,
    HOECHSTLAENGE_NAME,
    HOECHSTLAENGE_SCHLUESSEL,
)
from app.module.depot.kursabruf.lauf import Abrufstand, Anlass


class _Eingabe(BaseModel):
    model_config = ConfigDict(extra="forbid")


class KursFundstellen(_Eingabe):
    """Pfade in der JSON-Antwort einer eigenen Adresse, etwa ``kurse.*.datum``."""

    tag: str = Field(max_length=300)
    kurs: str = Field(max_length=300)
    waehrung: str = Field(max_length=300)


class KursabrufEingabe(_Eingabe):
    passwort: str
    quelle: Quellenart
    adresse: str | None = Field(
        default=None,
        max_length=2_000,
        description="Nur bei einer eigenen Adresse, mit den Platzhaltern {isin}, {kennung},"
        " {schluessel}, {von}, {bis}, {von_unix} und {bis_unix}.",
    )
    schluessel: str | None = Field(default=None, max_length=HOECHSTLAENGE_SCHLUESSEL + 100)
    fundstellen: KursFundstellen | None = None


class KursquelleAdresse(BaseModel):
    """Feste Adresse einer Quelle, für den Hinweis vor dem Einschalten."""

    quelle: Quellenart
    adresse: str


class LetzterAbruf(BaseModel):
    am: datetime
    offen: int = Field(description="Wertpapiere, für die Kurse fehlen.")
    meldung: str | None = Field(description="Fehlt, wenn der Abruf vollständig war.")


class KursabrufPapier(BaseModel):
    """Ein Wertpapier mit Bestand und seine Zuordnung zur eingeschalteten Quelle."""

    wertpapier_id: uuid.UUID
    isin: str
    name: str | None
    anleihe: bool = Field(description="Für Anleihen gibt es keinen Kursabruf.")
    kennung: str | None
    kennung_name: str | None
    boersenplatz: str | None
    waehrung: str | None = Field(description="Währung beim Zuordnen; fehlt ohne Zuordnung.")


class KursabrufAusgabe(BaseModel):
    """Stand des eigenen Kursabrufs. Vom Schlüssel nur, ob einer gespeichert ist."""

    eingeschaltet: bool
    feste_adressen: list[KursquelleAdresse]
    ezb_adresse: str = Field(description="Woher die Wechselkurse für fremde Währungen kommen.")
    papiere: list[KursabrufPapier] = Field(description="Leer, solange der Abruf aus ist.")
    quelle: Quellenart | None = None
    adresse: str | None = Field(default=None, description="Nur bei einer eigenen Adresse.")
    nicht_lesbar: bool = False
    schluessel_gespeichert: bool = False
    fundstellen: KursFundstellen | None = None
    kann_suchen: bool = False
    braucht_kennung: bool = False
    seit: datetime | None = None
    faellig: bool = Field(
        default=False, description="Heute wurde noch nicht abgerufen; beim Öffnen ist es dran."
    )
    letzter: LetzterAbruf | None = None
    ezb_zugestimmt: bool = Field(
        default=False, description="Ob das Programm Wechselkurse bei der EZB laden darf."
    )


class KurssucheEingabe(_Eingabe):
    """Die beiden Angaben danach ordnen nur die Treffer (E-81); an die Quelle geht der Begriff."""

    begriff: str = Field(
        min_length=1, max_length=HOECHSTLAENGE_KENNUNG, description="ISIN, Börsenkürzel oder Name."
    )
    auszug_waehrungen: list[Annotated[str, Field(max_length=10)]] = Field(
        default=[],
        max_length=20,
        description="Beim Einlesen eines Auszugs: Währungen, in denen er den Begriff als Kürzel"
        " führt.",
    )
    wertpapier_id: uuid.UUID | None = Field(
        default=None,
        description="Beim Zuordnen: Kürzel und Währung stammen aus früheren Auszügen.",
    )


class KurstrefferAusgabe(BaseModel):
    kennung: str
    name: str | None
    boersenplatz: str | None
    waehrung: str | None
    isin: str | None
    art: str | None
    kuerzel_wie_im_auszug: bool | None = Field(description="Fehlt ohne Angaben aus einem Auszug.")
    waehrung_wie_im_auszug: bool | None = Field(
        description="Fehlt ohne Angaben aus einem Auszug und wenn die Quelle keine Währung nennt."
    )


class KursvergleichAusgabe(BaseModel):
    """Der letzte Kauf oder Verkauf, zu dem der getestete Kurs nicht passt (E-81)."""

    preis: Dezimaltext = Field(
        description="In Euro je Stück, ohne Gebühr und Steuer, für die Anzeige gerundet."
    )
    tag: date
    art: Vorgangsart
    faktor: Dezimaltext = Field(
        description="Der größere Wert durch den kleineren, für die Anzeige gerundet: ab zehn ganz,"
        " darunter mit höchstens einer Nachkommastelle."
    )
    kurs_hoeher: bool
    bereinigt: bool = Field(description="Eine Teilung seit dem Handel ist eingerechnet.")


class KurstestEingabe(_Eingabe):
    wertpapier_id: uuid.UUID
    kennung: str | None = Field(default=None, max_length=HOECHSTLAENGE_KENNUNG)
    auszug: AuszugMitKuerzel | None = Field(
        default=None,
        description="Der Auszug, der gerade eingelesen wird: Seine Käufe und Verkäufe zählen beim"
        " Vergleich mit. Die Quelle bekommt davon nichts.",
    )


class KurstestAusgabe(BaseModel):
    """Was die Quelle nennt; gespeichert ist noch nichts."""

    name: str | None
    boersenplatz: str | None
    waehrung: str
    tag: date | None
    kurs: Dezimaltext | None = Field(description="Kurs in Euro.")
    vorlaeufig: bool
    umrechnung: UmrechnungAusgabe | None
    andere_isin: bool = Field(description="Die Quelle nennt zur Kennung eine andere ISIN.")
    zustimmung_noetig: bool = Field(
        description="Vor dem ersten Laden der Wechselkurse muss die Person zustimmen; bis dahin"
        " fehlen Tag und Kurs."
    )
    ohne_wechselkurs: str | None = Field(
        description="Meldung, wenn weder die EZB noch die Person einen Kurs für die Währung nennt;"
        " dann fehlen Tag und Kurs."
    )
    auffaellig: KursvergleichAusgabe | None = Field(
        description="Nur, wenn der Kurs auffällig vom letzten Kauf oder Verkauf abweicht."
    )


class AntwortZuAbgerufenen(_Eingabe):
    """Antwort auf die Frage nach den abgerufenen Kursen der bisherigen Zuordnung (E-81)."""

    entfernen: bool = Field(
        description="Sonst bleiben sie. Kurse von Hand und aus Dateien bleiben immer."
    )
    kurse: int = Field(
        ge=0, description="Ihre Zahl aus der Frage; stimmt sie nicht mehr, fragt das Programm neu."
    )


class KurskennungEingabe(_Eingabe):
    """Zuordnung, wie „Kurs testen“ sie gezeigt hat."""

    kennung: str | None = Field(
        min_length=1,
        max_length=HOECHSTLAENGE_KENNUNG,
        description="Fehlt nur, wenn eine eigene Adresse mit der ISIN auskommt.",
    )
    waehrung: str = Field(max_length=10)
    name: str | None = Field(default=None, max_length=HOECHSTLAENGE_NAME)
    boersenplatz: str | None = Field(default=None, max_length=HOECHSTLAENGE_NAME)
    abgerufene: AntwortZuAbgerufenen | None = Field(
        default=None, description="Erst nach der Frage; ohne sie ist nichts gespeichert."
    )


class KurskennungGespeichert(BaseModel):
    """Ändern sich Kennung, Währung oder Quelle und gibt es abgerufene Kurse, speichert erst eine
    Anfrage mit ``abgerufene`` (E-81)."""

    gespeichert: bool
    abgerufen: AbgerufeneKurseAusgabe | None = Field(description="Fehlt nach dem Speichern.")


class KursabrufStart(_Eingabe):
    anlass: Anlass


class AbrufPapierAusgabe(BaseModel):
    wertpapier_id: uuid.UUID
    name: str
    stand: Abrufstand
    meldung: str | None


class AbrufAusgabe(BaseModel):
    papiere: list[AbrufPapierAusgabe]
    neue_kurse: int
    verworfen: int = Field(description="Kurse aus der Zukunft, von null oder negative.")
    unlesbar: int = Field(description="Übersprungene Einträge ohne lesbares Datum oder Kurs.")
    meldung: str | None = Field(description="Warum der Abruf angehalten hat.")
    ezb_meldung: str | None = Field(description="Wenn die Wechselkurse nicht zu laden waren.")
