// SPDX-License-Identifier: AGPL-3.0-or-later
// Client der JSON-Schnittstelle. Die Typen stammen aus openapi.json (npm run api:typen) und
// werden nie von Hand geschrieben (CLAUDE.md, Stack).
import createClient from "openapi-fetch";

import type { components, paths } from "./schema";

export type Schemas = components["schemas"];

export const api = createClient<paths>({
  baseUrl: window.location.origin,
  // Erst beim Aufruf nachschlagen, damit Tests fetch ersetzen können.
  fetch: (anfrage: Request) => globalThis.fetch(anfrage),
});

// Anmeldung (Fachkonzept 11.1): Das Sitzungscookie setzt und sendet der Browser selbst
// (HttpOnly). Jede Anfrage, die etwas ändert, trägt das CSRF-Token der Sitzung im Header.
export const CSRF_HEADER = "X-CSRF-Token";
const SICHERE_METHODEN = new Set(["GET", "HEAD", "OPTIONS"]);
// Antworten mit 401, die nicht „Sitzung abgelaufen“ bedeuten, sondern einen Fehlschlag der
// Anmeldung selbst.
const ANMELDEPFADE = new Set(["/api/anmeldung", "/api/passwort-vergessen"]);

let csrfToken: string | null = null;
let sitzungAbgelaufen: (() => void) | null = null;

/** CSRF-Token der aktuellen Sitzung; ``null`` nach der Abmeldung. */
export function setzeCsrfToken(token: string | null): void {
  csrfToken = token;
}

/** Wird aufgerufen, wenn der Server eine Anfrage mit 401 ablehnt (Sitzung abgelaufen). */
export function beiAbgelaufenerSitzung(rueckruf: (() => void) | null): void {
  sitzungAbgelaufen = rueckruf;
}

api.use({
  onRequest({ request }) {
    if (csrfToken && !SICHERE_METHODEN.has(request.method)) {
      request.headers.set(CSRF_HEADER, csrfToken);
    }
    return request;
  },
  onResponse({ request, response }) {
    const pfad = new URL(request.url).pathname;
    if (response.status === 401 && !ANMELDEPFADE.has(pfad)) {
      csrfToken = null;
      sitzungAbgelaufen?.();
    }
    return response;
  },
});

/** Lesbare Meldung aus einer Fehlerantwort von FastAPI. */
export function fehlertext(fehler: unknown): string {
  if (typeof fehler === "object" && fehler !== null && "detail" in fehler) {
    const detail = (fehler as { detail: unknown }).detail;
    if (typeof detail === "string") {
      return detail;
    }
    if (Array.isArray(detail)) {
      return detail
        .map((eintrag: unknown) =>
          typeof eintrag === "object" && eintrag !== null && "msg" in eintrag
            ? String((eintrag as { msg: unknown }).msg)
            : String(eintrag),
        )
        .join(" ");
    }
  }
  return "Die Anfrage ist fehlgeschlagen.";
}
