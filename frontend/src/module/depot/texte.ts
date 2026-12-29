// SPDX-License-Identifier: AGPL-3.0-or-later
// Texte zum Depot (Fachkonzept E-71).
import type { Schemas } from "../../kern/api/client";
import { formatiereDatum } from "../../kern/datum";
import {
  formatiereBetrag,
  formatiereFremdbetrag,
  formatiereZahl,
  istNull,
  mitVorzeichen,
} from "../../kern/geld";

export type Depotdaten = Schemas["DepotAusgabe"];
export type Auswertung = Schemas["DepotauswertungAusgabe"];
export type Auswertungszeile = Schemas["AuswertungszeileAusgabe"];
export type Depotposition = Schemas["DepotpositionAusgabe"];
export type DepotKurz = Schemas["DepotKurz"];
export type Vorgang = Schemas["DepotvorgangAusgabe"];
export type Vorgangsart = Schemas["Vorgangsart"];
export type Wertpapier = Schemas["WertpapierAusgabe"];
export type Wertpapierart = Schemas["Wertpapierart"];

export const NICHT_LESBAR = "Nicht lesbar";
export const LAENGE = { name: 200, notiz: 2000 };

export const WERTPAPIERART: Record<Wertpapierart, string> = {
  etf: "ETF",
  fonds: "Fonds",
  aktie: "Aktie",
  anleihe: "Anleihe",
  sonstiges: "Sonstiges",
};

export const VORGANGSART: Record<Vorgangsart, string> = {
  kauf: "Kauf",
  verkauf: "Verkauf",
  ausschuettung: "Ausschüttung",
  gebuehr: "Gebühr",
  steuer: "Steuer",
  einbuchung: "Einbuchung",
  ausbuchung: "Ausbuchung",
  teilung: "Teilung",
};

/** Banken, deren Auszug das Programm ohne Zuordnung der Spalten liest (Fachkonzept E-74). */
export const AUSZUGSVORLAGE: Record<Schemas["Auszugsvorlage"], string> = {
  revolut: "Revolut",
};

type Kurs = Schemas["KursAusgabe"];

export const KURSHERKUNFT: Record<Schemas["Kursherkunft"], string> = {
  hand: "von Hand",
  datei: "aus einer Datei",
  quelle: "abgerufen",
};

type Umrechnung = Schemas["UmrechnungAusgabe"];

/** Britische Kurse stehen oft in Pence; das Kürzel dafür kennt kaum jemand. */
export const waehrungstext = (waehrung: string) =>
  waehrung.toUpperCase() === "GBX" ? "GBX (Pence)" : waehrung;

/** "141,00 USD, umgerechnet zum EZB-Kurs vom 23.12.2026" (Fachkonzept E-75, E-81) */
export const umrechnungstext = (u: Umrechnung) =>
  `${formatiereFremdbetrag(u.kurs, waehrungstext(u.waehrung))}, umgerechnet zu${u.eigener ? " deinem Kurs" : "m EZB-Kurs"} vom ${formatiereDatum(u.tag)}`;

/** Die Umrechnung des geltenden Kurses; gilt ein anderer, gehört sie zu `abweichend`. */
export const geltendeUmrechnung = (kurs: Kurs): string | null =>
  kurs.umrechnung !== null && kurs.herkunft === "quelle" ? umrechnungstext(kurs.umrechnung) : null;

export const VORLAEUFIG_UMGERECHNET =
  "Vorläufig umgerechnet: Für diesen Tag gab es noch keinen Wechselkurs. Der nächste Abruf rechnet neu.";
export const KANN_ABWEICHEN =
  "Ein umgerechneter Kurs kann leicht von der App deiner Bank abweichen.";

/** Was an einem Kurs auffällt (Fachkonzept Kap. 5.7, E-73). */
export const kurshinweise = (kurs: Kurs): string[] => [
  ...(kurs.vorlaeufig ? ["Vorläufiger Kurs: Beim Abruf lief der Tag noch."] : []),
  ...(kurs.umrechnung?.vorlaeufig && kurs.herkunft === "quelle" ? [VORLAEUFIG_UMGERECHNET] : []),
  ...(kurs.sprung
    ? ["Auffälliger Sprung gegenüber dem Kurs davor. Prüfe, ob er stimmt oder eine Teilung fehlt."]
    : []),
  ...(kurs.abweichend !== null
    ? [
        `Deine Quelle nennt für diesen Tag ${[
          formatiereBetrag(kurs.abweichend),
          kurs.umrechnung && umrechnungstext(kurs.umrechnung),
        ]
          .filter(Boolean)
          .join(" · ")}.`,
      ]
    : []),
];

/** Seite mit Kursen der EZB und eigenen Wechselkursen; sie gelten auch im Depot. */
export const ZU_WECHSELKURSEN = "#/konten/wechselkurse";
export const WECHSELKURSE_EINTRAGEN = "Wechselkurse ansehen und eintragen";

type Treffer = Schemas["KurstrefferAusgabe"];

/** Wie ein Treffer der Suche zum Auszug passt (Fachkonzept E-81). */
export function trefferhinweis(treffer: Treffer): string | null {
  const { kuerzel_wie_im_auszug: kuerzel, waehrung_wie_im_auszug: waehrung } = treffer;
  if (kuerzel && waehrung) return "Kürzel und Währung wie im Auszug";
  return waehrung === false ? "Andere Währung als im Auszug" : null;
}

/** Wonach die Treffer geordnet sind. */
export const reihenfolge = (treffer: Treffer[]) =>
  treffer.some((t) => t.kuerzel_wie_im_auszug !== null)
    ? "Treffer mit Kürzel und Währung wie in deinem Auszug stehen oben"
    : "Treffer in Euro stehen oben";

type AbgerufeneKurse = Schemas["AbgerufeneKurseAusgabe"];

/** "12 abgerufene Kurse vom 03.02.2025 bis 10.06.2025" */
export function abgerufeneKurse({ kurse, von, bis }: AbgerufeneKurse): string {
  const zahl = kurse === 1 ? "ein abgerufener Kurs" : `${kurse} abgerufene Kurse`;
  if (von === null || bis === null) return zahl;
  return von === bis
    ? `${zahl} vom ${formatiereDatum(von)}`
    : `${zahl} vom ${formatiereDatum(von)} bis ${formatiereDatum(bis)}`;
}

export const ANZAHL_GEAENDERT =
  "Inzwischen hat sich die Zahl der abgerufenen Kurse geändert. Entfernt und gespeichert ist noch nichts.";

type Probe = Schemas["KurstestAusgabe"];

/** Warnung, wenn der getestete Kurs nicht zum letzten Handel passt; sonst null. */
export function vergleichswarnung({ kurs, tag, auffaellig }: Probe): string | null {
  if (auffaellig === null || kurs === null || tag === null) return null;
  const { preis, faktor, kurs_hoeher: hoeher, bereinigt } = auffaellig;
  const handel = `letzter ${VORGANGSART[auffaellig.art]}`;
  return [
    `Der Kurs passt nicht zu deinem letzten Handel: ${hoeher ? "Er ist" : "Der Preis war"} etwa ${formatiereZahl(faktor)}-mal so hoch.`,
    `Kurs laut Quelle: ${formatiereBetrag(kurs)} vom ${formatiereDatum(tag)}.`,
    `Dein ${handel}: ${formatiereBetrag(preis)} je Stück am ${formatiereDatum(auffaellig.tag)}${bereinigt ? ", um die Teilung bereinigt" : ""}.`,
    "Mögliche Gründe: das falsche Papier, ein Hinterlegungsschein (ADR, GDR) statt der Aktie, eine nicht erfasste Teilung oder ein echter Kursverlauf seit dem letzten Handel.",
  ].join(" ");
}

export const papiername = (papier: Wertpapier | undefined) => papier?.name ?? NICHT_LESBAR;

/** "7.5" → "7,5 Stück"; bei einer Anleihe steht dort der Nennbetrag. */
export const stuecktext = (stueck: string, art: Wertpapierart | undefined) =>
  art === "anleihe" ? `${formatiereBetrag(stueck)} Nennwert` : `${formatiereZahl(stueck)} Stück`;

/** Ein Kurs steht in Euro je Stück, bei einer Anleihe in Prozent. */
export const kurstext = (kurs: string, art: Wertpapierart | undefined) =>
  art === "anleihe" ? `${formatiereZahl(kurs)}\u00a0%` : formatiereBetrag(kurs);

/** Gewinn oder Verlust mit dem Wort davor; das Vorzeichen allein übersieht man leicht. */
export const gewinntext = (gewinn: string) =>
  gewinn.startsWith("-")
    ? `Verlust ${formatiereBetrag(gewinn.slice(1))}`
    : `Gewinn ${formatiereBetrag(gewinn)}`;

/** Gewinn mit Vorzeichen für Spalten und Kennzahlen: "+17,59 €". */
export const gewinnbetrag = (betrag: string) => mitVorzeichen(betrag, formatiereBetrag(betrag));

type Prozent = Schemas["ProzentAusgabe"];

/** Immer mit einer Nachkommastelle: "25" → "25,0 %". */
export const prozenttext = ({ anzeige }: Prozent) => {
  const zahl = formatiereZahl(anzeige);
  return `${zahl.includes(",") ? zahl : `${zahl},0`}\u00a0%`;
};
export const gewinnprozent = (p: Prozent) => mitVorzeichen(p.anzeige, prozenttext(p));

/** Farbe zum Vorzeichen; allein sagt sie nie etwas. */
export const gewinnfarbe = (betrag: string | null | undefined) =>
  betrag == null || istNull(betrag)
    ? undefined
    : betrag.startsWith("-")
      ? "fm-verlust"
      : "fm-gewinn";

/** Kurze Zeichen in der Zeile; den vollen Hinweis nennen die Einzelheiten (E-82). */
export function kurzzeichen(p: Depotposition, papier: Wertpapier | undefined): string[] {
  const kurs = p.kurs_vor_teilung === null ? papier?.kurs : null;
  const ohneEinstand = !istNull(p.stueck_ohne_einstand);
  return [
    p.kurs_vor_teilung !== null && "Kurs von vor einer Teilung",
    p.kurs_vor_teilung === null && p.kurswert === null && "Kein Kurs",
    kurs?.sprung && "Kurssprung",
    (kurs?.vorlaeufig || (kurs?.umrechnung?.vorlaeufig && geltendeUmrechnung(kurs) !== null)) &&
      "Vorläufiger Kurs",
    kurs && kurs.abweichend !== null && "Quelle nennt anderen Kurs",
    kurs && geltendeUmrechnung(kurs) !== null && "Umgerechnet",
    ohneEinstand && (p.einstand === null ? "Einstand unbekannt" : "Einstand teils unbekannt"),
  ].filter((text) => typeof text === "string");
}

/** Ob Ausschüttungen nach oder vor Gebühr und Steuer gemeint sind (E-82). */
export type Grundlage = keyof Schemas["AusschuettungAusgabe"];
export const GRUNDLAGE: Record<Grundlage, string> = {
  angekommen: "Angekommen",
  davor: "Vor Gebühr und Steuer",
};
/** Im Satz: „ist, was angekommen ist, also nach Gebühr und Steuer“. */
export const GRUNDLAGE_IM_SATZ: Record<Grundlage, string> = {
  angekommen: "nach Gebühr und Steuer",
  davor: "vor Gebühr und Steuer",
};
