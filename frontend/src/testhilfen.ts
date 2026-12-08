// SPDX-License-Identifier: AGPL-3.0-or-later
// Hilfen für Tests der Oberfläche: Antworten der Schnittstelle nachbilden, Barrieren prüfen.
import axe from "axe-core";
import { vi } from "vitest";

type Antworten = Record<string, unknown>;

/**
 * fetch ersetzen: "METHODE /pfad" oder "/pfad" (ohne Query) → JSON-Antwort; ein Schlüssel mit
 * Methode hat Vorrang. Ist der Wert eine Response, geht sie unverändert zurück (etwa eine
 * Datei oder ein Fehlerstatus). Unbekannte Pfade antworten mit 404. Liefert die Attrappe,
 * damit Tests die gesendeten Anfragen prüfen können.
 */
export function bildeApiNach(antworten: Antworten) {
  const attrappe = vi.fn((anfrage: Request) => {
    const pfad = new URL(anfrage.url).pathname;
    const koerper = antworten[`${anfrage.method} ${pfad}`] ?? antworten[pfad];
    if (koerper instanceof Response) {
      return Promise.resolve(koerper.clone());
    }
    const status = koerper === undefined ? 404 : 200;
    return Promise.resolve(
      new Response(JSON.stringify(koerper ?? { detail: "Nicht gefunden." }), {
        status,
        headers: { "Content-Type": "application/json" },
      }),
    );
  });
  vi.stubGlobal("fetch", attrappe);
  return attrappe;
}

/** Die gesendeten Anfragen mit Methode und Pfad, in der Reihenfolge des Sendens. */
export function anfragen(attrappe: ReturnType<typeof bildeApiNach>): Request[] {
  return attrappe.mock.calls.map(([anfrage]) => anfrage);
}

/** Verstöße gegen WCAG 2.1 A/AA laut axe-core; Farbkontraste prüft die Testumgebung nicht. */
export async function barrieren(element: Element): Promise<string[]> {
  const ergebnis = await axe.run(element, {
    runOnly: { type: "tag", values: ["wcag2a", "wcag2aa", "wcag21a", "wcag21aa"] },
    rules: { "color-contrast": { enabled: false } },
  });
  return ergebnis.violations.map((v) => `${v.id}: ${v.help}`);
}
