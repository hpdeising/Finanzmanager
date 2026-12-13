// SPDX-License-Identifier: AGPL-3.0-or-later
import { describe, expect, it } from "vitest";

import stil from "./stil.css?raw";

function regel(selektor: string): string {
  const treffer = new RegExp(`^${selektor}\\s*\\{([^}]*)\\}`, "m").exec(stil);
  if (!treffer?.[1]) {
    throw new Error(`Regel für ${selektor} fehlt in stil.css`);
  }
  return treffer[1];
}

describe("Grundgröße der Oberfläche", () => {
  it("setzt die Wurzelschrift auf 75 % in Prozent, nicht in Pixeln", () => {
    expect(regel("html")).toMatch(/font-size:\s*75%\s*;/);
  });
});
