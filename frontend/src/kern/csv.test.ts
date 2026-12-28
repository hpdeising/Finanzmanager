// SPDX-License-Identifier: AGPL-3.0-or-later
import { describe, expect, it } from "vitest";

import { alsCsv } from "./csv";

describe("CSV-Datei", () => {
  it("trennt mit Semikolon und schreibt Zahlen mit Komma, auch negative", () => {
    expect(alsCsv([["Name", "Betrag"], ["Müller", { zahl: "-1234.50" }], ["", null]])).toBe(
      "Name;Betrag\r\nMüller;-1234,50\r\n;\r\n",
    );
  });

  it.each([
    ["=1+1", "'=1+1"],
    ["+49", "'+49"],
    ["-5", "'-5"],
    ["@SUMME(A1)", "'@SUMME(A1)"],
    [" =1", "' =1"],
    ["\t=1", "'\t=1"],
    ["\r=1", "\"'\r=1\""],
    ['=HYPERLINK("x";"y")', '"\'=HYPERLINK(""x"";""y"")"'],
    ["A-Z", "A-Z"],
    ["a;b", '"a;b"'],
  ])("entschärft %j", (text, erwartet) => {
    expect(alsCsv([[text]])).toBe(`${erwartet}\r\n`);
  });
});
