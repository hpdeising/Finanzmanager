// SPDX-License-Identifier: AGPL-3.0-or-later
// Rhythmus regelmäßiger Zahlungen, etwa eines Sparplans oder eines Postens der Liquidität.
import type { Schemas } from "./api/client";

export type Rhythmus = Schemas["Rhythmus"];

export const RHYTHMUS: Record<Rhythmus, string> = {
  monatlich: "monatlich",
  vierteljaehrlich: "vierteljährlich",
  halbjaehrlich: "halbjährlich",
  jaehrlich: "jährlich",
  einmalig: "einmalig",
};
