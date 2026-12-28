// SPDX-License-Identifier: AGPL-3.0-or-later
import { describe, expect, it } from "vitest";

import { sortiere, type Spalte } from "./sortieren";

type Z = { name: string; wert: string | null };
const ZEILEN: Z[] = [
  { name: "Beta", wert: "9.5" },
  { name: "Ohne B", wert: null },
  { name: "Alpha", wert: "10" },
  { name: "Ohne A", wert: null },
  { name: "Ähnlich", wert: "-3.00000001" },
  { name: "Gamma", wert: "9.50" },
  { name: "Delta", wert: "-3" },
];
const ZAHL: Spalte<Z> = { name: "wert", titel: "Wert", wert: (z) => z.wert };
const NAME: Spalte<Z> = { name: "name", titel: "Name", wert: (z) => z.name, text: true };
const namen = (spalte: Spalte<Z>, absteigend: boolean) =>
  sortiere(ZEILEN, spalte, absteigend, (z) => z.name).map((z) => z.name);

describe("Sortieren", () => {
  it("vergleicht genaue Zahlen; ohne Wert steht in beiden Richtungen am Ende", () => {
    const ende = ["Ohne A", "Ohne B"];
    expect(namen(ZAHL, true)).toEqual(["Alpha", "Beta", "Gamma", "Delta", "Ähnlich", ...ende]);
    expect(namen(ZAHL, false)).toEqual(["Ähnlich", "Delta", "Beta", "Gamma", "Alpha", ...ende]);
  });

  it("ordnet Namen wie im Wörterbuch", () => {
    expect(namen(NAME, false).slice(0, 3)).toEqual(["Ähnlich", "Alpha", "Beta"]);
    expect(namen(NAME, true)[0]).toBe("Ohne B");
  });
});
