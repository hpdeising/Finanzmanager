// SPDX-License-Identifier: AGPL-3.0-or-later
// Rhythmus regelmäßiger Zahlungen, etwa eines Sparplans oder eines Postens der Liquidität.
import type { Schemas } from "./api/client";

export type Rhythmus = Schemas["Rhythmus"];

export const RHYTHMUS: Record<Rhythmus, string> = {
  taeglich: "täglich (Montag bis Freitag)",
  woechentlich: "wöchentlich",
  monatlich: "monatlich",
  vierteljaehrlich: "vierteljährlich",
  halbjaehrlich: "halbjährlich",
  jaehrlich: "jährlich",
  einmalig: "einmalig",
};

/** Was nach dem ersten Tag gilt (Fachkonzept Kap. 5.6 Nr. 3). */
export function folgetage(rhythmus: Rhythmus): string | undefined {
  if (rhythmus === "einmalig") return undefined;
  if (rhythmus === "taeglich")
    return "Jeden Tag von Montag bis Freitag. Feiertage zählen mit, das Programm kennt sie nicht.";
  if (rhythmus === "woechentlich") return "Danach immer am selben Wochentag.";
  return "Danach immer am selben Tag des Monats.";
}
