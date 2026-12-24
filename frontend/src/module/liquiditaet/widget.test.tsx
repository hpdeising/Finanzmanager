// SPDX-License-Identifier: AGPL-3.0-or-later
// Widget „jüngster eigener Stand“ (Fachkonzept Kap. 10, E-61). Alle Werte sind erfunden.
import { cleanup, render, screen } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";

import { widgetKomponente } from "../../kern/dashboard/register";
import { barrieren, bildeApiNach } from "../../testhilfen";
import { JuengsterStand } from "./widget";

afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
});

const PFAD = "/api/liquiditaet/dashboard/stand";

describe("Widget jüngster eigener Stand", () => {
  it("ist beim Kern registriert", () => {
    expect(widgetKomponente("liquiditaet.stand")).toBe(JuengsterStand);
  });

  it("zeigt die Werte des jüngsten eigenen Stands", async () => {
    bildeApiNach({
      [PFAD]: {
        stand: {
          stichtag: "2026-11-30",
          pfaendbares_einkommen: "450.00",
          einmalsumme: null,
          quote_insolvenzplan: "7",
        },
        niedrigster: { betrag: "-150.00", tag: "2027-01-31" },
      },
    });
    const { container } = render(<JuengsterStand />);
    expect(
      await screen.findByText("Dein jüngster Stand, Stichtag 30.11.2026"),
    ).toBeTruthy();
    const werte = [...container.querySelectorAll("tbody tr")].map((tr) => tr.textContent);
    expect(werte).toEqual([
      "Pfändbares Einkommen je Monat450,00\u00a0€",
      "Einmalsumme–",
      "Quote Insolvenzplan7 %",
    ]);
    expect(screen.getByRole("link", { name: "Alle Stände" }).getAttribute("href")).toBe(
      "#/liquiditaet/staende",
    );
    expect(container.textContent).toContain(
      "Niedrigster Stand der Vorschau: −150,00\u00a0€ am 31.01.2027",
    );
    expect(await barrieren(container)).toEqual([]);
  });

  it("verweist auf das Erfassen, solange kein eigener Stand besteht", async () => {
    bildeApiNach({ [PFAD]: { stand: null, niedrigster: null } });
    render(<JuengsterStand />);
    expect(await screen.findByText(/Noch kein eigener Stand/)).toBeTruthy();
    expect(screen.getByRole("link", { name: "Stand erfassen" })).toBeTruthy();
    expect(screen.queryByText(/Niedrigster Stand/)).toBeNull();
  });
});
