// SPDX-License-Identifier: AGPL-3.0-or-later
import { cleanup, fireEvent, render, screen } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";

import { barrieren, bildeApiNach } from "../testhilfen";
import { aktuellerEintrag, Rahmen } from "./Rahmen";

afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
});

describe("Rahmen", () => {
  it("verlinkt auf den Quellcode der laufenden Version (AGPL-3.0 § 13)", async () => {
    bildeApiNach({
      "/api/info": {
        version: "0.0.0",
        lizenz: "AGPL-3.0-or-later",
        quellcode: "https://example.org/finanzmanager",
      },
    });
    render(<Rahmen>Inhalt</Rahmen>);
    const link = await screen.findByRole("link", { name: "Quellcode dieser Version" });
    await vi.waitFor(() =>
      expect(link.getAttribute("href")).toBe("https://example.org/finanzmanager"),
    );
    expect(screen.getByText(/AGPL-3.0-or-later/)).toBeTruthy();
  });

  it("zeigt ohne Anmeldung keine Navigation", () => {
    bildeApiNach({});
    render(<Rahmen>Inhalt</Rahmen>);
    expect(screen.queryByRole("link", { name: "Akten" })).toBeNull();
    expect(screen.queryByRole("button", { name: "Abmelden" })).toBeNull();
  });

  it("zeigt angemeldet Navigation, Namen und Abmelden", () => {
    bildeApiNach({});
    const abmelden = vi.fn();
    render(<Rahmen angemeldet={{ anmeldename: "erika", abmelden }}>Inhalt</Rahmen>);
    expect(screen.getByRole("link", { name: "Akten" })).toBeTruthy();
    expect(screen.getByText("Angemeldet als erika")).toBeTruthy();
    fireEvent.click(screen.getByRole("button", { name: "Abmelden" }));
    expect(abmelden).toHaveBeenCalledOnce();
  });

  it("hat keine automatisch erkennbaren Barrieren", async () => {
    bildeApiNach({});
    const { container } = render(
      <Rahmen angemeldet={{ anmeldename: "erika", abmelden: () => {} }}>Inhalt</Rahmen>,
    );
    expect(await barrieren(container)).toEqual([]);
  });

  it("kennzeichnet den aktuellen Bereich mit aria-current", () => {
    bildeApiNach({});
    window.location.hash = "#/akten/7";
    render(<Rahmen angemeldet={{ anmeldename: "erika", abmelden: () => {} }}>Inhalt</Rahmen>);
    expect(screen.getByRole("link", { name: "Akten" }).getAttribute("aria-current")).toBe("page");
    expect(screen.getByRole("link", { name: "Übersicht" }).getAttribute("aria-current")).toBeNull();
    window.location.hash = "";
  });

  it("führt mit dem Sprunglink den Fokus zum Inhalt", () => {
    bildeApiNach({});
    render(<Rahmen angemeldet={{ anmeldename: "erika", abmelden: () => {} }}>Inhalt</Rahmen>);
    fireEvent.click(screen.getByRole("link", { name: "Zum Inhalt" }));
    expect(document.activeElement?.id).toBe("inhalt");
  });
});

describe("aktuellerEintrag", () => {
  it.each([
    ["", "#/"],
    ["#/", "#/"],
    ["#/akten", "#/akten"],
    ["#/akten/3/chronik", "#/akten"],
    ["#/importe/12", "#/importe"],
    ["#/liquiditaet", "#/liquiditaet"],
    ["#/liquiditaet/posten", "#/liquiditaet"],
    ["#/haushalt", "#/haushalt"],
    ["#/zugang?schritt=2", "#/zugang"],
    ["#/aktenzeichen", null],
    ["#/glaeubiger/4", null],
    ["#/lizenzen", null],
  ])("ordnet %j dem Eintrag %j zu", (hash, erwartet) => {
    expect(aktuellerEintrag(hash)).toBe(erwartet);
  });
});
