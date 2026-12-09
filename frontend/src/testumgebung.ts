// SPDX-License-Identifier: AGPL-3.0-or-later
// Gilt für alle Tests (vite.config.ts, test.setupFiles).
//
// Eine Komponente kann nach dem Ende eines Tests noch anfragen, etwa die Dokumente einer Akte,
// die erst nach der Akte laden. Dann hat vi.unstubAllGlobals() die Attrappe aus bildeApiNach
// schon entfernt; mit dem fetch der Testumgebung ginge die Anfrage ins Netz und scheiterte als
// unbehandelter Fehler, der den ganzen Lauf rot macht, obwohl alle Tests bestehen. Deshalb ist
// schon das ursprüngliche fetch eine Attrappe, die mit 503 antwortet und nie ins Netz geht.
// Gesetzt wird es direkt, nicht mit vi.stubGlobal: So kehrt vi.unstubAllGlobals() genau hierher
// zurück, ohne Lücke zwischen zwei Haken.
const ohneNetz: typeof fetch = () =>
  Promise.resolve(
    new Response(JSON.stringify({ detail: "Außerhalb eines Tests gibt es kein Netz." }), {
      status: 503,
      headers: { "Content-Type": "application/json" },
    }),
  );

globalThis.fetch = ohneNetz;
