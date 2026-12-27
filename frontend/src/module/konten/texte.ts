// SPDX-License-Identifier: AGPL-3.0-or-later
// Anzeigenamen des Moduls Konten (Fachkonzept Kap. 4.5, E-68). Die Typen erzwingen einen Namen je
// Wert.
import type { Schemas } from "../../kern/api/client";
import { formatiereDatum } from "../../kern/datum";
import { formatiereBetrag, formatiereZahl } from "../../kern/geld";
import { EURO } from "../../kern/waehrungen";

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

export { paare } from "../../kern/formular";

/** "1 € = 1,08 USD" */
export const kurstext = (kurs: string, waehrung: string) =>
  `1\u00a0€\u00a0=\u00a0${formatiereZahl(kurs)}\u00a0${waehrung}`;

/** "92,59 € zum EZB-Kurs vom 23.12.2026 (1 € = 1,08 USD)" (Fachkonzept Kap. 5.9) */
export const umgerechnet = (u: Schemas["EurobetragAusgabe"], waehrung: string) =>
  `${formatiereBetrag(u.betrag)} ${u.eigener ? "zu deinem Kurs" : "zum EZB-Kurs"} vom ${formatiereDatum(u.tag)} (${kurstext(u.kurs, waehrung)})`;

export const istFremd = ({ waehrung }: { waehrung: string }) => waehrung !== EURO;

/** Adresse der Seite mit Kursen der EZB und eigenen Kursen. */
export const ZU_WECHSELKURSEN = "#/konten/wechselkurse";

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

const MONAT = new Intl.DateTimeFormat("de-DE", { month: "long", year: "numeric", timeZone: "UTC" });

/** "2026-12-24" → "Dezember 2026" */
export const monatsname = (tag: string) =>
  MONAT.format(new Date(`${tag.slice(0, 7)}-01T00:00:00Z`));

/** Einträge in ihrer Reihenfolge nach dem Monat ihres Tags gliedern. */
export function nachMonaten<T>(eintraege: readonly T[], tag: (eintrag: T) => string) {
  const monate: { monat: string; eintraege: T[] }[] = [];
  for (const eintrag of eintraege) {
    const monat = monatsname(tag(eintrag));
    const letzter = monate.at(-1);
    if (letzter?.monat === monat) letzter.eintraege.push(eintrag);
    else monate.push({ monat, eintraege: [eintrag] });
  }
  return monate;
}

/** Eine Kategorie bekommt nur ein eigener, gebuchter Umsatz, der zu nichts anderem gehört. */
export const kategorisierbar = (u: Umsatz) =>
  u.eigen && u.stand === "gebucht" && u.zuordnung === null;

/** Kategorien der Richtung zur Wahl, dazu schon benutzte, auch wenn sie ausgeblendet sind. */
export const waehlbareKategorien = (
  kategorien: Kategorie[],
  richtung: Richtung,
  benutzt: string[] = [],
) =>
  kategorien
    .filter((k) => k.richtung === richtung && (!k.ausgeblendet || benutzt.includes(k.id)))
    .map((k) => [k.id, k.name ?? NICHT_LESBAR] as const);
