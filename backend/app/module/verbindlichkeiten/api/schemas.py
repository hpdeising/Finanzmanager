# SPDX-License-Identifier: AGPL-3.0-or-later
"""Schemas der Schnittstelle des Moduls Verbindlichkeiten.

Beträge und Sätze stehen als Text (CLAUDE.md, Geld); Daten als ``YYYY-MM-DD``. Aus diesen
Schemas entsteht die OpenAPI-Beschreibung, aus der die Oberfläche ihre Typen erzeugt.
"""

import uuid
from datetime import date, datetime
from typing import Annotated, Literal

from pydantic import BaseModel, BeforeValidator, ConfigDict, Field, StrictBool

from app.kern.web import Betragstext, Dezimaltext
from app.module.verbindlichkeiten.akten.glaeubiger import NOTIZ
from app.module.verbindlichkeiten.akten.texte import LAENGE, Aktentext
from app.module.verbindlichkeiten.akten.vollstaendigkeit import Fehlangabe
from app.module.verbindlichkeiten.dashboard import Ampel
from app.module.verbindlichkeiten.db import ZEILE
from app.module.verbindlichkeiten.domain import (
    NOTIZ_WIEDERVORLAGE,
    SUCHE_LAENGE,
    TEXT_SCHRIFTVERKEHR,
    Anrechnungsregel,
    Bestandteilart,
    Bestreitensumfang,
    Ereignistyp,
    Erlassumfang,
    Glaeubigerart,
    Gruppe,
    Nachweis,
    Schriftrichtung,
    Stelle,
    Tageszaehlung,
    Teilung,
    Titelart,
    Vergleichspartei,
    Vertreterart,
    Wiedervorlagekategorie,
    Wiedervorlagestand,
    Zahltag,
    Zinsbeginn,
    Zinsregeltyp,
)
from app.module.verbindlichkeiten.fristen import Fristart
from app.module.verbindlichkeiten.status import Aufgabentyp, Merkmal, Status
from app.module.verbindlichkeiten.zuordnung import Grund
from app.rechenwerk.verjaehrung import Fehlend, Verjaehrungsfall


class _Eingabe(BaseModel):
    model_config = ConfigDict(extra="forbid")


def _ohne_rand(wert: object) -> object:
    """Leerzeichen am Rand fallen weg; eine leere Eingabe heißt „keine Angabe“."""
    if isinstance(wert, str):
        return wert.strip() or None
    return wert


Textangabe = Annotated[str | None, BeforeValidator(_ohne_rand)]

Kontaktzeile = Annotated[
    Annotated[str, Field(max_length=ZEILE, pattern=r"^[^\x00-\x1f]*$")] | None,
    BeforeValidator(_ohne_rand),
]
"""Kontaktangabe am Gläubiger oder Vertreter (E-57, E-59): eine Zeile bis 300 Zeichen ohne
Steuerzeichen; auch das Aktenzeichen."""


# --- Eingaben ---------------------------------------------------------------------------------


class GlaeubigerEingabe(_Eingabe):
    """Neuer Gläubiger (Kap. 4.5, E-57); die Notiz kommt mit der Änderung dazu."""

    name: str = Field(min_length=1)
    art: Glaeubigerart | None = None
    anschrift: Textangabe = None
    iban: Textangabe = None
    ansprechpartner: Kontaktzeile = None
    telefon: Kontaktzeile = None
    email: Kontaktzeile = None


class GlaeubigerAenderung(GlaeubigerEingabe):
    """Alle Angaben eines Gläubigers; ersetzt die bisherigen (E-57, E-62).

    Eine leere Angabe heißt „keine Angabe“. Die Notiz wird mit dem DEK verschlüsselt.
    """

    notiz: str | None = Field(default=None, max_length=NOTIZ)


class VertreterEingabe(_Eingabe):
    """Neuer Vertreter (Kap. 4.5, E-59); die Notiz kommt mit der Änderung dazu."""

    name: str = Field(min_length=1)
    art: Vertreterart
    anschrift: Textangabe = None
    ansprechpartner: Kontaktzeile = None
    telefon: Kontaktzeile = None
    email: Kontaktzeile = None


class VertreterAenderung(VertreterEingabe):
    """Alle Angaben eines Vertreters; ersetzt die bisherigen (E-59, E-62).

    Eine leere Angabe heißt „keine Angabe“. Die Notiz wird mit dem DEK verschlüsselt.
    """

    notiz: str | None = Field(default=None, max_length=NOTIZ)


class AktenzeichenAngaben(_Eingabe):
    """Aktenzeichen ohne Verweis auf den Vertreter; gemeinsam mit der Übernahme (E-63)."""

    stelle: Stelle
    aktenzeichen: str = Field(min_length=1)


class AktenzeichenEingabe(AktenzeichenAngaben):
    """Ein weiteres Aktenzeichen der Akte mit der Stelle, die es vergeben hat (E-59).

    ``vertreter_id`` nennt den Vertreter, nur und immer bei der Stelle ``vertreter``.
    """

    vertreter_id: uuid.UUID | None = None


class TitelEingabe(_Eingabe):
    """Alle Angaben eines Titels der Akte; beim Ändern ersetzen sie die bisherigen (E-59).

    ``land`` ist das Kürzel eines Landes wie ``gericht_land`` eines Ereignisses. Ob der Titel
    vorliegt oder der Gläubiger ihn nur behauptet, sagt ``nachweis``.
    """

    art: Titelart
    stelle: str | None = Field(
        default=None,
        description="Gericht oder Behörde, eine Zeile; leer oder null heißt „fehlt“ (E-65).",
    )
    land: str | None = None
    aktenzeichen: str | None = Field(
        default=None, description="Eine Zeile; leer oder null heißt „fehlt“ (E-65)."
    )
    erlassen_am: date | None = None
    nachweis: Nachweis


class Parameter(_Eingabe):
    """Aktenparameter (Kap. 5.1) mit den Voreinstellungen des Fachkonzepts."""

    anrechnung: Anrechnungsregel = Anrechnungsregel.BGB_367
    reihenfolge: list[Gruppe] | None = None
    tageszaehlung: Tageszaehlung = Tageszaehlung.ACT_365
    zinsbeginn: Zinsbeginn = Zinsbeginn.GENANNTER_TAG
    zahltag: Zahltag = Zahltag.ALTER_BETRAG
    teilung: Teilung = Teilung.KALENDER
    teilungstage: list[date] = Field(default_factory=list[date])


class AkteEingabe(_Eingabe):
    glaeubiger_id: uuid.UUID
    aktenzeichen_glaeubiger: Kontaktzeile = Field(
        default=None, description="Wird das erste Aktenzeichen der Akte, Stelle Gläubiger (E-59)."
    )
    verbraucherdarlehen: bool = False
    oeffentlich_rechtlich: bool = Field(
        default=False,
        description=(
            "Öffentlich-rechtliche Forderung: keine Fristen und keine Verjährung, nur ein Hinweis"
            " (E-59, P-26)."
        ),
    )
    parameter: Parameter = Field(default_factory=Parameter)


class OeffentlichRechtlichEingabe(_Eingabe):
    """Kennzeichen öffentlich-rechtlich setzen oder entfernen (E-59)."""

    oeffentlich_rechtlich: StrictBool


class SprachmodellErlaubnisEingabe(_Eingabe):
    """„Andere dürfen diese Akte mit einem Sprachmodell besprechen“ (E-66)."""

    andere: StrictBool


class AktentexteEingabe(_Eingabe):
    """Rechtsgrund, Notiz und Einschätzung (E-57); ersetzt alle drei.

    Ein leerer Text oder einer nur aus Leerraum heißt „keine Angabe“.
    """

    rechtsgrund: str | None = Field(default=None, max_length=LAENGE["rechtsgrund"])
    notiz: str | None = Field(default=None, max_length=LAENGE["notiz"])
    einschaetzung: str | None = Field(default=None, max_length=LAENGE["einschaetzung"])


class ZinsregelSchema(_Eingabe):
    typ: Zinsregeltyp
    ab: date | None = None
    bis: date | None = None
    aufschlag: Dezimaltext | None = None
    satz: Dezimaltext | None = None


class BestandteilEingabe(_Eingabe):
    kennung: str = Field(min_length=1)
    art: Bestandteilart
    betrag: Betragstext
    entstanden_am: date | None = None
    faellig_am: date | None = None
    kenntnis_am: date | None = None
    zinsregeln: list[ZinsregelSchema] = Field(default_factory=list[ZinsregelSchema])


Uhrzeittext = Annotated[
    str,
    Field(
        pattern=r"^([01][0-9]|2[0-3]):[0-5][0-9]$",
        description="Uhrzeit ohne Zeitzone, so wie eingegeben, als HH:MM (Kap. 4.5, E-57).",
        examples=["10:15"],
    ),
]


class EreignisAngaben(_Eingabe):
    """Angaben eines Ereignisses ohne Verweise auf Vertreter und Titel; gemeinsam mit der
    Übernahme, die über Herkunftsschlüssel verweist (E-63)."""

    typ: Ereignistyp
    datum: date | None
    uhrzeit: Uhrzeittext | None = None
    versaeumnisurteil: bool = False
    bekanntgabe_am: date | None = None
    gericht_land: str | None = None
    # Nur bei ratenplan_vereinbart (Kap. 8, 29.11.2026) und vergleich_vereinbart (E-58),
    # optional: Betrag der vereinbarten Rate.
    rate: Betragstext | None = None
    # Nur bei eintragungsanordnung, optional; belegt V-04 vor (Kap. 4.5, 9, 08.12.2026).
    dr_aktenzeichen: Textangabe = None
    gerichtsvollzieher: Textangabe = None
    umfang: Bestreitensumfang | Erlassumfang | None = Field(
        default=None,
        description="Bei forderung_bestritten Pflicht: Umfang des Bestreitens (ganz, teilweise); "
        "Angabe, keine Rechengröße (E-57). Bei erlass Pflicht: rest für die ganze Restschuld "
        "oder betrag (E-58).",
    )
    bestritten_betrag: Betragstext | None = Field(
        default=None,
        description="Nur bei forderung_bestritten mit Umfang teilweise, optional: der "
        "bestrittene Betrag; er ändert die Restschuld nicht (E-57).",
    )
    von: Vergleichspartei | None = Field(
        default=None,
        description="Nur bei vergleich_angeboten und dort Pflicht: wer den Vergleich anbietet "
        "(E-58).",
    )
    betrag: Betragstext | None = Field(
        default=None,
        description="Bei vergleich_angeboten und vergleich_vereinbart Pflicht: der Betrag des "
        "Vergleichs; er ändert die Restschuld nicht. Bei erlass mit Umfang betrag Pflicht: der "
        "erlassene Betrag (E-58).",
    )
    bestandteile: list[str] = Field(
        default_factory=list[str],
        description="Nur bei erlass mit Umfang betrag, optional: die Kennungen der Bestandteile, "
        "auf die der Erlass verteilt wird; ohne Angabe nach der Anrechnungsregel der Akte "
        "(E-58, P-27).",
    )
    gueltig_bis: date | None = Field(
        default=None,
        description="Nur bei vergleich_angeboten, optional: Das Angebot gilt bis zum Ablauf "
        "dieses Tags (Kap. 6, E-58).",
    )
    zahlbar_bis: date | None = Field(
        default=None,
        description="Nur bei vergleich_vereinbart und dort Pflicht: bis wann der Betrag zu "
        "zahlen ist (E-58).",
    )


class EreignisEingabe(EreignisAngaben):
    """Ereignis ohne Buchung; Zahlungen über ``/zahlungen``, Schriftverkehr über
    ``/schriftverkehr``."""

    # Nur bei vertreterwechsel: der Vertreter ab diesem Tag; null heißt „kein Vertreter“ (E-59).
    vertreter_id: uuid.UUID | None = None
    # Nur bei Zustellung, Rechtskraft oder Errichtung eines Titels, optional: der Titel der
    # Akte, zu dem das Ereignis gehört (E-59).
    titel_id: uuid.UUID | None = None


class SchriftverkehrEingabe(_Eingabe):
    """Schriftverkehr an der Akte oder am Gläubiger (E-57); der Text wird mit dem DEK
    verschlüsselt (E-62)."""

    datum: date
    uhrzeit: Uhrzeittext | None = None
    richtung: Schriftrichtung
    art: Textangabe = Field(
        default=None, description="Eine Zeile bis 300 Zeichen, etwa „Brief“ oder „Telefonat“."
    )
    text: str = Field(max_length=TEXT_SCHRIFTVERKEHR)


class WiedervorlageEingabe(_Eingabe):
    """Wiedervorlage an der Akte oder am Gläubiger (E-57): ein eingetragener Termin ohne Norm.

    Die Notiz wird mit dem DEK verschlüsselt (E-62); der Betreff bleibt lesbar. Erledigt wird
    sie mit ``erledigt_am``, nicht durch Löschen.
    """

    betreff: str = Field(description="Eine Zeile bis 300 Zeichen.")
    kategorie: Wiedervorlagekategorie
    faellig_am: date
    erledigt_am: date | None = None
    notiz: str | None = Field(default=None, max_length=NOTIZ_WIEDERVORLAGE)


class ChronikAbfrage(_Eingabe):
    """Filter und Suche der Chronik (E-57); die Suchbegriffe stehen im Rumpf, nie in der URL
    (E-62)."""

    richtungen: list[Schriftrichtung] = Field(
        default_factory=list[Schriftrichtung],
        description="Leer: alle Ereignisse; sonst nur Schriftverkehr dieser Richtungen.",
    )
    suche: str = Field(
        default="",
        max_length=SUCHE_LAENGE,
        description="Jedes Wort muss in Text oder Art eines Schriftverkehrs stehen, ohne "
        "Rücksicht auf Groß- und Kleinschreibung; leer: keine Suche.",
    )


class ZahlungEingabe(_Eingabe):
    datum: date
    betrag: Betragstext


class ZuordnungEingabe(_Eingabe):
    akte_id: uuid.UUID
    betrag: Betragstext


class BestaetigungEingabe(_Eingabe):
    """Bestätigte Zuordnung einer Importzeile (Kap. 8, Schritt 5); je Akte ein Teilbetrag."""

    zuordnungen: list[ZuordnungEingabe] = Field(min_length=1)
    duplikat_bestaetigt: bool = False


# --- Ausgaben ---------------------------------------------------------------------------------


class Angelegt(BaseModel):
    id: uuid.UUID


class FestschreibungEingabe(_Eingabe):
    """Stichtag einer neuen Festschreibung (Kap. 5.2 Schritt 7, E-25)."""

    stichtag: date


class FestschreibungsbetragAusgabe(BaseModel):
    """Betrag einer Buchung der Festschreibung auf einem Konto; Soll positiv, Haben negativ."""

    konto: str
    betrag: Betragstext


class FestschreibungsbuchungAusgabe(BaseModel):
    """Buchung einer Festschreibung; ``korrigiert`` ist bei einer Korrekturbuchung der Stichtag
    des korrigierten Zeitraums (Kap. 5.2 Schritt 7)."""

    art: Literal["zinslauf", "anrechnung", "erlass"]
    korrigiert: date | None
    text: str | None
    posten: list[FestschreibungsbetragAusgabe]


class FestschreibungAusgabe(BaseModel):
    """Festschreibung der Akte; ihr Zeitraum reicht vom Tag nach ``vorige`` bis einschließlich
    ``stichtag``, ohne ``vorige`` alles bis zum Stichtag (Kap. 4.5)."""

    id: uuid.UUID
    stichtag: date
    vorige: date | None
    erfasst_am: datetime
    buchungen: list[FestschreibungsbuchungAusgabe]


Stufe = Literal["lesen", "bearbeiten", "eigentuemer"]
"""Was der angemeldete Benutzer an einer Akte darf (Kap. 11.1, Rechte; E-54)."""


class GlaeubigerAusgabe(BaseModel):
    id: uuid.UUID
    name: str


class GlaeubigerDetail(BaseModel):
    """Ein Gläubiger mit entschlüsselter Notiz (E-57, E-62); ``null`` ist keine Angabe."""

    id: uuid.UUID
    name: str
    art: Glaeubigerart | None
    anschrift: str | None
    iban: str | None
    ansprechpartner: str | None
    telefon: str | None
    email: str | None
    notiz: str | None
    notiz_nicht_lesbar: bool = Field(
        description="Die Notiz lässt sich nicht öffnen; ``notiz`` ist dann null (E-62)."
    )
    bearbeiten: bool = Field(description="Der angemeldete Benutzer darf die Angaben ändern.")


class VertreterAusgabe(BaseModel):
    id: uuid.UUID
    name: str
    art: Vertreterart


class VertreterDetail(BaseModel):
    """Ein Vertreter mit entschlüsselter Notiz (E-59, E-62); ``null`` ist keine Angabe."""

    id: uuid.UUID
    name: str
    art: Vertreterart
    anschrift: str | None
    ansprechpartner: str | None
    telefon: str | None
    email: str | None
    notiz: str | None
    notiz_nicht_lesbar: bool = Field(
        description="Die Notiz lässt sich nicht öffnen; ``notiz`` ist dann null (E-62)."
    )
    bearbeiten: bool = Field(description="Der angemeldete Benutzer darf die Angaben ändern.")


class WiedervorlageAusgabe(BaseModel):
    """Eine Wiedervorlage mit entschlüsselter Notiz (E-57, E-62) und ihrem Stand heute."""

    id: uuid.UUID
    betreff: str
    kategorie: Wiedervorlagekategorie
    faellig_am: date
    erledigt_am: date | None
    notiz: str | None
    notiz_nicht_lesbar: bool = Field(
        description="Die Notiz lässt sich nicht öffnen; ``notiz`` ist dann null (E-62)."
    )
    stand: Wiedervorlagestand = Field(
        description="Warnt 7 Tage vorher (``bald``), am Tag selbst (``heute``) und danach "
        "(``ueberfaellig``), bis sie erledigt ist."
    )
    angelegt_am: datetime


class AktenzeichenAusgabe(BaseModel):
    """Ein Aktenzeichen der Akte; ``vertreter`` nur bei der Stelle ``vertreter`` (E-59)."""

    id: uuid.UUID
    stelle: Stelle
    aktenzeichen: str
    vertreter: VertreterAusgabe | None


class TitelAusgabe(BaseModel):
    """Ein Titel der Akte (E-59)."""

    id: uuid.UUID
    art: Titelart
    stelle: str | None = Field(description="null heißt „fehlt“ (E-65).")
    land: str | None
    aktenzeichen: str | None = Field(description="null heißt „fehlt“ (E-65).")
    erlassen_am: date | None
    nachweis: Nachweis


class AktenZeile(BaseModel):
    id: uuid.UUID
    glaeubiger_name: str
    aktenzeichen_glaeubiger: str | None = Field(
        description="Das zuerst erfasste Aktenzeichen des Gläubigers (E-59)."
    )
    angelegt_am: datetime
    status: Status | None
    restschuld: Betragstext | None
    irrtuemlich: bool = Field(description="Als irrtümlich angelegt geschlossen (E-46).")
    stufe: Stufe = Field(description="Was der angemeldete Benutzer an der Akte darf (E-54).")
    ruhend: bool = Field(
        description="Die Akte ruht zum Stichtag; sie steht am Ende der Liste (Kap. 6, E-57)."
    )


class AktentexteAusgabe(BaseModel):
    """Rechtsgrund, Notiz und Einschätzung (E-57), entschlüsselt; ``null`` ist leer."""

    rechtsgrund: str | None
    notiz: str | None
    einschaetzung: str | None
    nicht_lesbar: list[Aktentext] = Field(
        description="Texte, die sich nicht öffnen lassen; ihr Wert ist null (E-62)."
    )


class BestandteilAusgabe(BaseModel):
    kennung: str
    art: Bestandteilart
    betrag: Betragstext
    entstanden_am: date | None
    faellig_am: date | None
    kenntnis_am: date | None
    zinsregeln: list[ZinsregelSchema]
    aufgeteilt_am: date | None = Field(
        default=None,
        description="Bei einer aufgeteilten Nebenforderung der Tag der Aufteilung; die "
        "Berechnung lässt sie weg (E-65).",
    )
    storniert_am: date | None = Field(
        default=None,
        description="Bei einem stornierten Bestandteil der Tag des Stornos; die Berechnung "
        "lässt ihn weg.",
    )


class EreignisAusgabe(BaseModel):
    id: uuid.UUID
    typ: Ereignistyp
    datum: date | None
    uhrzeit: str | None = Field(description="HH:MM ohne Zeitzone, so wie eingegeben.")
    richtung: Schriftrichtung | None = Field(description="Nur bei schriftverkehr.")
    art: str | None = Field(description="Nur bei schriftverkehr, optional.")
    versaeumnisurteil: bool
    bekanntgabe_am: date | None
    gericht_land: str | None
    betrag: Betragstext | None = Field(
        description="Bei zahlung der Betrag der Zahlung; bei vergleich_angeboten und "
        "vergleich_vereinbart der Betrag des Vergleichs, bei erlass mit Umfang betrag der "
        "erlassene Betrag (E-58)."
    )
    rate: Betragstext | None
    dr_aktenzeichen: str | None
    gerichtsvollzieher: str | None
    vertreter: VertreterAusgabe | None = Field(
        description="Nur bei vertreterwechsel: der Vertreter ab diesem Tag; null heißt "
        "„kein Vertreter“ (E-59)."
    )
    titel_id: uuid.UUID | None = Field(
        description="Der Titel der Akte, zu dem eine Zustellung, Rechtskraft oder Errichtung "
        "gehört; null heißt, das Ereignis nennt keinen (E-59)."
    )
    umfang: Bestreitensumfang | Erlassumfang | None = Field(
        description="Bei forderung_bestritten der Umfang des Bestreitens, null bei einem "
        "Bestreiten ohne Angabe des Umfangs aus der Zeit vor M9b (E-57); bei erlass rest oder "
        "betrag (E-58)."
    )
    bestandteile: list[str] = Field(
        description="Nur bei erlass: die Kennungen der Bestandteile, auf die er verteilt wird; "
        "leer heißt nach der Anrechnungsregel der Akte (E-58, P-27)."
    )
    bestritten_betrag: Betragstext | None = Field(
        description="Nur bei forderung_bestritten mit Umfang teilweise, optional (E-57)."
    )
    von: Vergleichspartei | None = Field(description="Nur bei vergleich_angeboten (E-58).")
    gueltig_bis: date | None = Field(description="Nur bei vergleich_angeboten, optional (E-58).")
    zahlbar_bis: date | None = Field(description="Nur bei vergleich_vereinbart (E-58).")
    storniert: bool


class ChronikEintrag(BaseModel):
    """Ein Ereignis der Chronik (E-57); bei ``schriftverkehr`` mit dem entschlüsselten Text."""

    id: uuid.UUID
    typ: Ereignistyp
    datum: date | None
    uhrzeit: str | None
    richtung: Schriftrichtung | None
    art: str | None
    text: str | None = Field(description="Nur bei schriftverkehr; null, wenn nicht lesbar.")
    nicht_lesbar: bool = Field(description="Der Text lässt sich nicht öffnen (E-62).")
    betrag: Betragstext | None = Field(
        description=(
            "Bei zahlung der Betrag der Zahlung; bei vergleich_angeboten und vergleich_vereinbart "
            "der Betrag des Vergleichs (E-58)."
        )
    )
    storniert: bool


class AbschnittAusgabe(BaseModel):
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


class Berechnung(BaseModel):
    """Zinsen und Anrechnung zum Stichtag (Kap. 5.2, 5.3); Restschuld nach Kap. 4.1."""

    hauptforderung: Betragstext
    zinsen: Betragstext
    kosten: Betragstext
    nebenforderung: Betragstext = Field(
        description="Offener Teil nicht aufgeteilter Nebenforderungen (E-65)."
    )
    restschuld: Betragstext
    ueberzahlung: Betragstext
    abschnitte: list[AbschnittAusgabe]


class FristAusgabe(BaseModel):
    name: str
    norm: str
    ausloeser: Ereignistyp
    ende: date
    art: Fristart
    warnstufen: list[date]
    hinweis: str | None


class VerjaehrungAusgabe(BaseModel):
    gegenstand: str
    bestandteil: str
    fall: Verjaehrungsfall
    norm: str
    beginn: date | None
    ende: date | None
    hemmungstage: int
    neubeginn: date | None
    warnstufen: list[date]
    ampel: Ampel | None = Field(
        description=(
            "Ampel zum Stichtag nach denselben Regeln wie die Fristen im Dashboard (Kap. 5.4, "
            "Kap. 10); ohne Ende keine"
        )
    )
    tage_bis: int | None = Field(
        description="Tage vom Stichtag bis zum Ende; 0 am letzten Tag, danach negativ"
    )
    fehlt: Fehlend | None = Field(
        default=None,
        description="Was fehlt, damit die Verjährung berechnet wird: aufteilung (erst nach "
        "Aufteilung der Nebenforderung), faelligkeit oder entstehung (E-65); sonst null.",
    )
    hinweise: list[str]


class AufgabeAusgabe(BaseModel):
    typ: Aufgabentyp
    norm: str
    faellig_ab: date | None
    erledigt_am: date | None
    information: bool


class BestreitenAusgabe(BaseModel):
    """Das Bestreiten, das das Merkmal ``bestritten`` setzt; Angabe, keine Rechengröße (E-57)."""

    seit: date
    umfang: Bestreitensumfang | None = Field(
        description="null bei einem Bestreiten ohne Angabe des Umfangs aus der Zeit vor M9b."
    )
    betrag: Betragstext | None


class VergleichsangebotAusgabe(BaseModel):
    """Das Angebot, das das Merkmal ``vergleich_offen`` setzt (Kap. 6, E-58)."""

    seit: date
    von: Vergleichspartei
    betrag: Betragstext
    gueltig_bis: date | None


class VergleichAusgabe(BaseModel):
    """Die Vereinbarung, die das Merkmal ``vergleich_vereinbart`` setzt (Kap. 6, E-58)."""

    seit: date
    betrag: Betragstext
    zahlbar_bis: date
    rate: Betragstext | None
    rest_erlassen: bool = Field(
        description="Die Zahlungen seit der Vereinbarung erreichen den Vergleichsbetrag, und es "
        "ist noch etwas offen: Das Programm schlägt vor, den Rest zu erlassen (E-58). Erfasst "
        "wird der Erlass nur ausdrücklich."
    )


class StatusAusgabe(BaseModel):
    status: Status
    merkmale: list[Merkmal]
    bestreiten: BestreitenAusgabe | None = Field(
        description="Umfang und Betrag am Merkmal bestritten (Kap. 6, E-57); null ohne das Merkmal."
    )
    vergleichsangebot: VergleichsangebotAusgabe | None = Field(
        description="Das Angebot am Merkmal vergleich_offen (Kap. 6, E-58); null ohne das Merkmal."
    )
    vergleich: VergleichAusgabe | None = Field(
        description="Die Vereinbarung am Merkmal vergleich_vereinbart (Kap. 6, E-58); null ohne "
        "das Merkmal."
    )
    aufgaben: list[AufgabeAusgabe]
    ausgeglichen_am: date | None
    hinweise: list[str]
    warnungen: list[str]


class TrefferAusgabe(BaseModel):
    akte_id: uuid.UUID
    gruende: list[Grund]


class VorschlagAusgabe(BaseModel):
    """Zuordnungsvorschlag für eine offene Importzeile (Kap. 8, Schritt 4).

    ``vorgeschlagene_akte_id`` fehlt, wenn manuell zuzuordnen ist (Kap. 5.3).
    """

    zeile_id: uuid.UUID
    vorgeschlagene_akte_id: uuid.UUID | None
    treffer: list[TrefferAusgabe]


class Bestaetigt(BaseModel):
    ereignisse: list[uuid.UUID]


class LoeschungAusgabe(BaseModel):
    """Ob die Akte endgültig löschbar ist und was mit ihr verschwände (E-45).

    Nur eine Akte ohne Buchungen ist löschbar; eine mit Buchungen wird geschlossen.
    """

    moeglich: bool
    ereignisse: int
    dokumente: int
    wiedervorlagen: int
    glaeubiger: bool = Field(
        description="Der Gläubiger verschwindet mit, weil keine andere Akte ihn nutzt."
    )


class IrrtuemlichAusgabe(BaseModel):
    """Als irrtümlich angelegt schließen (E-46): Stand und Rückfrage.

    ``stornos`` nennt die Rückfrage: so viele Buchungen werden storniert. ``grund`` sagt,
    warum es nicht geht.
    """

    geschlossen: bool
    moeglich: bool
    stornos: int
    grund: str | None


class FehlendeAngabeAusgabe(BaseModel):
    """Eine Angabe, die einer mit Stand übernommenen Akte fehlt (E-65)."""

    angabe: Fehlangabe
    bestandteil: str | None = Field(description="Kennung des Bestandteils, dem sie fehlt.")
    titel_id: uuid.UUID | None = Field(description="Titel, dem sie fehlt.")
    ereignis_id: uuid.UUID | None = Field(description="Ereignis, dem sie fehlt.")


class BestandteilBerichtigung(_Eingabe):
    """Angaben eines falsch erfassten Bestandteils ersetzen; Art und Zinsregeln bleiben."""

    kennung: str = Field(min_length=1, description="Kennung des Bestandteils.")
    betrag: Betragstext
    entstanden_am: date | None
    faellig_am: date | None
    kenntnis_am: date | None


class BestandteilStorno(_Eingabe):
    kennung: str = Field(min_length=1, description="Kennung des Bestandteils.")


class AufteilungEingabe(_Eingabe):
    """Nicht aufgeteilte Nebenforderung in Kosten und Zinsen aufteilen (E-65).

    Die Teile ergeben zusammen den Betrag der Nebenforderung; jeder Teil ist ein neuer
    Bestandteil der Art ``zinsen`` oder ``kosten_*``.
    """

    kennung: str = Field(min_length=1, description="Kennung der Nebenforderung.")
    teile: list[BestandteilEingabe] = Field(min_length=1)


class AkteDetail(BaseModel):
    """Eine Akte mit allem, was zum Stichtag aus ihren Eingaben folgt.

    Ein Teil, der sich nicht berechnen lässt (etwa ohne Bundesland oder Stammdaten), fehlt;
    der Grund steht in ``hinweise``.
    """

    id: uuid.UUID
    stichtag: date
    glaeubiger_id: uuid.UUID
    glaeubiger_name: str
    aktenzeichen: list[AktenzeichenAusgabe] = Field(
        description="Alle Aktenzeichen der Akte in der Reihenfolge der Erfassung (E-59)."
    )
    vertreter: VertreterAusgabe | None = Field(
        description="Vertreter der Akte am Stichtag; null heißt, der Gläubiger schreibt selbst."
    )
    titel: list[TitelAusgabe] = Field(
        description="Alle Titel der Akte in der Reihenfolge der Erfassung (E-59)."
    )
    eroeffnet_am: date = Field(description="Tag der Eröffnung (Kap. 4.3, E-63).")
    verbraucherdarlehen: bool
    oeffentlich_rechtlich: bool = Field(description="Öffentlich-rechtliche Forderung (E-59).")
    sprachmodell_andere: bool = Field(
        description="Andere dürfen die Akte mit einem Sprachmodell besprechen (E-66)."
    )
    parameter: Parameter
    bestandteile: list[BestandteilAusgabe]
    ereignisse: list[EreignisAusgabe]
    berechnung: Berechnung | None
    fristen: list[FristAusgabe] | None
    verjaehrung: list[VerjaehrungAusgabe] | None
    verjaehrung_ohne_behauptete_titel: list[VerjaehrungAusgabe] | None = Field(
        description=(
            "Zweite Variante der Verjährung, wenn ein Ereignis auf einen nur behaupteten Titel"
            " verweist: so, als gäbe es ihn und die auf ihn verweisenden Ereignisse nicht."
            " Beide Varianten sind ungeklärt, bis der Titel vorliegt (Kap. 5.5, P-28). null,"
            " wenn es keine zweite Variante gibt."
        )
    )
    verjaehrung_pflichthinweis: str
    hinweis_oeffentlich_rechtlich: str | None = Field(
        description=(
            "Hinweis statt Fristen und Verjährung bei einer öffentlich-rechtlichen Forderung"
            " (Kap. 5.4, 5.5, P-26); dann sind ``fristen`` und ``verjaehrung`` null. Sonst null."
        )
    )
    status: StatusAusgabe | None
    fehlende_angaben: list[FehlendeAngabeAusgabe] | None = Field(
        default=None,
        description="Was der mit Stand übernommenen Akte fehlt, solange sie das Zeichen „Stand "
        "übernommen“ trägt (Kap. 6, E-65); sonst null.",
    )
    hinweise: list[str]
    loeschung: LoeschungAusgabe
    irrtuemlich: IrrtuemlichAusgabe
    stufe: Stufe = Field(description="Was der angemeldete Benutzer an der Akte darf (E-54).")


class KopfWiedervorlagen(BaseModel):
    """Offene Wiedervorlagen der Akte für den Kopf der Aktenseite, ohne Notiz (E-57)."""

    offen: int = Field(description="Anzahl der offenen Wiedervorlagen.")
    ueberfaellig: int = Field(description="Davon heute überfällig.")
    erste_betreff: str | None = Field(
        description="Betreff der offenen Wiedervorlage, die zuerst fällig ist oder war: bei "
        "überfälligen die älteste. null ohne offene Wiedervorlage."
    )
    erste_faellig_am: date | None
    erste_stand: Wiedervorlagestand | None


class KopfVerjaehrung(BaseModel):
    """Verjährung in einer Angabe für den Kopf der Aktenseite (Kap. 5.5).

    Die Angabe fasst ``verjaehrung`` (und bei einem behaupteten Titel auch
    ``verjaehrung_ohne_behauptete_titel``) zusammen und rechnet nichts Neues.
    """

    stand: Literal["berechnet", "ungeklaert", "fehlt", "nicht_berechnet", "keine"] = Field(
        description=(
            "``berechnet``: mindestens ein Ende steht fest; ``ungeklaert``: ebenso, aber ein Titel"
            " ist nur behauptet, das Ende ist das frühere beider Varianten; ``fehlt``: kein Ende,"
            " weil Angaben fehlen; ``nicht_berechnet``: keine Verjährung berechnet (öffentlich-"
            "rechtlich, ohne Bundesland oder Stammdaten, siehe ``hinweise``); ``keine``: nichts"
            " zu berechnen."
        )
    )
    ende: date | None = Field(description="Das früheste Ende aller Gegenstände.")
    ampel: Ampel | None
    tage_bis: int | None
    art: Bestandteilart | None = Field(description="Art des Bestandteils mit dem frühesten Ende.")
    fehlt: Fehlend | None = Field(
        description="Was einem Gegenstand ohne Ende fehlt; der erste solche Gegenstand."
    )
    fehlt_art: Bestandteilart | None = Field(description="Art des Bestandteils, dem es fehlt.")
    oeffentlich_rechtlich: bool = Field(
        description="Nicht berechnet, weil die Forderung öffentlich-rechtlich ist (Kap. 5.5)."
    )


class Aktenkopf(BaseModel):
    """Kurzangaben im Kopf der Aktenseite und Zahlen an ihren Reitern.

    Die Oberfläche rechnet nichts; sie zeigt diese Angaben nur an.
    """

    wiedervorlagen: KopfWiedervorlagen
    verjaehrung: KopfVerjaehrung
    fehlende_angaben: int | None = Field(
        description="Anzahl der fehlenden Angaben einer mit Stand übernommenen Akte (E-65); "
        "null, wenn sie nicht mit Stand übernommen ist oder schon als vollständig markiert."
    )
    verlauf: int = Field(description="Anzahl der Einträge im Verlauf: alle Ereignisse der Akte.")
    dokumente: int = Field(description="Anzahl der Dokumente der Akte.")


class AkteSeite(AkteDetail):
    """Eine Akte wie ``AkteDetail``, dazu der Kopf der Aktenseite (nur in der Web-API)."""

    kopf: Aktenkopf


# --- Freigaben (Kap. 11.1, Rechte; E-54) ------------------------------------------------------


class FreigabeAusgabe(BaseModel):
    benutzer_id: uuid.UUID
    anmeldename: str
    stufe: Literal["lesen", "bearbeiten"]


class FreigabeEingabe(BaseModel):
    model_config = ConfigDict(extra="forbid")

    stufe: Literal["lesen", "bearbeiten"]


class UebertragungEingabe(BaseModel):
    """Neuer Eigentümer und die eigene Stufe danach: keine, lesen oder bearbeiten."""

    model_config = ConfigDict(extra="forbid")

    an: uuid.UUID
    eigene_stufe: Literal["keine", "lesen", "bearbeiten"]


class AktenEntfernterAusgabe(BaseModel):
    """Eine entfernte Person und wie viele Akten ihr noch gehören (P-23)."""

    benutzer_id: uuid.UUID
    anmeldename: str
    anzahl: int


class UebertragungEntfernterEingabe(BaseModel):
    """Aktiver Benutzer, der die Akten einer entfernten Person bekommt."""

    model_config = ConfigDict(extra="forbid")

    an: uuid.UUID


class UebertragungEntfernterAusgabe(BaseModel):
    anzahl: int
