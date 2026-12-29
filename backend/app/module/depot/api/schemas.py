# SPDX-License-Identifier: AGPL-3.0-or-later
"""Schemas der Schnittstelle des Moduls Depot (Fachkonzept Kap. 4.5, 5.7, 9; E-71).

Beträge, Stückzahlen und Kurse stehen als Text, nie als JSON-Zahl (CLAUDE.md, Geld); Daten als
``YYYY-MM-DD``.
"""

import uuid
from datetime import date

from pydantic import Base64Bytes, BaseModel, ConfigDict, Field

from app.kern.rhythmus import Rhythmus
from app.kern.web import Betragstext, Blattnummer, Dezimaltext
from app.module.depot.bestand import Vorgangsart, Wertpapierart
from app.module.depot.csv_import import ZEILEN_HOECHSTENS, Zeilenstand
from app.module.depot.db import NAME_LAENGE, NOTIZ_LAENGE, Kursherkunft
from app.module.depot.verlauf import Zeitraum

_NICHT_LESBAR = "Ein Text lässt sich nicht öffnen; er ist dann null."
_KURS = "In Euro je Stück, bei einer Anleihe in Prozent des Nennwerts."
_STUECK = "Stückzahl; bei einer Anleihe der Nennbetrag in Euro."
DATEI_HOECHSTENS = 5 * 1024 * 1024


class _Eingabe(BaseModel):
    model_config = ConfigDict(extra="forbid")


class DepotAngelegt(BaseModel):
    id: uuid.UUID


# --- Wertpapier und Kurs ------------------------------------------------------------------------


class WertpapierEingabe(_Eingabe):
    """Der Name wird mit dem DEK verschlüsselt."""

    isin: str = Field(min_length=1, max_length=20)
    name: str = Field(min_length=1, max_length=NAME_LAENGE)
    art: Wertpapierart


class WertpapierAenderung(WertpapierEingabe):
    abgerufenes_entfernen: bool | None = Field(
        default=None,
        description="Antwort auf die Frage nach Kennungen und abgerufenen Kursen der bisherigen"
        " ISIN; Kurse von Hand und aus Dateien bleiben immer.",
    )


class WertpapierGeaendert(BaseModel):
    """Mit einer neuen ISIN gehören Kennungen und abgerufene Kurse zu einem anderen Papier. Gibt es
    welche, speichert erst eine Anfrage mit ``abgerufenes_entfernen`` (E-81)."""

    gespeichert: bool
    kennungen: int = Field(description="Kennungen der bisherigen ISIN; null nach dem Speichern.")
    kurse: int = Field(description="Abgerufene Kurse der bisherigen ISIN; null nach dem Speichern.")


class AbgerufeneKurseAusgabe(BaseModel):
    """Kurse der Quelle, auch die neben einem anderen Kurs und die noch nicht umgerechneten."""

    kurse: int
    von: date | None = Field(description="Tag des ältesten; fehlt ohne Kurse.")
    bis: date | None = Field(description="Tag des jüngsten; fehlt ohne Kurse.")


class AbgerufeneKurseEntfernen(_Eingabe):
    kurse: int = Field(ge=0, description="Ihre Zahl aus der Rückfrage.")


class AbgerufeneKurseEntfernt(BaseModel):
    """Entfernt wird nur, wenn die Zahl aus der Rückfrage noch stimmt (E-81)."""

    entfernt: bool
    abgerufen: AbgerufeneKurseAusgabe = Field(description="Was danach gespeichert ist.")


class KursEingabe(_Eingabe):
    tag: date
    kurs: Dezimaltext = Field(description=_KURS)


class UmrechnungAusgabe(BaseModel):
    """Woraus ein Kurs in Euro entstand (E-75)."""

    kurs: Dezimaltext = Field(description="Kurs laut Quelle, in ihrer Währung.")
    waehrung: str = Field(description="Kürzel laut Quelle; GBX sind britische Pence.")
    referenzkurs: Dezimaltext = Field(
        description="Einheiten je Euro, bei GBX des Pfunds: der Euro-Referenzkurs der EZB, sonst"
        " ein eigener Kurs."
    )
    tag: date = Field(description="Tag des Wechselkurses.")
    vorlaeufig: bool = Field(description="Vom Kurstag oder später gab es noch keinen Referenzkurs.")
    eigener: bool = Field(description="Umgerechnet zu einem eigenen Kurs, nicht zu dem der EZB.")


class KursAusgabe(BaseModel):
    id: uuid.UUID
    tag: date
    kurs: Dezimaltext = Field(description=_KURS)
    herkunft: Kursherkunft | None = Field(
        description="Fehlt bei älteren Kursen; sie stammen von Hand oder aus einer Datei."
    )
    abweichend: Dezimaltext | None = Field(
        description="Der Kurs der Quelle, wenn sie für diesen Tag einen anderen nennt."
    )
    sprung: bool = Field(
        description="Ein Kurs der Quelle weicht auffällig vom vorigen Kurs des Wertpapiers ab."
    )
    vorlaeufig: bool = Field(
        description="Ein Kurs der Quelle, abgerufen an dem Tag, für den er gilt."
    )
    umrechnung: UmrechnungAusgabe | None = Field(
        description="Zum Kurs der Quelle, wenn sie eine fremde Währung nennt; steht er in"
        " „abweichend“, gehört sie dazu."
    )


class WertpapierAusgabe(BaseModel):
    id: uuid.UUID
    isin: str
    name: str | None
    art: Wertpapierart
    nicht_lesbar: bool = Field(description=_NICHT_LESBAR)
    kurs: KursAusgabe | None = Field(description="Der letzte Kurs bis zum Stichtag.")


# --- Depot --------------------------------------------------------------------------------------


class DepotEingabe(_Eingabe):
    """Name und Bank werden mit dem DEK verschlüsselt."""

    name: str = Field(min_length=1, max_length=NAME_LAENGE)
    bank: str | None = Field(default=None, max_length=NAME_LAENGE)


class DepotAenderung(DepotEingabe):
    geschlossen_am: date | None = None


class DepotKurz(BaseModel):
    id: uuid.UUID
    name: str | None
    bank: str | None
    nicht_lesbar: bool = Field(description=_NICHT_LESBAR)
    geschlossen_am: date | None
    kurswert: Betragstext = Field(description="Summe der Bestände mit Kurs.")
    wertpapiere: int = Field(description="Wertpapiere mit Bestand.")
    ohne_kurs: int = Field(description="Davon ohne Kurs; sie fehlen im Kurswert.")
    hat_vorgang: bool = Field(description="Ob es bis zum Stichtag einen geltenden Vorgang gibt.")


class DepotpostenAusgabe(BaseModel):
    """Stücke aus einem Kauf oder einer Einbuchung, die noch da sind oder verbraucht wurden."""

    vorgang_id: uuid.UUID
    angeschafft_am: date
    stueck: Dezimaltext = Field(description=_STUECK)
    einstand: Betragstext | None = Field(description="Fehlt, wenn er unbekannt ist.")


class DepotpositionAusgabe(BaseModel):
    """Bestand eines Wertpapiers am Stichtag."""

    wertpapier_id: uuid.UUID
    stueck: Dezimaltext = Field(description=_STUECK)
    stueck_ohne_einstand: Dezimaltext = Field(
        description="Stücke mit unbekanntem Einstand; sie fehlen in Einstand und Gewinn."
    )
    einstand: Betragstext | None
    kurswert: Betragstext | None = Field(description="Fehlt ohne Kurs.")
    kurs_vor_teilung: date | None = Field(
        description="Tag der letzten Teilung, wenn der letzte Kurs von davor ist und nicht zählt."
    )
    gewinn: Betragstext | None = Field(description="Kurswert minus Einstand, nicht realisiert.")
    posten: list[DepotpostenAusgabe] = Field(description="Die ältesten zuerst.")


class DepotabgangAusgabe(BaseModel):
    """Verkauf oder Ausbuchung mit den Posten, die sie verbraucht."""

    vorgang_id: uuid.UUID
    wertpapier_id: uuid.UUID
    art: Vorgangsart
    tag: date
    stueck: Dezimaltext = Field(description=_STUECK)
    erloes: Betragstext | None = Field(
        description="Betrag abzüglich der Gebühr, ohne die Steuer; fehlt bei einer Ausbuchung."
    )
    einstand: Betragstext | None = Field(description="Fehlt, wenn er unbekannt ist.")
    gewinn: Betragstext | None = Field(description="Realisierter Gewinn oder Verlust.")
    verbrauch: list[DepotpostenAusgabe]


class AusschuettungenAusgabe(BaseModel):
    beginn: date = Field(description="Der erste Tag des Monats oder Jahres.")
    betrag: Betragstext
    gebuehr: Betragstext
    steuer: Betragstext
    netto: Betragstext


class DepotvorgangEingabe(_Eingabe):
    """Welche Angaben nötig sind, hängt von der Art ab; andere werden abgelehnt.

    Fremdwährung und Umrechnungskurs sind nur Angabe; Beträge stehen immer in Euro. Die Notiz
    wird mit dem DEK verschlüsselt.
    """

    art: Vorgangsart
    tag: date
    wertpapier_id: uuid.UUID | None = Field(
        default=None, description="Darf nur bei einer Gebühr oder Steuer fehlen."
    )
    stueck: Dezimaltext | None = Field(default=None, description=_STUECK)
    betrag: Betragstext | None = Field(default=None, description="Ohne Gebühr und Steuer.")
    gebuehr: Betragstext | None = None
    steuer: Betragstext | None = Field(
        default=None, description="Laut Abrechnung; eine Erstattung ist negativ."
    )
    neu: Dezimaltext | None = Field(default=None, description="Teilung: neue Stücke …")
    alt: Dezimaltext | None = Field(default=None, description="… für so viele alte.")
    einstand: Betragstext | None = Field(
        default=None, description="Einbuchung: gesamter Einstand; ohne ist er unbekannt."
    )
    angeschafft_am: date | None = Field(
        default=None, description="Einbuchung: Tag der Anschaffung; ohne gilt der Tag."
    )
    fremdwaehrung: str | None = Field(default=None, max_length=3)
    umrechnungskurs: Dezimaltext | None = None
    notiz: str | None = Field(default=None, max_length=NOTIZ_LAENGE)


class DepotvorgangAusgabe(BaseModel):
    id: uuid.UUID
    art: Vorgangsart
    tag: date
    wertpapier_id: uuid.UUID | None
    stueck: Dezimaltext | None
    betrag: Betragstext | None
    gebuehr: Betragstext
    steuer: Betragstext
    neu: Dezimaltext | None
    alt: Dezimaltext | None
    einstand: Betragstext | None
    angeschafft_am: date | None
    fremdwaehrung: str | None
    umrechnungskurs: Dezimaltext | None
    notiz: str | None
    nicht_lesbar: bool = Field(description=_NICHT_LESBAR)
    geldfluss: Betragstext = Field(
        description="Was der Vorgang auf dem Bankkonto bewegt; ein Ausgang ist negativ."
    )
    storniert: bool


class SparplanEingabe(_Eingabe):
    wertpapier_id: uuid.UUID
    betrag: Betragstext
    rhythmus: Rhythmus
    beginn: date
    ende: date | None = None


class SparplanAusgabe(BaseModel):
    id: uuid.UUID
    wertpapier_id: uuid.UUID
    betrag: Betragstext
    rhythmus: Rhythmus
    beginn: date
    ende: date | None


class DepotAusgabe(DepotKurz):
    stichtag: date
    positionen: list[DepotpositionAusgabe]
    abgaenge: list[DepotabgangAusgabe] = Field(description="Die neuesten zuerst.")
    ausschuettungen: list[AusschuettungenAusgabe] = Field(
        description="Je Monat, der neueste zuerst."
    )
    ausschuettungen_je_jahr: list[AusschuettungenAusgabe]
    vorgaenge: list[DepotvorgangAusgabe] = Field(
        description="Alle, auch stornierte; die neuesten zuerst."
    )
    sparplaene: list[SparplanAusgabe]


# --- Auswertung -----------------------------------------------------------------------------------


class DepotzielEingabe(_Eingabe):
    betrag: Betragstext | None = Field(
        description="Ausschüttungen im Monat in Euro; null entfernt das Ziel."
    )


class DepotgrenzeEingabe(_Eingabe):
    prozent: Dezimaltext | None = Field(
        description="Anteil eines Wertpapiers, über 0 und unter 100; null entfernt die Grenze."
    )


class ProzentAusgabe(BaseModel):
    genau: Dezimaltext = Field(description="Mit acht Nachkommastellen, zum Sortieren.")
    anzeige: Dezimaltext = Field(description="Auf eine Nachkommastelle gerundet.")


class AusschuettungAusgabe(BaseModel):
    """Ausschüttungen in Euro; ``davor`` heißt vor Gebühr und Steuer."""

    angekommen: Betragstext = Field(description="Nach Gebühr und Steuer.")
    davor: Betragstext = Field(description="Vor Gebühr und Steuer.")


class ErtragssatzAusgabe(BaseModel):
    angekommen: ProzentAusgabe
    davor: ProzentAusgabe


class KurspunktAusgabe(BaseModel):
    tag: date
    kurs: Dezimaltext


class AuswertungszeileAusgabe(BaseModel):
    """Was zu einer Position des Bestands gerechnet wird."""

    wertpapier_id: uuid.UUID
    anteil: ProzentAusgabe | None = Field(
        description="Am Kurswert des ganzen Depots; fehlt ohne Kurs."
    )
    gewinn_prozent: ProzentAusgabe | None
    schnitt: Dezimaltext | None = Field(
        description="Einstand je Stück, bei einer Anleihe in Prozent des Nennwerts."
    )
    ausschuettungen: AusschuettungAusgabe = Field(description="Der zwölf Monate.")
    ertrag_kurswert: ErtragssatzAusgabe | None
    ertrag_einstand: ErtragssatzAusgabe | None = Field(
        description="Fehlt, wenn der Einstand auch nur teilweise unbekannt ist."
    )
    zusammen: AusschuettungAusgabe | None = Field(
        description="Nicht realisierter Gewinn plus alle Ausschüttungen bis zum Stichtag."
    )
    ueber_grenze: bool
    kurse: list[list[KurspunktAusgabe]] = Field(
        description="Kurse der zwölf Monate, um Teilungen bereinigt; ein neuer Abschnitt beginnt,"
        " wo mehr als 31 Tage fehlen."
    )


class VerlaufswerteAusgabe(BaseModel):
    """Einstand und Gewinn zählen nur Stücke mit Kurs und bekanntem Einstand."""

    kurswert: Betragstext | None = Field(description="Fehlt ohne Kurs.")
    einstand: Betragstext | None
    gewinn: Betragstext | None
    gewinn_prozent: ProzentAusgabe | None


class VerlaufspunktAusgabe(VerlaufswerteAusgabe):
    """Fehlt der Kurswert, haben hier beide Reihen eine Lücke."""

    tag: date


class KurslosesPapierAusgabe(BaseModel):
    """Ein Wertpapier im Bestand, dem ein Kurs fehlt."""

    id: uuid.UUID
    isin: str
    name: str | None = Field(description="Fehlt, wenn er sich nicht entschlüsseln lässt.")
    art: Wertpapierart


class FehlendAusgabe(BaseModel):
    papier: KurslosesPapierAusgabe
    ab: date = Field(description="Der früheste Punkt des Zeitraums ohne Kurs.")
    punkte: int = Field(description="Punkte des Zeitraums ohne Kurs.")


class VerlaufslinieAusgabe(BaseModel):
    zeitraum: Zeitraum
    punkte: list[VerlaufspunktAusgabe] = Field(description="Aufsteigend, zuletzt heute.")
    luecken: list[FehlendAusgabe] = Field(
        description="Wertpapiere, für die Kurse fehlen, sodass die Linie reißt; "
        "zuerst die mit den meisten fehlenden Punkten."
    )
    ohne_kurs: list[FehlendAusgabe] = Field(
        description="Wertpapiere ohne Kurs im Zeitraum; sie fehlen ganz. Geordnet wie die Lücken."
    )
    ohne_einstand: int = Field(description="Wertpapiere mit unbekanntem Einstand von Stücken.")
    nachladbar: bool = Field(description="Ob das Nachladen von Kursen helfen kann.")


class DepotwertAusgabe(BaseModel):
    id: uuid.UUID
    kurswert: Betragstext | None = Field(description="Fehlt ohne Kurs.")


class DepotverlaufAusgabe(BaseModel):
    """Wertverlauf aller eigenen Depots; ``summe`` und ``je_depot`` gelten für heute."""

    stichtag: date
    summe: VerlaufswerteAusgabe
    je_depot: list[DepotwertAusgabe] = Field(description="Auch geschlossene.")
    ohne_kurs: list[KurslosesPapierAusgabe] = Field(
        description="Wertpapiere im Bestand, die heute keinen Kurs haben, nach Namen."
    )
    alter_kurs: int = Field(description="Wertpapiere, deren letzter Kurs älter als 31 Tage ist.")
    linien: list[VerlaufslinieAusgabe]


class DepotsummeEingabe(_Eingabe):
    wertpapiere: list[uuid.UUID] = Field(max_length=10_000)


class DepotsummeAusgabe(BaseModel):
    kurswert: Betragstext | None = Field(description="Fehlt, wenn kein Wertpapier einen Kurs hat.")
    anteil: ProzentAusgabe | None
    einstand: Betragstext | None = Field(
        description="Der Wertpapiere mit Kurs, soweit er bekannt ist."
    )
    gewinn: Betragstext | None
    gewinn_prozent: ProzentAusgabe | None
    ausschuettungen: AusschuettungAusgabe


class NichtMehrAusgabe(BaseModel):
    """Wertpapiere mit Ausschüttungen in den zwölf Monaten, die nicht mehr im Bestand sind."""

    anzahl: int
    ausschuettungen: AusschuettungAusgabe


class ErtragsjahrAusgabe(BaseModel):
    jahr: int
    monate: list[AusschuettungAusgabe] = Field(description="Von Januar bis Dezember.")
    monate_rund: list[AusschuettungAusgabe] = Field(description="Dieselben in vollen Euro.")
    summe: AusschuettungAusgabe


class ZielstandAusgabe(BaseModel):
    erreicht: int = Field(description="Teil des Ziels in ganzen Prozent, abgeschnitten.")
    ueberschlag: Betragstext | None = Field(
        description="Kurswert, der beim heutigen Ertrag zum Ziel gehört, ohne Kursänderung."
    )
    ertrag: ProzentAusgabe | None = Field(description="Der Ertrag, mit dem er gerechnet ist.")


class DepotauswertungAusgabe(BaseModel):
    """Kennzahlen eines Depots zum Stichtag (E-82). Keine Empfehlung."""

    stichtag: date
    beginn: date = Field(description="Der erste Tag der zwölf Monate bis zum Stichtag.")
    erster_vorgang: date | None
    zeilen: list[AuswertungszeileAusgabe]
    summe: DepotsummeAusgabe = Field(description="Über alle Zeilen.")
    groesstes: uuid.UUID | None = Field(description="Das Wertpapier mit dem größten Anteil.")
    ausschuettungen: AusschuettungAusgabe = Field(
        description="Des ganzen Depots in den zwölf Monaten."
    )
    im_monat: AusschuettungAusgabe = Field(description="Davon ein Zwölftel.")
    im_monat_vorjahr: AusschuettungAusgabe | None = Field(
        description="Ein Zwölftel des Kalenderjahres vor dem Stichtag."
    )
    nicht_mehr: NichtMehrAusgabe
    jahre: list[ErtragsjahrAusgabe] = Field(description="Das neueste zuerst.")
    ziel: Betragstext | None
    ziel_angekommen: ZielstandAusgabe | None
    ziel_davor: ZielstandAusgabe | None
    grenze: Dezimaltext | None
    ueber_grenze: int = Field(description="Zahl der Wertpapiere über der Grenze.")
    aeltere_kurse_fehlen: bool


# --- CSV ----------------------------------------------------------------------------------------


class DepotDateiformat(_Eingabe):
    trennzeichen: str = Field(default=";", min_length=1, max_length=1)
    kodierung: str = Field(default="utf-8", max_length=40)
    datumsformat: str = Field(default="%d.%m.%Y", max_length=40)
    dezimaltrennzeichen: str = Field(default=",", min_length=1, max_length=1)
    tausendertrennzeichen: str | None = Field(default=".", min_length=1, max_length=1)
    kopfzeilen_ueberspringen: int = Field(default=0, ge=0, le=1_000)


class DepotDatei(_Eingabe):
    """Die Datei wird gelesen und nicht gespeichert."""

    datei: Base64Bytes = Field(description="Inhalt der CSV- oder Excel-Datei.")
    blatt: Blattnummer = None
    dateiformat: DepotDateiformat = DepotDateiformat()


class DepotDateispalte(BaseModel):
    name: str
    werte: list[str] | None = Field(
        description="Alle verschiedenen Werte; fehlt, wenn es mehr als 50 sind."
    )


class DepotDateispalten(BaseModel):
    spalten: list[DepotDateispalte]
    zeilen: int


class Vorgangszuordnung(_Eingabe):
    """Überschrift der Spalte je Angabe. Entweder eine Spalte für die Art mit der Übersetzung
    ihrer Werte oder eine Art für alle Zeilen."""

    tag: str
    isin: str
    art: str | None = None
    arten: dict[str, Vorgangsart] = Field(default_factory=dict[str, Vorgangsart])
    art_fest: Vorgangsart | None = None
    name: str | None = None
    stueck: str | None = None
    betrag: str | None = None
    gebuehr: str | None = None
    steuer: str | None = None
    einstand: str | None = None
    art_neuer_wertpapiere: Wertpapierart = Wertpapierart.SONSTIGES


class VorgangsdateiVorschau(DepotDatei):
    spalten: Vorgangszuordnung


class VorgangsdateiUebernahme(VorgangsdateiVorschau):
    zeilen: list[int] = Field(
        min_length=1, max_length=ZEILEN_HOECHSTENS, description="Nummern aus der Vorschau."
    )


class VorgangszeileAusgabe(BaseModel):
    nummer: int = Field(description="Nummer der Zeile in der Datei.")
    stand: Zeilenstand
    fehler: str | None
    isin: str | None
    name: str | None
    neues_wertpapier: bool
    art: Vorgangsart | None
    tag: date | None
    stueck: Dezimaltext | None
    betrag: Betragstext | None
    gebuehr: Betragstext | None
    steuer: Betragstext | None


class VorgangsdateiAusgabe(BaseModel):
    zeilen: list[VorgangszeileAusgabe]
    uebergangen: int = Field(description="Zeilen, deren Art nicht zugeordnet ist.")


class Kurszuordnung(_Eingabe):
    """Überschrift der Spalte je Angabe. Entweder eine Spalte für den Tag oder ein Tag für alle
    Kurse."""

    isin: str
    kurs: str
    tag: str | None = None
    tag_fest: date | None = None


class Kursdatei(DepotDatei):
    spalten: Kurszuordnung


class KurszeileAusgabe(BaseModel):
    nummer: int
    stand: Zeilenstand
    fehler: str | None
    isin: str | None
    name: str | None
    tag: date | None
    kurs: Dezimaltext | None


class KursdateiAusgabe(BaseModel):
    zeilen: list[KurszeileAusgabe]
    uebergangen: int = Field(description="Zeilen zu Wertpapieren, die nicht angelegt sind.")


class DepotUebernommen(BaseModel):
    anzahl: int
