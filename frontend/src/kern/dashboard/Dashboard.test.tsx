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
        { kennung: "test.bekannt", titel: "Bekannt", pfad: "/api/test/bekannt" },
        { kennung: "test.fremd", titel: "Fremd", pfad: "/api/test/fremd" },
      ],
    });
    render(<Dashboard />);
    expect(await screen.findByRole("heading", { name: "Bekannt" })).toBeTruthy();
    expect(screen.getByText("Inhalt von Bekannt")).toBeTruthy();
    expect(screen.getByRole("heading", { name: "Fremd" })).toBeTruthy();
    expect(screen.getByText(/Für dieses Widget fehlt die Anzeige/)).toBeTruthy();
  });

  it("hat keine automatisch erkennbaren Barrieren", async () => {
    bildeApiNach({
      "/api/dashboard": [{ kennung: "test.bekannt", titel: "Bekannt", pfad: "/api/test/bekannt" }],
    });
    const { container } = render(<Dashboard />);
    await screen.findByRole("heading", { name: "Bekannt" });
    expect(await barrieren(container)).toEqual([]);
  });
});
