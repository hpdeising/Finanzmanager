// SPDX-License-Identifier: AGPL-3.0-or-later
import { describe, expect, it } from "vitest";

import { DATEINAME_KOPF, kodiereDateiname } from "./dateiname";

describe("kodiereDateiname", () => {
  it("heißt X-Dateiname", () => {
    expect(DATEINAME_KOPF).toBe("X-Dateiname");
  });

  it.each([
    ["Titel.pdf", "UTF-8''Titel.pdf"],
    ["Überweisung März.png", "UTF-8''%C3%9Cberweisung%20M%C3%A4rz.png"],
    ["a'b(c)*!.pdf", "UTF-8''a%27b%28c%29%2A%21.pdf"],
    ["\u{1F4C4}.pdf", "UTF-8''%F0%9F%93%84.pdf"],
  ])("%s → %s", (name, kodiert) => {
    expect(kodiereDateiname(name)).toBe(kodiert);
  });

  it("enthält nur Zeichen aus RFC 8187 (attr-char und Prozentkodierung)", () => {
    const wert = kodiereDateiname("Mahnung_Mustermann_Az_123 (Kopie) – #1 & 50 %.pdf");
    expect(wert).toMatch(/^UTF-8''(?:%[0-9A-F]{2}|[A-Za-z0-9!#$&+\-.^_`|~])+$/);
  });
});
