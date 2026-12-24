// SPDX-License-Identifier: AGPL-3.0-or-later
// „Andere dürfen diese Akte mit einem Sprachmodell besprechen“ (Fachkonzept 11.1, E-66). Nur der
// Eigentümer sieht und ändert die Einstellung, und nur, wenn es im Haushalt weitere Personen
// gibt. Sie gilt für den Chat in der Akte und für den MCP-Server, in jeder Betriebsart.
import { useEffect, useState } from "react";

import { api, fehlertext } from "../../kern/api/client";
import { Meldung } from "../../kern/Meldung";

export function SprachmodellErlaubnis({
  akteId,
  wert,
  fertig,
}: {
  akteId: string;
  wert: boolean;
  fertig: () => void;
}) {
  const [mehrere, setMehrere] = useState(false);
  const [fehler, setFehler] = useState<string | null>(null);
  const [sendet, setSendet] = useState(false);

  useEffect(() => {
    void api.GET("/api/benutzer").then(({ data }) => setMehrere((data?.length ?? 0) > 1));
  }, []);

  if (!mehrere) {
    return null;
  }

  async function setze(andere: boolean) {
    setSendet(true);
    const { error } = await api.PUT("/api/verbindlichkeiten/akten/{akte_id}/sprachmodell", {
      params: { path: { akte_id: akteId } },
      body: { andere },
    });
    setSendet(false);
    setFehler(error ? fehlertext(error) : null);
    fertig();
  }

  return (
    <section aria-labelledby="sprachmodell-andere" className="kern-stack">
      <h2 className="kern-heading-medium" id="sprachmodell-andere">
        Sprachmodelle anderer Personen
      </h2>
      {fehler && <Meldung art="danger">{fehler}</Meldung>}
      <div className="kern-form-check">
        <input
          id="sm-andere"
          type="checkbox"
          className="kern-form-check__checkbox"
          checked={wert}
          disabled={sendet}
          aria-describedby="sm-andere-hinweis"
          onChange={(e) => void setze(e.target.checked)}
        />
        <label className="kern-label" htmlFor="sm-andere">
          Andere dürfen diese Akte mit einem Sprachmodell besprechen
        </label>
      </div>
      <p className="fm-klein fm-leise" id="sm-andere-hinweis">
        Das gilt für Personen, die diese Akte sehen dürfen, im Chat und über den Zugang für
        Sprachmodelle (MCP). Die Daten der Akte gehen dann an den Anbieter, den die andere Person
        gewählt hat. Du selbst brauchst diese Erlaubnis nicht.
      </p>
    </section>
  );
}
