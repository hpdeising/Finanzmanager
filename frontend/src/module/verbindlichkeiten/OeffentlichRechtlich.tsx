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
      {/* Wortlaut nach E-59; Vorschlag. */}
      <p className="fm-klein fm-leise">
        Für eine öffentlich-rechtliche Forderung berechnet das Programm weder Verjährung noch
        Rechtsbehelfsfristen, sondern zeigt einen Hinweis. Zinsen, Anrechnung und Restschuld
        rechnet es wie bei jeder Akte.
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
