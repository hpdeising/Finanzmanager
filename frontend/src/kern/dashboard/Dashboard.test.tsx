// SPDX-License-Identifier: AGPL-3.0-or-later
import { cleanup, render, screen } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";

import { barrieren, bildeApiNach } from "../../testhilfen";
import { Dashboard } from "./Dashboard";
import { registriereWidget } from "./register";

afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
});

registriereWidget("test.bekannt", ({ titel }) => <p>Inhalt von {titel}</p>);

describe("Dashboard", () => {
  it("zeigt angemeldete Widgets in der Reihenfolge des Kerns", async () => {
    bildeApiNach({
      "/api/dashboard": [
        { kennung: "test.bekannt", titel: "Bekannt", pfad: "/api/test/bekannt", breit: false },
        { kennung: "test.fremd", titel: "Fremd", pfad: "/api/test/fremd", breit: false },
      ],
    });
    render(<Dashboard />);
    expect(await screen.findByRole("heading", { name: "Bekannt" })).toBeTruthy();
    expect(screen.getByText("Inhalt von Bekannt")).toBeTruthy();
    expect(screen.getByRole("heading", { name: "Fremd" })).toBeTruthy();
    expect(screen.getByText(/Für dieses Widget fehlt die Anzeige/)).toBeTruthy();
  });

  it("ordnet nach dem Register und setzt fm-breit, wo das Modul es anmeldet", async () => {
    bildeApiNach({
      "/api/dashboard": [
        { kennung: "test.c", titel: "Tun", pfad: "/api/test/c", breit: true },
        { kennung: "test.a", titel: "Wissen", pfad: "/api/test/a", breit: false },
        { kennung: "test.b", titel: "Breit", pfad: "/api/test/b", breit: true },
      ],
    });
    render(<Dashboard />);
    await screen.findByRole("heading", { name: "Tun" });
    const kacheln = [...document.querySelectorAll(".fm-widgets > .fm-widget")];
    expect(kacheln.map((k) => k.querySelector("h2")?.textContent)).toEqual([
      "Tun",
      "Wissen",
      "Breit",
    ]);
    expect(kacheln.map((k) => k.classList.contains("fm-breit"))).toEqual([true, false, true]);
  });

  it("hat keine automatisch erkennbaren Barrieren", async () => {
    bildeApiNach({
      "/api/dashboard": [{ kennung: "test.bekannt", titel: "Bekannt", pfad: "/api/test/bekannt", breit: false }],
    });
    const { container } = render(<Dashboard />);
    await screen.findByRole("heading", { name: "Bekannt" });
    expect(await barrieren(container)).toEqual([]);
  });
});
