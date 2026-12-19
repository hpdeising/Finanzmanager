// SPDX-License-Identifier: AGPL-3.0-or-later
// Anzeigenamen der Fachbegriffe. Die Typen erzwingen einen Namen für jeden Wert der
// Schnittstelle; ein neuer Wert im Backend fällt so schon bei der Typprüfung auf.
import type { Schemas } from "../../kern/api/client";

export const STATUS: Record<Schemas["Status"], string> = {
  offen: "Offen",
  mahnverfahren: "Mahnverfahren",
  tituliert: "Tituliert",
  nachwirkung: "Nachwirkung",
  ausgeglichen: "Ausgeglichen",
  geschlossen: "Geschlossen",
};

export const MERKMAL: Record<Schemas["Merkmal"], string> = {
  ratenplan_aktiv: "Ratenplan aktiv",
  vollstreckung_aktiv: "Vollstreckung aktiv",
  bestritten: "Bestritten",
  schuldnerverzeichnis_eingetragen: "Im Schuldnerverzeichnis eingetragen",
  verjaehrung_eingewandt: "Verjährung eingewandt",
  ruhend: "Ruht",
  vergleich_offen: "Vergleich angeboten",
  vergleich_vereinbart: "Vergleich vereinbart",
  // Vorschlag (E-65), vom Maintainer noch nicht freigegeben.
  stand_uebernommen: "Stand übernommen",
};

// Art einer Buchung der Festschreibung (Kap. 5.2 Schritt 7). Vorschlag, vom Maintainer noch
// nicht freigegeben.
type Festschreibungsart = Schemas["FestschreibungsbuchungAusgabe"]["art"];
export const FESTSCHREIBUNGSART: Record<Festschreibungsart, string> = {
  zinslauf: "Zinsen",
  anrechnung: "Anrechnung",
  erlass: "Erlass",
};

// Wer einen Vergleich anbietet (E-58).
export const VERGLEICHSPARTEI: Record<Schemas["Vergleichspartei"], string> = {
  glaeubiger: "Gläubiger",
  schuldner: "Schuldner",
};

// Umfang eines Bestreitens (E-57).
export const BESTREITENSUMFANG: Record<Schemas["Bestreitensumfang"], string> = {
  ganz: "ganz bestritten",
  teilweise: "teilweise bestritten",
};

export const BESTANDTEILART: Record<Schemas["Bestandteilart"], string> = {
  hauptforderung: "Hauptforderung",
  zinsen: "Zinsen (fester Betrag)",
  kosten_vorgerichtlich: "Vorgerichtliche Kosten",
  kosten_verfahren: "Verfahrenskosten",
  kosten_vollstreckung: "Vollstreckungskosten",
  nebenforderung_unaufgeteilt: "Nebenforderung, noch nicht aufgeteilt",
};

export const ZINSREGELTYP: Record<Schemas["Zinsregeltyp"], string> = {
  gesetzlich_288_1: "Basiszinssatz + 5 Prozentpunkte (§ 288 Abs. 1 S. 2 BGB)",
  gesetzlich_288_2: "Basiszinssatz + 9 Prozentpunkte (§ 288 Abs. 2 BGB)",
  kostenfestsetzung: "Kostenfestsetzung: Basiszinssatz + 5 Prozentpunkte (§ 104 Abs. 1 S. 2 ZPO)",
  basiszins_plus: "Basiszinssatz + Aufschlag laut Titel oder Vertrag",
  fest: "Fester Jahreszins laut Titel oder Vertrag",
  keine: "Keine Zinsen (Pause)",
};

export const EREIGNISTYP: Record<Schemas["Ereignistyp"], string> = {
  zustellung_mahnbescheid: "Mahnbescheid zugestellt",
  zustellung_vollstreckungsbescheid: "Vollstreckungsbescheid zugestellt",
  zustellung_urteil: "Urteil zugestellt",
  rechtskraft: "Rechtskraft",
  errichtung_titel: "Titel errichtet (Vergleich, Urkunde)",
  eintragungsanordnung: "Eintragungsanordnung (Schuldnerverzeichnis)",
  zahlung: "Zahlung",
  vollstreckungsantrag: "Vollstreckungsantrag",
  vollstreckungshandlung: "Vollstreckungshandlung",
  anerkenntnis: "Anerkenntnis",
  glaeubigerwechsel: "Gläubigerwechsel",
  anrechnung_abgelehnt: "Anrechnung abgelehnt",
  ausgleich: "Ausgleich",
  quittung_erhalten: "Quittung erhalten",
  titel_erhalten: "Titel erhalten",
  loeschung_schuldnerverzeichnis: "Löschung im Schuldnerverzeichnis",
  erledigt_gemeldet_auskunftei: "Erledigung bei Auskunftei gemeldet",
  verjaehrung_eingewandt: "Verjährung eingewandt",
  einspruch: "Einspruch",
  mahnverfahren_ohne_titel_beendet: "Mahnverfahren ohne Titel beendet",
  letzte_verfahrenshandlung: "Letzte Verfahrenshandlung",
  verzug_eingetreten: "Verzug eingetreten",
  zustellung_kostenfestsetzungsbeschluss: "Kostenfestsetzungsbeschluss zugestellt",
  akte_geschlossen: "Akte geschlossen",
  ratenplan_vereinbart: "Ratenplan vereinbart",
  ratenplan_beendet: "Ratenplan beendet",
  vollstreckungsmassnahme_begonnen: "Vollstreckungsmaßnahme begonnen",
  vollstreckungsmassnahme_aufgehoben: "Vollstreckungsmaßnahme aufgehoben",
  forderung_bestritten: "Forderung bestritten",
  bestreiten_beendet: "Bestreiten beendet",
  sofortige_beschwerde: "Sofortige Beschwerde (gegen Kostenfestsetzung)",
  erinnerung: "Erinnerung (gegen Kostenfestsetzung)",
  akte_irrtuemlich: "Als irrtümlich angelegt geschlossen",
  vertreterwechsel: "Vertreterwechsel",
  schriftverkehr: "Schriftverkehr",
  akte_ruht: "Akte ruht",
  akte_wieder_aufgenommen: "Akte wieder aufgenommen",
  vergleich_angeboten: "Vergleich angeboten",
  vergleich_vereinbart: "Vergleich vereinbart",
  vergleich_gescheitert: "Vergleich gescheitert",
  erlass: "Erlass",
  // Vorschläge (E-65), vom Maintainer noch nicht freigegeben.
  stand_uebernommen: "Stand übernommen",
  als_vollstaendig_markiert: "Als vollständig markiert",
  erledigt_uebernommen: "Als erledigt übernommen",
  nebenforderung_aufgeteilt: "Nebenforderung aufgeteilt",
};

// Was einer mit Stand übernommenen Akte fehlt (E-65). Vorschläge, noch nicht freigegeben.
export const FEHLANGABE: Record<Schemas["Fehlangabe"], string> = {
  aufteilung: "Aufteilung der Nebenforderung in Kosten und Zinsen",
  zinsregel: "Zinsregel der Hauptforderung",
  entstehung: "Tag der Entstehung",
  faelligkeit: "Tag der Fälligkeit",
  titel_stelle: "Stelle des Titels",
  titel_aktenzeichen: "Aktenzeichen des Titels",
  zustellung: "Datum der Zustellung",
};

// Was der Verjährung fehlt (E-65). Vorschläge, noch nicht freigegeben.
export const FEHLEND: Record<Schemas["Fehlend"], string> = {
  aufteilung: "erst nach Aufteilung",
  faelligkeit: "Datum fehlt: Fälligkeit",
  entstehung: "Datum fehlt: Entstehung",
};

// Umfang eines Erlasses (E-58).
export const ERLASSUMFANG: Record<Schemas["Erlassumfang"], string> = {
  rest: "der ganze Rest",
  betrag: "ein Betrag",
};

// Richtungen des Schriftverkehrs (E-57).
export const SCHRIFTRICHTUNG: Record<Schemas["Schriftrichtung"], string> = {
  eingehend: "Eingehend",
  ausgehend: "Ausgehend",
  intern: "Intern (eigener Vermerk)",
};

// Arten der Vertreter (E-59).
export const VERTRETERART: Record<Schemas["Vertreterart"], string> = {
  inkasso: "Inkassounternehmen",
  rechtsanwalt: "Rechtsanwalt",
  sonstige: "Sonstige",
};

// Stellen, die ein Aktenzeichen
// vergeben (E-59).
export const STELLE: Record<Schemas["Stelle"], string> = {
  glaeubiger: "Gläubiger",
  vertreter: "Vertreter",
  gericht: "Gericht",
  gerichtsvollzieher: "Gerichtsvollzieher",
  behoerde: "Behörde",
  sonstige: "Sonstige Stelle",
};

// Arten der Titel (E-59).
export const TITELART: Record<Schemas["Titelart"], string> = {
  vollstreckungsbescheid: "Vollstreckungsbescheid",
  urteil: "Urteil",
  versaeumnisurteil: "Versäumnisurteil",
  kostenfestsetzungsbeschluss: "Kostenfestsetzungsbeschluss",
  vergleich_gerichtlich: "Gerichtlicher Vergleich",
  vollstreckbare_urkunde: "Vollstreckbare Urkunde",
  verwaltungsakt: "Verwaltungsakt (Bescheid)",
  sonstiger: "Sonstiger Titel",
  unbekannt: "Art unbekannt",
};

// Nachweis eines Titels (E-59).
export const NACHWEIS: Record<Schemas["Nachweis"], string> = {
  liegt_vor: "liegt vor",
  behauptet: "nur behauptet",
};

// Kategorien der Wiedervorlagen (E-57).
// Eine Wiedervorlage heißt nie „Frist“ ohne den Zusatz „eingetragen“.
export const WIEDERVORLAGEKATEGORIE: Record<Schemas["Wiedervorlagekategorie"], string> = {
  wiedervorlage: "Wiedervorlage",
  frist_gegenseite: "Eingetragene Frist der Gegenseite",
  eigene_frist: "Eingetragene eigene Frist",
  rechtsbehelf_ausserhalb_katalog:
    "Eingetragene Frist für einen Rechtsbehelf außerhalb des Katalogs",
  kontrolle: "Kontrolle",
};

// Stand einer Wiedervorlage (E-57).
export const WIEDERVORLAGESTAND: Record<Schemas["Wiedervorlagestand"], string> = {
  offen: "Offen",
  bald: "Bald fällig",
  heute: "Heute fällig",
  ueberfaellig: "Überfällig",
  erledigt: "Erledigt",
};

export const FRISTART: Record<Schemas["Fristart"], string> = {
  notfrist: "Notfrist",
  prozessual: "Prozessuale Frist",
  materiell: "Materielle Frist",
  information: "Information",
  aufgabe: "Aufgabe",
};

export const AUFGABE: Record<Schemas["Aufgabentyp"], string> = {
  quittung_anfordern: "Quittung anfordern",
  titel_herausverlangen: "Titel herausverlangen",
  vorzeitige_loeschung: "Vorzeitige Löschung im Schuldnerverzeichnis beantragen",
  auskunftei_pruefen: "Erledigungsmeldung bei Auskunfteien prüfen",
  auskunftei_loeschdatum_ueberwachen: "Löschdatum der Auskunftei überwachen",
};
