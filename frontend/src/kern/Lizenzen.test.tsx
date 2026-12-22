// SPDX-License-Identifier: AGPL-3.0-or-later
import { cleanup, fireEvent, render, screen } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";

import { barrieren, bildeApiNach } from "../testhilfen";
import { Lizenzen } from "./Lizenzen";

afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
});

const ANTWORTEN = {
  "/api/info": { version: "0.0.0", lizenz: "AGPL-3.0-or-later", quellcode: "https://example.org/q" },
  "/api/lizenzen": [{ name: "fastapi", version: "1.0.0", lizenz: "MIT", text: "MIT License …" }],
};

describe("Lizenzen", () => {
  it("nennt die eigene Lizenz, die Pakete der Oberfläche und des Servers", async () => {
    bildeApiNach(ANTWORTEN);
    render(<Lizenzen />);
    expect(await screen.findByText("fastapi 1.0.0 – MIT")).toBeTruthy();
    expect(screen.getByText(/react \d+\.\d+\.\d+ – MIT/)).toBeTruthy();
    expect(screen.getByText(/@kern-ux\/native .* – EUPL-1.2/)).toBeTruthy();
    expect(screen.getByText(/Fira Sans \(Schrift in @kern-ux\/native\) .* – OFL-1.1/)).toBeTruthy();
    expect(screen.getByRole("link", { name: "Quellcode dieser Version" })).toBeTruthy();
  });

  it("verlinkt das Release mit den Quelltexten, andere Adressen nicht", async () => {
    const release = "https://github.com/hpdeising/Finanzmanager/releases/tag/v0.0.0a1";
    const text = `Die Quelltexte liegen am Release:\n${release}\n\nhttps://example.org/lizenz`;
    bildeApiNach({
      ...ANTWORTEN,
      "/api/lizenzen": [{ name: "lxml", version: "1.0.0", lizenz: "BSD-3-Clause", text }],
    });
    const { container } = render(<Lizenzen />);
    fireEvent.click(await screen.findByText("lxml 1.0.0 – BSD-3-Clause"));
    const link = screen.getByRole("link", { name: release });
    expect(link.getAttribute("href")).toBe(release);
    expect(link.closest("pre")?.textContent).toBe(text);
    expect(container.querySelector('a[href^="https://example.org/lizenz"]')).toBeNull();
    expect(await barrieren(container)).toEqual([]);
  });

  it("hat keine automatisch erkennbaren Barrieren", async () => {
    bildeApiNach(ANTWORTEN);
    const { container } = render(<Lizenzen />);
    await screen.findByText("fastapi 1.0.0 – MIT");
    expect(await barrieren(container)).toEqual([]);
  });
});
