// SPDX-License-Identifier: AGPL-3.0-or-later
import { describe, expect, it } from "vitest";

import {
  betragAusEingabe,
  betragMitVorzeichen,
  betragZurEingabe,
  formatiereBetrag,
  formatiereZahl,
  mitVorzeichen,
  offenerRest,
  vergleicheZahlen,
  zahlAusEingabe,
  zahlZurEingabe,
} from "./geld";

describe("formatiereBetrag", () => {
  it.each([
    ["1234.5", "1.234,50 €"],
    ["0.00", "0,00 €"],
    ["1000000.00", "1.000.000,00 €"],
    ["-35.66", "−35,66 €"],
    ["12.3456", "12,3456 €"],
    ["7", "7,00 €"],
  ])("%s → %s", (text, erwartet) => {
    expect(formatiereBetrag(text)).toBe(erwartet.replace(" €", "\u00a0€"));
  });

  it.each([
    ["1234.5", "USD", "1.234,50 USD"],
    ["1500.00", "JPY", "1.500 JPY"],
    ["-0.500", "KWD", "−0,500 KWD"],
    ["12.3400", "EUR", "12,34 €"],
    ["7", "ZZZ", "7,00 ZZZ"],
  ])("%s in %s → %s", (text, waehrung, erwartet) => {
    expect(formatiereBetrag(text, waehrung)).toBe(erwartet.replace(" ", "\u00a0"));
  });

  it("trennt Betrag und Währung nur durch ein geschütztes Leerzeichen", () => {
    expect(formatiereBetrag("9.32")).toBe("9,32\u00a0€");
    expect(formatiereBetrag("-1234.5")).not.toMatch(/ /);
  });
});

describe("betragAusEingabe", () => {
  it.each([
    ["1.234,56", "1234.56"],
    ["1234,56", "1234.56"],
    ["150", "150"],
    [" 150,00 € ", "150.00"],
    ["0,5", "0.5"],
  ])("%s → %s", (eingabe, erwartet) => {
    expect(betragAusEingabe(eingabe)).toBe(erwartet);
  });

  it.each(["", "abc", "1,2,3", "1.23", "-5", "1,23456", "12.34.56"])("lehnt %j ab", (eingabe) => {
    expect(betragAusEingabe(eingabe)).toBeNull();
  });
});

describe("Beträge mit Vorzeichen", () => {
  it.each([
    ["−1.080,5", "-1080.5"],
    ["-80", "-80"],
    ["80,00", "80.00"],
    ["--80", null],
    ["", null],
  ])("liest %s als %s", (eingabe, erwartet) => {
    expect(betragMitVorzeichen(eingabe)).toBe(erwartet);
  });

  it.each([
    ["1500.00", "JPY", "1500"],
    ["-1.5", "KWD", "−1,500"],
  ])("schreibt %s in %s als %s ins Feld", (text, waehrung, erwartet) => {
    expect(betragZurEingabe(text, waehrung)).toBe(erwartet);
  });

  it("schreibt einen Betrag so ins Feld, dass er sich wieder lesen lässt", () => {
    expect(betragZurEingabe("-1234.5")).toBe("−1234,50");
    expect(betragMitVorzeichen(betragZurEingabe("-1234.50"))).toBe("-1234.50");
  });
});

describe("offenerRest", () => {
  it.each([
    ["50.00", ["20.00", "7.5"], "22.50"],
    ["0.30", ["0.10", "0.20"], "0.00"],
    ["10", ["12.3456"], "-2.3456"],
    ["10", ["abc"], null],
  ])("rechnet exakt: %s ohne %s ist %s", (gesamt, teile, erwartet) => {
    expect(offenerRest(gesamt, teile)).toBe(erwartet);
  });
});

describe("Stückzahlen und Kurse", () => {
  it.each([
    ["1234.50", "1.234,5"],
    ["10.00000000", "10"],
    ["0.12345678", "0,12345678"],
    ["-2.5", "−2,5"],
  ])("%s → %s", (text, erwartet) => {
    expect(formatiereZahl(text)).toBe(erwartet);
  });

  it.each([
    ["1.234,5", "1234.5"],
    ["0,12345678", "0.12345678"],
    ["1.000", "1000"],
    ["1.5", null],
    ["0,123456789", null],
    ["1,2,3", null],
    ["-1", null],
    ["", null],
  ])("liest „%s“ als %s", (eingabe, erwartet) => {
    expect(zahlAusEingabe(eingabe)).toBe(erwartet);
  });

  it("schreibt ohne Tausenderpunkte ins Feld", () => {
    expect(zahlZurEingabe("1234.50")).toBe("1234,5");
  });
});

describe("vergleicheZahlen", () => {
  it.each([
    ["10", "9.99", 1],
    ["-10", "-9.99", -1],
    ["1.50", "1.5", 0],
    ["99999999999.00000001", "99999999999.00000002", -1],
    ["-0.00", "0", 0],
  ])("%s und %s → %s", (a, b, erwartet) => {
    expect(vergleicheZahlen(a, b)).toBe(erwartet);
    expect(vergleicheZahlen(b, a)).toBe(erwartet === 0 ? 0 : -erwartet);
  });
});

it("setzt vor einen Gewinn ein Plus, vor null nichts", () => {
  expect(["5", "-5", "0.00"].map((t) => mitVorzeichen(t, formatiereZahl(t)))).toEqual([
    "+5",
    "−5",
    "0",
  ]);
});
