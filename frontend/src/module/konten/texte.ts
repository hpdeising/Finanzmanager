// SPDX-License-Identifier: AGPL-3.0-or-later
// Anzeigenamen des Moduls Konten (Fachkonzept Kap. 4.5, E-68). Die Typen erzwingen einen Namen je
// Wert.
import type { Schemas } from "../../kern/api/client";

export type Konto = Schemas["BankkontoAusgabe"];
export type Umsatz = Schemas["UmsatzAusgabe"];
export type Kategorie = Schemas["KategorieAusgabe"];
export type Richtung = Schemas["Kategorierichtung"];

export const KONTOTYP: Record<Schemas["Kontotyp"], string> = {
  giro: "Girokonto",
  sparen: "Tagesgeld oder Sparen",
  bargeld: "Bargeld",
  kreditkarte: "Kreditkarte",
};

export const UMSATZSTAND: Record<Schemas["Umsatzstand"], string> = {
  gebucht: "Gebucht",
  moegliche_dublette: "Vielleicht doppelt",
  dublette: "Dublette",
  storniert: "Storniert",
};

/** Höchstlänge der Notiz wie im Backend (Zeichen). */
export const NOTIZ_LAENGE = 20_000;

export const NICHT_LESBAR = "nicht lesbar";

export const kontoname = (konto: Konto | undefined) => konto?.name ?? NICHT_LESBAR;

export const paare = <T extends string>(texte: Record<T, string>) =>
  Object.entries(texte) as [T, string][];

/** Eigene, offene Konten: Nur dort lässt sich etwas erfassen. */
export const beschreibbar = (konten: Konto[]) =>
  konten.filter((k) => k.eigen && k.geschlossen_am === null);

/** "DE02120300000000202051" → "DE02 1203 0000 0000 2020 51" */
export const formatiereIban = (iban: string) => iban.replace(/(.{4})(?=.)/g, "$1 ");

export const RICHTUNG: Record<Richtung, string> = {
  ausgabe: "Ausgaben",
  einnahme: "Einnahmen",
};

export const SUCHFELD: Record<Schemas["Suchfeld"], string> = {
  beides: "Gegenüber oder Zweck",
  gegenueber: "Gegenüber",
  zweck: "Zweck",
};

export const richtungVon = (umsatz: Umsatz): Richtung =>
  umsatz.betrag.startsWith("-") ? "ausgabe" : "einnahme";

/** Womit eine Zeile den Umsatz nennt, auch für Screenreader. */
export const umsatztitel = (u: Umsatz) =>
  u.gegenueber ??
  u.verwendungszweck ??
  (richtungVon(u) === "ausgabe" ? "Ausgabe ohne Angabe" : "Einnahme ohne Angabe");
