# SPDX-License-Identifier: AGPL-3.0-or-later
"""Schemas der Auszüge mit Vorlage (Fachkonzept Kap. 5.7, 8, 11.1; E-74)."""

import uuid
from datetime import date, datetime
from typing import Self

from pydantic import Base64Bytes, BaseModel, ConfigDict, Field, model_validator

from app.kern.web import Betragstext, Blattnummer, Dezimaltext
from app.module.depot.api.schemas import WertpapierEingabe
from app.module.depot.auszug.einlesen import Auszugsstand
from app.module.depot.auszug.revolut import KUERZEL_LAENGE
from app.module.depot.auszug.vorlage import ZEILEN_HOECHSTENS
from app.module.depot.bestand import Vorgangsart
from app.module.depot.db import Auszugsvorlage

_EURO = "In Euro."


class _Eingabe(BaseModel):
    model_config = ConfigDict(extra="forbid")


class AuszugErkennen(_Eingabe):
    datei: Base64Bytes = Field(description="Inhalt der Datei.")
    blatt: Blattnummer = None


class AuszugErkannt(BaseModel):
    vorlage: Auszugsvorlage | None = Field(description="Fehlt, wenn keine passt.")


class AuszugDatei(_Eingabe):
    """Der Server liest die Datei nur im Speicher; sie geht bei jedem Schritt mit."""

    datei: Base64Bytes = Field(description="Inhalt des Auszugs.")
    blatt: Blattnummer = None
    vorlage: Auszugsvorlage


class AuszugMitKuerzel(AuszugDatei):
    """Die Zeilen eines Kürzels, etwa für den Vergleich beim Testen einer Kennung (E-81)."""

    kuerzel: str = Field(min_length=1, max_length=KUERZEL_LAENGE)


class Auszugswahl(_Eingabe):
    nummer: int
    ohne_gebuehr: bool = Field(default=False, description="Ohne die vermutete Gebühr.")
    nochmal: bool = Field(
        default=False, description="Bewusst übernehmen, obwohl die Zeile schon übernommen ist."
    )


class AuszugAuswahl(AuszugDatei):
    zeilen: list[Auszugswahl] = Field(max_length=ZEILEN_HOECHSTENS)


class AuszugszeileAusgabe(BaseModel):
    """Eine Zeile, aus der ein Vorgang werden kann."""

    nummer: int = Field(description="Nummer der Zeile in der Datei.")
    stand: Auszugsstand
    zeitpunkt: datetime
    tag: date = Field(description="Tag des Zeitpunkts in der Zeitzone der Installation.")
    kuerzel: str
    wertpapier_id: uuid.UUID | None
    art: Vorgangsart
    stueck: Dezimaltext | None
    gesamt: Betragstext = Field(description="Gesamtbetrag der Zeile. " + _EURO)
    betrag: Betragstext = Field(description="Betrag neben der vermuteten Gebühr. " + _EURO)
    gebuehr: Betragstext | None = Field(
        description="Vermutete Gebühr, aus der Differenz berechnet. " + _EURO
    )
    fremdwaehrung: str | None
    umrechnungskurs: Dezimaltext | None = Field(description="Einheiten der Währung je Euro.")
    abweichung: bool = Field(
        description="Stück mal Preis passt nicht zum Gesamtbetrag, und eine Gebühr erklärt es"
        " nicht."
    )


class AuszugsfehlerAusgabe(BaseModel):
    nummer: int = Field(description="Nummer der Zeile in der Datei.")
    fehler: str


class UnbekannteArtAusgabe(BaseModel):
    art: str = Field(description="Wie sie in der Datei steht.")
    anzahl: int


class AuszugskuerzelAusgabe(BaseModel):
    kuerzel: str
    wertpapier_id: uuid.UUID | None = Field(description="Fehlt, solange nichts zugeordnet ist.")
    zeilen: int
    waehrungen: list[str] = Field(description="Währungen seiner Zeilen im Auszug.")


class AuszugsbestandAusgabe(BaseModel):
    """Stückzahl eines Wertpapiers vor und nach dem Import."""

    wertpapier_id: uuid.UUID
    vorher: Dezimaltext
    nachher: Dezimaltext | None = Field(
        description="Fehlt, wenn an einem Tag mehr hinausginge, als da ist."
    )
    ueberschritten_am: date | None = Field(description="Dieser Tag.")


class AuszugVorschau(BaseModel):
    zeilen: list[AuszugszeileAusgabe] = Field(description="Nach Zeitpunkt, die ältesten zuerst.")
    fehler: list[AuszugsfehlerAusgabe]
    ein_auszahlungen: int = Field(description="Sind keine Vorgänge im Depot.")
    unbekannt: list[UnbekannteArtAusgabe]
    kuerzel: list[AuszugskuerzelAusgabe]
    bestand: list[AuszugsbestandAusgabe] = Field(description="Mit allen neuen Zeilen.")


class KuerzelEingabe(_Eingabe):
    """Ohne Wertpapier entfernt die Anfrage die Zuordnung."""

    vorlage: Auszugsvorlage
    kuerzel: str = Field(min_length=1, max_length=KUERZEL_LAENGE)
    wertpapier_id: uuid.UUID | None = None
    neu: WertpapierEingabe | None = Field(default=None, description="Legt das Wertpapier an.")

    @model_validator(mode="after")
    def _eines(self) -> Self:
        if self.wertpapier_id is not None and self.neu is not None:
            msg = "Wähle entweder ein vorhandenes Wertpapier oder lege ein neues an, nicht beides."
            raise ValueError(msg)
        return self


class KuerzelZugeordnet(BaseModel):
    wertpapier_id: uuid.UUID | None
