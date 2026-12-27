// SPDX-License-Identifier: AGPL-3.0-or-later
// Währungen nach ISO 4217 mit Namen und Nachkommastellen (Fachkonzept Kap. 5.9, E-77). Die Liste
// ist dieselbe wie im Backend; ein Test dort vergleicht beide.
import liste from "./waehrungen.json";

export const EURO = "EUR";

const WAEHRUNGEN = liste as unknown as Record<string, readonly [string, number]>;

/** Ein unbekanntes Kürzel, etwa das eines Wertpapiers, bekommt zwei. */
export const nachkommastellen = (waehrung: string) => WAEHRUNGEN[waehrung]?.[1] ?? 2;

/** Alle zur Wahl, etwa ["USD", "USD (US-Dollar)"], nach Kürzel. */
export const WAEHRUNGSWAHL = Object.entries(WAEHRUNGEN).map(
  ([kuerzel, [name]]) => [kuerzel, `${kuerzel} (${name})`] as const,
);

/** Für Beschriftungen wie „Betrag in Euro“ und „Betrag in USD“. */
export const inWaehrung = (waehrung: string) => (waehrung === EURO ? "Euro" : waehrung);
