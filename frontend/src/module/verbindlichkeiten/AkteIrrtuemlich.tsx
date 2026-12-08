// SPDX-License-Identifier: AGPL-3.0-or-later
// Akte als irrtümlich angelegt schließen (Fachkonzept Kap. 6, E-46): Für eine Akte mit
// Buchungen, die es nie hätte geben sollen. Alle noch nicht stornierten Buchungen werden
// storniert, dann ist die Akte geschlossen und nimmt nichts mehr an. Vorher fragt die
// Oberfläche nach und nennt, wie viele Buchungen storniert werden.
import { useEffect, useRef, useState } from "react";

import { api, fehlertext, type Schemas } from "../../kern/api/client";
import { Meldung } from "../../kern/Meldung";

type Irrtuemlich = Schemas["IrrtuemlichAusgabe"];

/** Was die Rückfrage über die Stornos sagt. */
export function stornoText(stornos: number): string {
  if (stornos === 0) return "Alle Buchungen sind schon storniert.";
  return stornos === 1
    ? "1 Buchung wird storniert."
    : `${String(stornos)} Buchungen werden storniert.`;
}

export function AkteIrrtuemlich({
  akteId,
  glaeubigerName,
  irrtuemlich,
  fertig,
}: {
  akteId: string;
  glaeubigerName: string;
  irrtuemlich: Irrtuemlich;
  fertig: () => void;
}) {
  const [fragen, setFragen] = useState(false);
  const [fehler, setFehler] = useState<string | null>(null);
  const rueckfrage = useRef<HTMLDivElement>(null);

  useEffect(() => {
    if (fragen) rueckfrage.current?.focus();
  }, [fragen]);

  async function schliesse() {
    const { error } = await api.POST("/api/verbindlichkeiten/akten/{akte_id}/irrtuemlich", {
      params: { path: { akte_id: akteId } },
    });
    setFragen(false);
    if (error) {
      setFehler(fehlertext(error));
    } else {
      setFehler(null);
    }
    fertig();
  }

  return (
    <section aria-labelledby="akte-irrtuemlich" className="kern-stack">
      <h2 className="kern-heading-medium" id="akte-irrtuemlich">
        Irrtümlich angelegt
      </h2>
      {fehler && <Meldung art="danger">{fehler}</Meldung>}
      {!irrtuemlich.moeglich ? (
        <p className="kern-body">{irrtuemlich.grund}</p>
      ) : fragen ? (
        <div
          className="kern-stack"
          role="group"
          aria-labelledby="akte-irrtuemlich-frage"
          tabIndex={-1}
          ref={rueckfrage}
        >
          <Meldung art="warning">
            <span id="akte-irrtuemlich-frage">
              Akte „{glaeubigerName}“ als irrtümlich angelegt schließen?
            </span>{" "}
            {stornoText(irrtuemlich.stornos)} Die Buchungen bleiben sichtbar. Danach nimmt die Akte
            keine Ereignisse, Zahlungen und Bestandteile mehr an und erscheint nicht mehr in
            Aktenliste und Dashboard. Das lässt sich nicht rückgängig machen.
          </Meldung>
          <div className="fm-aktionen">
            <button
              type="button"
              className="kern-btn kern-btn--primary"
              onClick={() => void schliesse()}
            >
              <span className="kern-label">Stornieren und schließen</span>
            </button>
            <button
              type="button"
              className="kern-btn kern-btn--secondary"
              onClick={() => setFragen(false)}
            >
              <span className="kern-label">Abbrechen</span>
            </button>
          </div>
        </div>
      ) : (
        <>
          <p className="kern-body">
            Wurde diese Akte irrtümlich angelegt, lässt sie sich als irrtümlich angelegt schließen:
            Alle ihre Buchungen werden storniert, die Akte ist danach geschlossen, ohne Aufgaben,
            Fristen und Warnungen.
          </p>
          <div className="fm-aktionen">
            <button
              type="button"
              className="kern-btn kern-btn--secondary"
              onClick={() => setFragen(true)}
            >
              <span className="kern-label">Als irrtümlich angelegt schließen</span>
            </button>
          </div>
        </>
      )}
    </section>
  );
}
