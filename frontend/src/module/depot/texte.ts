// SPDX-License-Identifier: AGPL-3.0-or-later
// Texte zum Depot (Fachkonzept E-71).
import type { Schemas } from "../../kern/api/client";
import { formatiereBetrag, formatiereZahl } from "../../kern/geld";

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

/** Was an einem Kurs auffällt (Fachkonzept Kap. 5.7, E-73). */
export const kurshinweise = (kurs: Kurs): string[] => [
  ...(kurs.vorlaeufig ? ["Vorläufiger Kurs: Beim Abruf lief der Tag noch."] : []),
  ...(kurs.sprung
    ? ["Auffälliger Sprung gegenüber dem Kurs davor. Prüfe, ob er stimmt oder eine Teilung fehlt."]
    : []),
  ...(kurs.abweichend !== null
    ? [`Deine Quelle nennt für diesen Tag ${formatiereBetrag(kurs.abweichend)}.`]
    : []),
];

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
