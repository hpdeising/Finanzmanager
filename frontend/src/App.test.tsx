// SPDX-License-Identifier: AGPL-3.0-or-later
import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";

import { App } from "./App";
import { api, setzeCsrfToken } from "./kern/api/client";
import { anfragen, bildeApiNach } from "./testhilfen";

afterEach(() => {
  cleanup();
  setzeCsrfToken(null);
  vi.unstubAllGlobals();
  window.location.hash = "";
});

const ANGEMELDET = {
  eingerichtet: true,
  angemeldet: true,
  anmeldename: "erika",
  csrf_token: "c".repeat(64),
};

describe("App", () => {
  it("richtet vor allem anderen den Haushalt ein", async () => {
    bildeApiNach({ "/api/sitzung": { eingerichtet: false, angemeldet: false } });
    render(<App />);
    expect(await screen.findByRole("heading", { name: "Willkommen" })).toBeTruthy();
    expect(screen.queryByRole("link", { name: "Akten" })).toBeNull();
  });

  it("verlangt die Anmeldung, wenn keine Sitzung besteht", async () => {
    bildeApiNach({ "/api/sitzung": { eingerichtet: true, angemeldet: false } });
    render(<App />);
    expect(await screen.findByRole("heading", { name: "Anmelden" })).toBeTruthy();
    expect(screen.queryByRole("button", { name: "Abmelden" })).toBeNull();
  });

  it("zeigt die Lizenzen auch ohne Anmeldung", async () => {
    bildeApiNach({
      "/api/sitzung": { eingerichtet: true, angemeldet: false },
      "/api/lizenzen": [],
    });
    window.location.hash = "#/lizenzen";
    render(<App />);
    expect(await screen.findByRole("heading", { name: "Lizenzen" })).toBeTruthy();
  });

  it("meldet ab und zeigt wieder die Anmeldung", async () => {
    const attrappe = bildeApiNach({
      "/api/sitzung": ANGEMELDET,
      "POST /api/abmeldung": new Response(null, { status: 204 }),
    });
    render(<App />);
    expect(await screen.findByText("Angemeldet als erika")).toBeTruthy();
    fireEvent.click(screen.getByRole("button", { name: "Abmelden" }));
    expect(await screen.findByRole("heading", { name: "Anmelden" })).toBeTruthy();
    const abmeldung = anfragen(attrappe).find((a) => a.method === "POST");
    expect(abmeldung!.headers.get("X-CSRF-Token")).toBe(ANGEMELDET.csrf_token);
  });

  it("zeigt die Anmeldung, sobald der Server eine Anfrage mit 401 ablehnt", async () => {
    bildeApiNach({
      "/api/sitzung": ANGEMELDET,
      "/api/haushalt": new Response(JSON.stringify({ detail: "Nicht angemeldet." }), {
        status: 401,
        headers: { "Content-Type": "application/json" },
      }),
    });
    render(<App />);
    expect(await screen.findByText("Angemeldet als erika")).toBeTruthy();
    await api.GET("/api/haushalt");
    await waitFor(() => expect(screen.getByRole("heading", { name: "Anmelden" })).toBeTruthy());
  });
});
