// SPDX-License-Identifier: AGPL-3.0-or-later
import { afterEach, describe, expect, it, vi } from "vitest";

import { anfragen, bildeApiNach } from "../../testhilfen";
import { api, beiAbgelaufenerSitzung, CSRF_HEADER, setzeCsrfToken } from "./client";

const TOKEN = "c".repeat(64);

function antwort(status: number) {
  return new Response(JSON.stringify({ detail: "x" }), {
    status,
    headers: { "Content-Type": "application/json" },
  });
}

afterEach(() => {
  setzeCsrfToken(null);
  beiAbgelaufenerSitzung(null);
  vi.unstubAllGlobals();
});

describe("Client der Schnittstelle", () => {
  it("sendet das CSRF-Token nur bei Änderungen", async () => {
    const attrappe = bildeApiNach({ "/api/haushalt": {}, "/api/abmeldung": {} });
    setzeCsrfToken(TOKEN);
    await api.GET("/api/haushalt");
    await api.POST("/api/abmeldung");
    const [lesen, aendern] = anfragen(attrappe);
    expect(lesen!.headers.get(CSRF_HEADER)).toBeNull();
    expect(aendern!.headers.get(CSRF_HEADER)).toBe(TOKEN);
  });

  it("sendet nach der Abmeldung kein Token mehr", async () => {
    const attrappe = bildeApiNach({ "/api/abmeldung": {} });
    setzeCsrfToken(TOKEN);
    setzeCsrfToken(null);
    await api.POST("/api/abmeldung");
    expect(anfragen(attrappe)[0]!.headers.get(CSRF_HEADER)).toBeNull();
  });

  it("meldet eine abgelaufene Sitzung und vergisst das Token", async () => {
    const attrappe = bildeApiNach({ "/api/haushalt": antwort(401), "/api/abmeldung": {} });
    const abgelaufen = vi.fn();
    beiAbgelaufenerSitzung(abgelaufen);
    setzeCsrfToken(TOKEN);
    await api.GET("/api/haushalt");
    expect(abgelaufen).toHaveBeenCalledOnce();
    await api.POST("/api/abmeldung");
    expect(anfragen(attrappe)[1]!.headers.get(CSRF_HEADER)).toBeNull();
  });

  it("wertet eine fehlgeschlagene Anmeldung nicht als abgelaufene Sitzung", async () => {
    bildeApiNach({ "/api/anmeldung": antwort(401) });
    const abgelaufen = vi.fn();
    beiAbgelaufenerSitzung(abgelaufen);
    await api.POST("/api/anmeldung", { body: { anmeldename: "erika", passwort: "falsch" } });
    expect(abgelaufen).not.toHaveBeenCalled();
  });

  it("wertet ein fehlgeschlagenes Zurücksetzen nicht als abgelaufene Sitzung", async () => {
    bildeApiNach({ "/api/passwort-vergessen": antwort(401) });
    const abgelaufen = vi.fn();
    beiAbgelaufenerSitzung(abgelaufen);
    await api.POST("/api/passwort-vergessen", {
      body: { anmeldename: "erika", wiederherstellungsschluessel: "x", neues_passwort: "y" },
    });
    expect(abgelaufen).not.toHaveBeenCalled();
  });
});
