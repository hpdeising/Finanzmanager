// SPDX-License-Identifier: AGPL-3.0-or-later
// Kennzeichen „öffentlich-rechtlich“ an der Akte setzen oder entfernen (Fachkonzept E-59, P-26).
// Für eine solche Akte rechnet das Programm keine Fristen und keine Verjährung; den Hinweis dazu
// liefert die Schnittstelle.
import { useState } from "react";

import { api, fehlertext } from "../../kern/api/client";
import { Meldung } from "../../kern/Meldung";

export function OeffentlichRechtlich({
  akteId,
  wert,
  bearbeiten,
  fertig,
}: {
  akteId: string;
  wert: boolean;
  bearbeiten: boolean;
  fertig: () => void;
}) {
  const [fehler, setFehler] = useState<string | null>(null);
  if (!bearbeiten) {
    return null;
  }

  async function umschalten() {
    setFehler(null);
    const { error } = await api.PUT(
      "/api/verbindlichkeiten/akten/{akte_id}/oeffentlich-rechtlich",
      { params: { path: { akte_id: akteId } }, body: { oeffentlich_rechtlich: !wert } },
    );
    if (error) {
      setFehler(fehlertext(error));
      return;
    }
    fertig();
  }

  return (
    <section aria-labelledby="oeffentlich-rechtlich" className="kern-stack">
      <h2 className="kern-heading-medium" id="oeffentlich-rechtlich">
        Öffentlich-rechtliche Forderung
      </h2>
      {/* Nach E-59 und Kap. 5.4, 9; Vorschlag. Der Satz gilt für beide Einstellungen von P-26
          (nur_hinweis, wie_jede_akte) und entscheidet den Prüfpunkt nicht. */}
      <p className="fm-klein fm-leise">
        Für eine öffentlich-rechtliche Forderung zeigt das Programm je nach Einstellung statt
        Verjährung und Rechtsbehelfsfristen einen Hinweis oder berechnet beide wie bei jeder
        Akte. Zinsen, Anrechnung und Restschuld rechnet es immer wie bei jeder Akte.
      </p>
      {fehler && <Meldung art="danger">{fehler}</Meldung>}
      <div>
        <button
          type="button"
          className="kern-btn kern-btn--secondary"
          onClick={() => void umschalten()}
        >
          <span className="kern-label">
            {wert
              ? "Kennzeichen „öffentlich-rechtlich“ entfernen"
              : "Als öffentlich-rechtlich kennzeichnen"}
          </span>
        </button>
      </div>
    </section>
  );
}
