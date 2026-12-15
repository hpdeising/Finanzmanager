// SPDX-License-Identifier: AGPL-3.0-or-later
import { cleanup, render, screen, waitFor } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";

import { anfragen, barrieren, bildeApiNach } from "../testhilfen";
import { aufzaehlung, ZurueckgekehrtWarnung } from "./Zurueckgekehrt";

afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
});

// Erfundene Personen und Kennungen.
const ERIKA = {
  id: "6f1c2b3a-4d5e-4f60-8a7b-9c0d1e2f3a4b",
  anmeldename: "erika",
  verwalter: true,
  ich: true,
  zurueckgekehrt: false,
};
const JONAS = {
  id: "7a2d3c4b-5e6f-4a71-8b9c-0d1e2f3a4b5c",
  anmeldename: "jonas",
  verwalter: false,
  ich: false,
  zurueckgekehrt: true,
};
const LENA = {
  id: "8b3e4d5c-6f70-4b82-9cad-1e2f3a4b5c6d",
  anmeldename: "lena",
  verwalter: false,
  ich: false,
  zurueckgekehrt: true,
};

type Person = typeof ERIKA;

/** Nacheinander diese Listen liefern, danach immer die letzte. */
function listen(...folge: Person[][]) {
  const attrappe = vi.fn((anfrage: Request) => {
    const index = Math.min(attrappe.mock.calls.length - 1, folge.length - 1);
    expect(new URL(anfrage.url).pathname).toBe("/api/benutzer");
    return Promise.resolve(
      new Response(JSON.stringify(folge[index]), {
        status: 200,
        headers: { "Content-Type": "application/json" },
      }),
    );
  });
  vi.stubGlobal("fetch", attrappe);
  return attrappe;
}

function banner(): HTMLElement | null {
  return screen.queryByRole("region", { name: "Zurückgekehrte Personen" });
}

describe("aufzaehlung", () => {
  it("verbindet die Namen mit Komma und „und“", () => {
    expect(aufzaehlung(["jonas"])).toBe("jonas");
    expect(aufzaehlung(["jonas", "lena"])).toBe("jonas und lena");
    expect(aufzaehlung(["jonas", "lena", "mia"])).toBe("jonas, lena und mia");
  });
});

describe("Hinweis auf zurückgekehrte Personen", () => {
  it("fordert den Verwalter auf, die Person erneut zu entfernen oder zu behalten", async () => {
    listen([ERIKA, JONAS]);
    render(<ZurueckgekehrtWarnung />);
    await waitFor(() => expect(banner()).not.toBeNull());
    const text = banner()!.textContent!;
    expect(text).toContain("Achtung");
    expect(text).toContain("hat jonas zurückgebracht, obwohl die Person schon entfernt war");
    expect(text).toContain("Ihr Passwort öffnet wieder den Finanzmanager");
    // Wortlaut entschieden am 15.12.2026.
    expect(text).toContain(
      "Bitte entferne sie auf der Seite Haushalt erneut oder behalte sie dort ausdrücklich.",
    );
    expect(screen.getByRole("link", { name: "Haushalt" }).getAttribute("href")).toBe("#/haushalt");
    expect(screen.queryByRole("button")).toBeNull();
  });

  it("nennt mehrere Personen in der Mehrzahl", async () => {
    listen([ERIKA, JONAS, LENA]);
    render(<ZurueckgekehrtWarnung />);
    await waitFor(() => expect(banner()).not.toBeNull());
    const text = banner()!.textContent!;
    expect(text).toContain("hat jonas und lena zurückgebracht, obwohl sie schon entfernt waren");
    expect(text).toContain("Ihre Passwörter öffnen wieder den Finanzmanager");
  });

  it("zeigt nichts, wenn niemand zurückgekehrt ist", async () => {
    const attrappe = listen([ERIKA, { ...JONAS, zurueckgekehrt: false }]);
    render(<ZurueckgekehrtWarnung />);
    await waitFor(() => expect(anfragen(attrappe)).toHaveLength(1));
    expect(banner()).toBeNull();
  });

  it("zeigt nichts, wer nicht Verwalter ist", async () => {
    // Der Server meldet Rückkehrer nur dem Verwalter; die Oberfläche verlässt sich nicht darauf.
    const attrappe = listen([
      { ...ERIKA, verwalter: false },
      { ...JONAS, verwalter: true },
    ]);
    render(<ZurueckgekehrtWarnung />);
    await waitFor(() => expect(anfragen(attrappe)).toHaveLength(1));
    expect(banner()).toBeNull();
  });

  it("verschwindet, sobald die Person erneut entfernt ist", async () => {
    listen([ERIKA, JONAS], [ERIKA]);
    render(<ZurueckgekehrtWarnung abstand={5} />);
    await waitFor(() => expect(banner()).not.toBeNull());
    await waitFor(() => expect(banner()).toBeNull());
  });

  it("verschwindet, sobald der Verwalter die Person behält", async () => {
    listen([ERIKA, JONAS], [ERIKA, { ...JONAS, zurueckgekehrt: false }]);
    render(<ZurueckgekehrtWarnung abstand={5} />);
    await waitFor(() => expect(banner()).not.toBeNull());
    await waitFor(() => expect(banner()).toBeNull());
  });

  it("fragt nach einem Seitenwechsel neu", async () => {
    const attrappe = listen([ERIKA]);
    render(<ZurueckgekehrtWarnung />);
    await waitFor(() => expect(anfragen(attrappe)).toHaveLength(1));
    window.dispatchEvent(new HashChangeEvent("hashchange"));
    await waitFor(() => expect(anfragen(attrappe)).toHaveLength(2));
  });

  it("zeigt nichts, wenn der Server die Personen nicht liefert", async () => {
    const attrappe = bildeApiNach({});
    render(<ZurueckgekehrtWarnung />);
    await waitFor(() => expect(anfragen(attrappe)).toHaveLength(1));
    expect(banner()).toBeNull();
  });

  it("hat keine automatisch erkennbaren Barrieren", async () => {
    listen([ERIKA, JONAS]);
    const { container } = render(<ZurueckgekehrtWarnung />);
    await waitFor(() => expect(banner()).not.toBeNull());
    expect(await barrieren(container)).toEqual([]);
  });
});
