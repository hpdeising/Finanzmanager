// SPDX-License-Identifier: AGPL-3.0-or-later
// Texte zum Depot (Fachkonzept E-71).
import type { Schemas } from "../../kern/api/client";
import { formatiereDatum } from "../../kern/datum";
import { formatiereBetrag, formatiereFremdbetrag, formatiereZahl } from "../../kern/geld";

export type Depotdaten = Schemas["DepotAusgabe"];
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
