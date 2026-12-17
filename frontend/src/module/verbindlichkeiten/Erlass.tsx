// SPDX-License-Identifier: AGPL-3.0-or-later
// Vorschlag, den Rest zu erlassen (Fachkonzept Kap. 6, E-58): Ist der Betrag eines vereinbarten
// Vergleichs bezahlt, schlägt das Programm vor, den Rest zu erlassen. Gebucht wird der Erlass nur,
// wenn der Nutzer ihn ausdrücklich mit einem Datum erfasst; von selbst geschieht nichts.
// Vorschlag für den Wortlaut, den Henry entscheidet (M9b): alle neuen Texte dieser Datei.
import { useState, type FormEvent } from "react";

import { api, fehlertext } from "../../kern/api/client";
import { Meldung } from "../../kern/Meldung";

export function ErlassVorschlag({
  akteId,
  stichtag,
  bearbeiten,
  fertig,
}: {
  akteId: string;
  stichtag: string;
  bearbeiten: boolean;
  fertig: () => void;
}) {
  const [datum, setDatum] = useState(stichtag);
  const [fehler, setFehler] = useState<string | null>(null);

  async function erlassen(ereignis: FormEvent) {
    ereignis.preventDefault();
    const { error } = await api.POST("/api/verbindlichkeiten/akten/{akte_id}/ereignisse", {
      params: { path: { akte_id: akteId } },
      body: { typ: "erlass", datum, umfang: "rest" },
    });
    if (error) {
      setFehler(fehlertext(error));
      return;
    }
    setFehler(null);
    fertig();
  }

  return (
    <div className="kern-stack">
      <Meldung art="info">
        Der Betrag des Vergleichs ist bezahlt. Vorschlag: den Rest erlassen. Gebucht wird der Erlass
        erst, wenn Sie ihn hier oder als Ereignis erfassen.
      </Meldung>
      {bearbeiten && (
        <form onSubmit={(e) => void erlassen(e)} className="kern-stack" aria-label="Rest erlassen">
          {fehler && <Meldung art="danger">{fehler}</Meldung>}
          <div className="fm-formular">
            <div className="kern-form-input">
              <label className="kern-label" htmlFor="erlass-datum">
                Tag des Erlasses
              </label>
              <input
                id="erlass-datum"
                type="date"
                className="kern-form-input__input"
                required
                value={datum}
                onChange={(e) => setDatum(e.target.value)}
              />
            </div>
            <div className="fm-formular__absenden">
              <button type="submit" className="kern-btn kern-btn--secondary">
                <span className="kern-label">Rest erlassen</span>
              </button>
            </div>
          </div>
        </form>
      )}
    </div>
  );
}
