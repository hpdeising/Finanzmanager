// SPDX-License-Identifier: AGPL-3.0-or-later
import { cleanup, render, screen } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";

import { barrieren } from "../testhilfen";
import { widgetKomponente } from "./dashboard/register";
import { VermoegenWidget } from "./Vermoegen";

afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
});

function antworte(koerper: unknown, status = 200) {
  vi.stubGlobal("fetch", () =>
    Promise.resolve(
      new Response(JSON.stringify(koerper), {
        status,
        headers: { "Content-Type": "application/json" },
      }),
    ),
  );
}

describe("Widget Vermögen und Schulden", () => {
  it("ist beim Kern angemeldet", () => {
    expect(widgetKomponente("kern.vermoegen")).toBe(VermoegenWidget);
  });

  it("zeigt je Modul eine Zeile mit Hinweis und keine Summe", async () => {
    antworte({
      stichtag: "2026-12-24",
      zeilen: [
        { kennung: "a.x", name: "Konten", betrag: "1200.00", hinweis: null },
        { kennung: "b.y", name: "Verbindlichkeiten", betrag: "-3400.50", hinweis: "1 Akte ohne Berechnung" },
      ],
    });
    const { container } = render(<VermoegenWidget />);
    expect(await screen.findByText(/^1\.200,00\s€$/)).toBeTruthy();
    expect(screen.getByText(/^−3\.400,50\s€$/)).toBeTruthy();
    expect(screen.getByText("1 Akte ohne Berechnung")).toBeTruthy();
    expect(screen.getAllByRole("row")).toHaveLength(2);
    expect(screen.queryByText(/Summe|Gesamt/)).toBeNull();
    expect(await barrieren(container)).toEqual([]);
  });

  it("sagt ohne Daten, was zuerst zu tun ist", async () => {
    antworte({ stichtag: "2026-12-24", zeilen: [] });
    render(<VermoegenWidget />);
    expect(await screen.findByText("Noch nichts erfasst. Lege zuerst ein Konto oder eine Akte an.")).toBeTruthy();
  });

  it("zeigt einen Fehler des Servers", async () => {
    antworte({ detail: "Nicht erreichbar." }, 500);
    render(<VermoegenWidget />);
    expect(await screen.findByText("Nicht erreichbar.")).toBeTruthy();
  });
});
