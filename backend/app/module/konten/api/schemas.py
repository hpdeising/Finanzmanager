# SPDX-License-Identifier: AGPL-3.0-or-later
"""Schemas der Schnittstelle des Moduls Konten (Fachkonzept Kap. 4.5, 8; E-68).

Beträge stehen als Text, nie als JSON-Zahl (CLAUDE.md, Geld); Daten als ``YYYY-MM-DD``. Beträge
eines Kontos stehen in seiner Währung (E-77).
"""

import uuid
from datetime import date, datetime

from pydantic import BaseModel, ConfigDict, Field

from app.kern.geld import EURO
from app.kern.web import Betragstext
from app.kern.web.typen import Dezimaltext
from app.module.konten.auszug.rechnung import Antwort
from app.module.konten.db import (
    GEGENUEBER_LAENGE,
    NAME_LAENGE,
    NOTIZ_LAENGE,
    ZWECK_LAENGE,
    Auszugsformat,
    Herkunft,
    Kategorierichtung,
    Kontotyp,
    Suchfeld,
    Umsatzstand,
)
from app.module.konten.entwicklung import Fondszeitraum
from app.module.konten.umsaetze import SEITE, ZAEHLT
from app.module.konten.verknuepfung import Zugehoerigkeit

_NICHT_LESBAR = "Ein Text lässt sich nicht öffnen; er ist dann null."
_BETRAG = "Eingang positiv, Ausgang negativ."


class EurobetragAusgabe(BaseModel):
    """Umgerechneter Betrag mit dem Kurs dahinter (Kap. 5.9)."""

    betrag: Betragstext
    kurs: Dezimaltext = Field(description="Einheiten der Währung je Euro.")
    tag: date = Field(description="Tag des Kurses; er kann vor dem Stichtag liegen.")
    eigener: bool = Field(description="Von der Person eingetragen, nicht von der EZB.")


class FremdbetragAusgabe(BaseModel):
    """Was in einer Summe in Euro fehlt, weil es keinen Wechselkurs gibt."""

    waehrung: str
    betrag: Betragstext


class BankkontoEingabe(BaseModel):
    """Alle Angaben eines Kontos. Name, Bank und IBAN werden mit dem DEK verschlüsselt."""

    model_config = ConfigDict(extra="forbid")

    art: Kontotyp
    waehrung: str = Field(
        default=EURO, max_length=10, description="Nach ISO 4217. Nach dem Anlegen steht sie fest."
    )
    name: str = Field(min_length=1, max_length=NAME_LAENGE)
    bank: str | None = Field(default=None, max_length=NAME_LAENGE)
    iban: str | None = Field(default=None, max_length=50)
    bekannter_stand: Betragstext | None = Field(
        default=None,
        description=(
            "Stand am Ende des Tages ``bekannt_am``; ein offener Betrag ist negativ. Ohne beide"
            " beginnt das Konto mit null vor dem ersten Umsatz."
        ),
    )
    bekannt_am: date | None = None
    sichtbar: bool = Field(
        default=False, description="Für alle im Haushalt sichtbar; ändern darf nur der Eigentümer."
    )
    geschlossen_am: date | None = None
    hauptkonto_id: uuid.UUID | None = Field(
        default=None, description="Macht es zum Unterkonto; bei einem Topf das Konto darüber."
    )
    topf: bool = Field(
        default=False, description="Die Bank zählt sein Geld im Stand des Kontos darüber mit."
    )


class GruppensummeAusgabe(BaseModel):
    """Stand eines Kontos mit allem, was darunter steht."""

    betrag: Betragstext
    waehrung: str
    umgerechnet: bool
    unvollstaendig: bool = Field(description="Für mindestens eines fehlt der Wechselkurs.")
    ohne_stand: int = Field(
        description="So viele Konten zählen nicht mit, weil ihr Stand noch nicht bekannt ist."
    )


class FlussAusgabe(BaseModel):
    """Was in einer Währung auf ein eigenes Konto ging und von ihm kam, beide positiv."""

    waehrung: str
    hinein: Betragstext
    heraus: Betragstext


class BankkontoAusgabe(BaseModel):
    id: uuid.UUID
    art: Kontotyp
    waehrung: str
    name: str | None
    bank: str | None
    iban: str | None
    nicht_lesbar: bool = Field(description=_NICHT_LESBAR)
    bekannter_stand: Betragstext | None = Field(
        description="Stand am Ende des Tages ``bekannt_am``; null, wenn die Person keinen angab."
    )
    bekannt_am: date | None
    bekannt_offen: bool = Field(
        description="An diesem Tag konnten nach der Angabe noch Umsätze folgen."
    )
    anfangsbestand: Betragstext = Field(description="Berechnet, am Anfang von ``anfang_am``.")
    anfang_am: date
    sichtbar: bool
    geschlossen_am: date | None
    eigen: bool = Field(description="Das Konto gehört der Person; nur dann darf sie es ändern.")
    stand: Betragstext = Field(description="Stand heute; ein offener Betrag ist negativ.")
    umrechnung: EurobetragAusgabe | None = Field(
        description="Stand in Euro; null bei einem Konto in Euro und ohne Wechselkurs."
    )
    moegliche_dubletten: int = Field(description="Umsätze, die noch nicht mitzählen.")
    letzter_umsatz_am: date | None
    hauptkonto_id: uuid.UUID | None
    topf: bool
    stand_mit_toepfen: Betragstext | None = Field(
        description=(
            "Kontostand der Bank bei einem Konto mit Töpfen; ``stand`` ist dann, was zu keinem"
            " gehört."
        )
    )
    umrechnung_mit_toepfen: EurobetragAusgabe | None = Field(
        description="``stand_mit_toepfen`` in Euro; null wie bei ``umrechnung``."
    )
    stand_unklar: bool = Field(
        description=(
            "Dem Topf fehlen Entnahmen; ``stand`` ist nur, was seine Umsätze ergeben. Summen"
            " rechnen weiter damit."
        )
    )
    summe: GruppensummeAusgabe | None = Field(
        description="Nur an einem Konto, unter dem andere stehen."
    )
    stand_fehlt: bool = Field(
        description="Stand noch nicht bekannt: Es kam bisher nur als Gegenseite vor."
    )
    umschichtungen: list[FlussAusgabe] = Field(
        description="Was dann hinein- und herausging; nur beim eigenen Konto."
    )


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
    im_stand_enthalten: bool | None = Field(
        default=None,
        description=(
            "Nur am Tag des bekannten Stands nötig, wenn an ihm noch Umsätze folgen konnten: War"
            " dieser Umsatz im Stand schon enthalten?"
        ),
    )


class UmsatzNotiz(BaseModel):
    model_config = ConfigDict(extra="forbid")

    notiz: str | None = Field(max_length=NOTIZ_LAENGE)


class Dublettenentscheidung(BaseModel):
    model_config = ConfigDict(extra="forbid")

    ist_dublette: bool


class Dublettenbestaetigung(BaseModel):
    model_config = ConfigDict(extra="forbid")

    anzahl: int = Field(ge=1, description="Zahl, die die Person gesehen und bestätigt hat.")


class UmsatzteilAusgabe(BaseModel):
    kategorie_id: uuid.UUID
    name: str | None
    betrag: Betragstext = Field(description="Mit dem Vorzeichen des Umsatzes.")


class KategorievorschlagAusgabe(BaseModel):
    kategorie_id: uuid.UUID | None = Field(description="Null heißt Umschichtung.")
    name: str | None


class Umsatzsuche(BaseModel):
    """Filter der Umsatzliste; im Körper, weil Suchtexte nicht in Protokolle gehören."""

    model_config = ConfigDict(extra="forbid")

    konto_id: uuid.UUID | None = None
    import_id: uuid.UUID | None = None
    von: date | None = None
    bis: date | None = None
    suche: str | None = Field(default=None, max_length=200)
    staende: list[Umsatzstand] = Field(default=list(ZAEHLT), description="Vorgabe: was zählt.")
    kategorie_id: uuid.UUID | None = None
    ohne_kategorie: bool = False
    zugehoerigkeit: Zugehoerigkeit | None = None
    seite: int = Field(default=1, ge=1)


class VerknuepftAusgabe(BaseModel):
    quelle: str
    quelle_name: str
    ziel: str | None = Field(description="Fehlt, wenn die Person das Ziel nicht sieht.")
    storniert: bool = Field(description="Im anderen Modul gibt es die Buchung nicht mehr.")


class UmtauschAusgabe(BaseModel):
    abgang: Betragstext = Field(description="Negativ, samt Gebühr.")
    abgang_waehrung: str
    zugang: Betragstext
    zugang_waehrung: str
    gebuehr: Betragstext | None = Field(description="Positiv, in der Währung des Abgangs.")
    gebuehr_kategorie: str | None


class ZuordnungAusgabe(BaseModel):
    art: Zugehoerigkeit
    verknuepft: list[VerknuepftAusgabe]
    euro_betrag: Betragstext | None = Field(
        description="Betrag laut Abrechnung, positiv; nur an einem Umsatz in fremder Währung."
    )
    gegenumsatz_id: uuid.UUID | None
    gegenkonto_id: uuid.UUID | None
    ist_umtausch: bool = Field(description="Umbuchung zwischen zwei Währungen.")
    umtausch: UmtauschAusgabe | None = Field(
        description="Beide Seiten; nur, wenn die Person beide Konten sieht."
    )
    wieder_umschichtung: bool = Field(
        description="Gelöst wird eine Seite dieser Umbuchung wieder Umschichtung mit Ziel."
    )


class GleicherUmsatz(BaseModel):
    """Umsatz, dem eine mögliche oder bestätigte Dublette gleicht."""

    id: uuid.UUID
    buchungstag: date
    gegenueber: str | None
    verwendungszweck: str | None
    herkunft: Herkunft
    stand: Umsatzstand
    selbe_datei: bool


class UmsatzAusgabe(BaseModel):
    id: uuid.UUID
    bankkonto_id: uuid.UUID
    buchungstag: date
    valuta: date | None
    betrag: Betragstext = Field(description=_BETRAG)
    waehrung: str
    umrechnung: EurobetragAusgabe | None = Field(
        description="Zum Kurs des Buchungstags; null bei einem Konto in Euro und ohne Kurs."
    )
    gegenueber: str | None
    gegen_iban: str | None
    verwendungszweck: str | None
    notiz: str | None
    nicht_lesbar: bool = Field(description=_NICHT_LESBAR)
    herkunft: Herkunft
    stand: Umsatzstand
    eigen: bool
    kategorien: list[UmsatzteilAusgabe]
    vorschlag: KategorievorschlagAusgabe | None = Field(
        description="Kategorie nach den Regeln der Person; nur ohne eigene Kategorie."
    )
    zuordnung: ZuordnungAusgabe | None = Field(
        description=(
            "Zahlung in einem anderen Modul, Umbuchung oder Umschichtung; sonst Einnahme oder"
            " Ausgabe."
        )
    )
    gleicht: GleicherUmsatz | None = Field(description="Nur an Dubletten.")
    begonnen_am: date | None = Field(description="Laut Vorlage; die Bank hat später gebucht.")
    gebuehr: Betragstext | None = Field(description="Laut Vorlage; im Betrag enthalten.")
    vor_gebuehr: Betragstext | None = Field(
        description="Betrag vor Abzug der Gebühr, beim Geldmarktfonds der Bruttozins."
    )


class ZinsmonatAusgabe(BaseModel):
    """Tägliche Zinsen eines Geldmarktfonds in einem Monat; die Liste zeigt sie als eine Zeile."""

    umsatz_ids: list[uuid.UUID] = Field(description="Stehen in ``umsaetze`` hintereinander.")
    betrag: Betragstext = Field(description="Nach Abzug der Gebühren.")
    gebuehren: Betragstext = Field(description="Positiv; im Betrag enthalten.")


class EntwicklungEingabe(BaseModel):
    model_config = ConfigDict(extra="forbid")

    zeitraum: Fondszeitraum


class EntwicklungAusgabe(BaseModel):
    """Entwicklung eines Geldmarktfonds in seiner Währung (Kap. 5.11, E-84)."""

    model_config = ConfigDict(from_attributes=True)

    von: date
    bis: date
    waehrung: str
    bestand: Betragstext = Field(description="Zu Beginn des ersten Tages.")
    eingezahlt: Betragstext
    ausgezahlt: Betragstext = Field(description="Positiv.")
    zinsen: Betragstext = Field(description="Vor Abzug der Gebühren.")
    gebuehren: Betragstext = Field(description="Positiv.")
    stand: Betragstext
    wechselkurs: Betragstext | None = Field(
        description="In Euro; null bei einem Konto in Euro und wenn ein Kurs fehlt."
    )
    kurs_fehlt_am: date | None = Field(description="Der erste Tag ohne nötigen Kurs.")


class OhneKursAusgabe(BaseModel):
    waehrung: str
    eingaenge: Betragstext
    ausgaenge: Betragstext = Field(description="Negativ.")


class UmsatzlisteAusgabe(BaseModel):
    """Eine Seite der Umsätze. Die Summen gelten für alle gebuchten Umsätze der Auswahl, bei einem
    gewählten Konto in dessen Währung, sonst in Euro."""

    umsaetze: list[UmsatzAusgabe]
    zinsmonate: list[ZinsmonatAusgabe]
    anzahl: int
    eintraege: int = Field(
        description="Zeilen aller Seiten; die Zinsen eines Monats sind eine (E-84)."
    )
    je_seite: int
    waehrung: str = Field(description="Währung der Summen.")
    eingaenge: Betragstext
    ausgaenge: Betragstext = Field(description="Negativ.")
    umgerechnet: bool = Field(description="In den Summen stecken umgerechnete Beträge.")
    ohne_kurs: list[OhneKursAusgabe] = Field(description="Was in den Summen fehlt.")


class KontoimportAusgabe(BaseModel):
    """Ein Import in ein eigenes Konto mit dem Vergleich des Schlusssaldos (Kap. 8)."""

    id: uuid.UUID
    angelegt_am: datetime
    format: Auszugsformat
    zeilen: int
    von: date
    bis: date
    gebucht: int
    moegliche_dubletten: int
    aus_frueherem_import: int = Field(
        description="Davon solche, die sich zusammen als doppelt bestätigen lassen."
    )
    storniert: int
    schlusssaldo: Betragstext | None = Field(description="Laut Datei; ein Soll ist negativ.")
    schlusssaldo_am: date | None
    berechnet: Betragstext | None = Field(
        description="Berechneter Stand am Tag des Schlusssaldos; null, wenn es keinen gibt."
    )
    weitere_konten: int = Field(
        description="In so viele andere Konten ging dieselbe Datei; zurück geht nur alles."
    )


class LagebildAusgabe(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    anfang_am: date
    anfangsbestand: Betragstext
    stand_heute: Betragstext


class TagesfrageAusgabe(BaseModel):
    """Neue Umsätze am Tag des bekannten Stands (Kap. 5.8). Ohne Antwort gelten sie in der
    Vorschau als enthalten."""

    model_config = ConfigDict(from_attributes=True)

    tag: date
    umsaetze: int
    enthalten: int
    antwort: Antwort


class AbweichungAusgabe(BaseModel):
    """Erster Tag, an dem ein Saldo der Datei nicht zum berechneten Stand passt."""

    model_config = ConfigDict(from_attributes=True)

    tag: date
    laut_datei: Betragstext
    berechnet: Betragstext
    differenz: Betragstext = Field(description="Laut Datei minus berechnet.")


# --- Kategorien, Regeln, Monatsübersicht ------------------------------------------------------


class UmsatzteilEingabe(BaseModel):
    model_config = ConfigDict(extra="forbid")

    kategorie_id: uuid.UUID
    betrag: Betragstext = Field(description="Mit dem Vorzeichen des Umsatzes.")


class UmsatzKategorien(BaseModel):
    """Alle Kategorien eines Umsatzes; zusammen ergeben sie seinen Betrag. Leer entfernt sie."""

    model_config = ConfigDict(extra="forbid")

    teile: list[UmsatzteilEingabe] = Field(max_length=50)


class GemeinsameKategorie(BaseModel):
    """Dieselbe Kategorie für mehrere Umsätze; ohne ``kategorie_id`` verlieren sie ihre."""

    model_config = ConfigDict(extra="forbid")

    umsatz_ids: list[uuid.UUID] = Field(min_length=1, max_length=SEITE)
    kategorie_id: uuid.UUID | None


class UmsatzAuswahl(BaseModel):
    model_config = ConfigDict(extra="forbid")

    umsatz_ids: list[uuid.UUID] = Field(min_length=1, max_length=SEITE)


class KategorieEingabe(BaseModel):
    model_config = ConfigDict(extra="forbid")

    name: str = Field(min_length=1, max_length=NAME_LAENGE)
    richtung: Kategorierichtung


class KategorieAenderung(BaseModel):
    model_config = ConfigDict(extra="forbid")

    name: str = Field(min_length=1, max_length=NAME_LAENGE)
    ausgeblendet: bool


class KategorieAusgabe(BaseModel):
    id: uuid.UUID
    name: str | None
    nicht_lesbar: bool
    richtung: Kategorierichtung
    ausgeblendet: bool
    benutzt: bool = Field(description="Steht an Umsätzen; löschen geht dann nicht.")


class RegelEingabe(BaseModel):
    """Regel „Gegenüber oder Zweck enthält …“, ohne Groß- und Kleinschreibung."""

    model_config = ConfigDict(extra="forbid")

    kategorie_id: uuid.UUID | None = Field(description="Null heißt Umschichtung.")
    suchtext: str = Field(min_length=1, max_length=NAME_LAENGE)
    sucht_in: Suchfeld = Suchfeld.BEIDES


class RegelAusgabe(BaseModel):
    id: uuid.UUID
    kategorie_id: uuid.UUID | None = Field(description="Null heißt Umschichtung.")
    suchtext: str | None
    nicht_lesbar: bool
    sucht_in: Suchfeld
    reihenfolge: int
    treffer: int = Field(description="Umsätze ohne Kategorie, für die sie jetzt gälte.")


class RegelReihenfolge(BaseModel):
    model_config = ConfigDict(extra="forbid")

    regel_ids: list[uuid.UUID]


class RegelnAnwenden(BaseModel):
    model_config = ConfigDict(extra="forbid")

    regel_id: uuid.UUID | None = Field(default=None, description="Ohne: alle Regeln.")


class RegelnAngewendet(BaseModel):
    zugeordnet: int


class BudgetEingabe(BaseModel):
    model_config = ConfigDict(extra="forbid")

    ab_monat: date = Field(description="Ein Tag des ersten Monats, für den es gilt.")
    monatsbetrag: Betragstext | None = Field(description="Ohne Betrag endet das Budget.")


class BudgetstandAusgabe(BaseModel):
    betrag: Betragstext
    rest: Betragstext = Field(description="Negativ, wenn mehr ausgegeben ist.")
    gilt_ab: date


class MonatszeileAusgabe(BaseModel):
    """Eine Kategorie; ohne ``kategorie_id`` die Umsätze ohne Kategorie."""

    kategorie_id: uuid.UUID | None
    name: str | None
    richtung: Kategorierichtung
    betrag: Betragstext = Field(description="Positiv, auch bei Ausgaben.")
    vormonat: Betragstext
    budget: BudgetstandAusgabe | None
    umgerechnet: bool
    ohne_kurs: list[FremdbetragAusgabe] = Field(description="Was im Betrag fehlt, positiv.")
    vormonat_unvollstaendig: bool


class HerkunftszeileAusgabe(BaseModel):
    """Umsätze, die zu einem anderen Modul gehören, etwa „Zahlungen auf Akten“."""

    quelle: str
    name: str
    richtung: Kategorierichtung
    betrag: Betragstext = Field(description="Positiv, auch bei Ausgängen.")
    vormonat: Betragstext


class MonatsuebersichtAusgabe(BaseModel):
    """``einnahmen`` und ``ausgaben`` ohne Umbuchungen und ohne ``verknuepft``, alles in Euro."""

    monat: date
    zeilen: list[MonatszeileAusgabe]
    einnahmen: Betragstext
    ausgaben: Betragstext
    einnahmen_vormonat: Betragstext
    ausgaben_vormonat: Betragstext
    umgerechnet: bool
    unvollstaendig: bool = Field(description="In einer Zeile fehlt ein Betrag ohne Wechselkurs.")
    vormonat_unvollstaendig: bool
    verknuepft: list[HerkunftszeileAusgabe]


# --- Zuordnung --------------------------------------------------------------------------------


class GegenumsatzAusgabe(BaseModel):
    umsatz_id: uuid.UUID
    bankkonto_id: uuid.UUID
    buchungstag: date
    betrag: Betragstext = Field(description=_BETRAG)
    waehrung: str
    empfohlen: bool
    passt: bool = Field(
        description="Gleicher Betrag, oder ein Umtausch mit kleiner Abweichung oder ohne Kurs."
    )
    mit_ziel: bool = Field(description="Umschichtung, zu deren Zielkonto der Umsatz gehört.")


class ZahlungsvorschlagAusgabe(BaseModel):
    quelle: str
    quelle_name: str
    ziel: str = Field(description="Kennung des Ziels beim anderen Modul.")
    bezeichnung: str
    gruende: list[str]
    empfohlen: bool
    buchung_id: uuid.UUID | None = Field(
        description="Schon erfasste Zahlung; sie wird nur verknüpft."
    )


class ZielAusgabe(BaseModel):
    kennung: str
    bezeichnung: str


class QuellenzieleAusgabe(BaseModel):
    quelle: str
    quelle_name: str
    ziele: list[ZielAusgabe]


class OffenerVorschlag(BaseModel):
    umsatz: UmsatzAusgabe
    umbuchungen: list[GegenumsatzAusgabe]
    zahlungen: list[ZahlungsvorschlagAusgabe]


class ZuordnungsvorschlaegeAusgabe(BaseModel):
    umbuchungen: list[GegenumsatzAusgabe]
    zahlungen: list[ZahlungsvorschlagAusgabe]
    ziele: list[QuellenzieleAusgabe] = Field(description="Alles, was von Hand wählbar ist.")


class Vorschlagssuche(BaseModel):
    """Bei einem Umsatz in fremder Währung der Betrag laut Abrechnung."""

    model_config = ConfigDict(extra="forbid")

    euro_betrag: Betragstext = Field(description="Positiv.")


class VerknuepfungsteilEingabe(BaseModel):
    model_config = ConfigDict(extra="forbid")

    ziel: str = Field(min_length=1, max_length=100)
    betrag: Betragstext = Field(description="In Euro, positiv; zusammen der Betrag des Umsatzes.")
    buchung_id: uuid.UUID | None = None


class VerknuepfungEingabe(BaseModel):
    """Umsatz Zahlungen eines anderen Moduls zuordnen; ohne ``buchung_id`` entsteht sie dort."""

    model_config = ConfigDict(extra="forbid")

    quelle: str = Field(min_length=1, max_length=100)
    euro_betrag: Betragstext | None = Field(
        default=None,
        description="Betrag laut Abrechnung, positiv; bei einem Umsatz in fremder Währung Pflicht.",
    )
    teile: list[VerknuepfungsteilEingabe] = Field(min_length=1, max_length=50)


class GebuehrEingabe(BaseModel):
    """Gebühr eines Umtauschs in der Währung des Abgangs, in dessen Betrag sie enthalten ist."""

    model_config = ConfigDict(extra="forbid")

    betrag: Betragstext = Field(description="Positiv.")
    kategorie_id: uuid.UUID = Field(description="Eigene Kategorie für Ausgaben.")


class UmbuchungEingabe(BaseModel):
    model_config = ConfigDict(extra="forbid")

    gegenumsatz_id: uuid.UUID
    gebuehr: GebuehrEingabe | None = Field(default=None, description="Nur bei einem Umtausch.")


# --- Wechselkurse -----------------------------------------------------------------------------


class WechselkursabrufEingabe(BaseModel):
    model_config = ConfigDict(extra="forbid")

    von_selbst: bool = Field(
        description="Beim Öffnen: höchstens einmal am Tag je Installation. Sonst auf Knopfdruck."
    )


class WechselkursabrufAusgabe(BaseModel):
    neu: bool = Field(description="Es sind Kurse dazugekommen; Beträge in Euro neu lesen.")
    meldung: str | None = Field(description="Warum das Laden nicht gelang.")
