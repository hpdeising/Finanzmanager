// SPDX-License-Identifier: AGPL-3.0-or-later
// Akte löschen (Fachkonzept 4.5, E-45): Eine Akte ohne Buchungen ist endgültig löschbar, mit
// ihren Ereignissen, Wiedervorlagen und Dokumenten. Eine Akte mit Buchungen wird nur
// geschlossen. Vor dem Löschen fragt die Oberfläche nach und nennt, was verschwindet.
import { useEffect, useRef, useState } from "react";

import { api, fehlertext, type Schemas } from "../../kern/api/client";
import { Meldung } from "../../kern/Meldung";
import { EREIGNISTYP } from "./texte";

type Loeschung = Schemas["LoeschungAusgabe"];

/** Was mit der Akte verschwindet, als Aufzählung für die Rückfrage. */
export function wasVerschwindet(loeschung: Loeschung, glaeubigerName: string): string {
  const teile = ["die Akte mit ihren Angaben"];
  if (loeschung.ereignisse > 0) {
    teile.push(
      loeschung.ereignisse === 1 ? "1 Ereignis" : `${String(loeschung.ereignisse)} Ereignisse`,
    );
  }
  if (loeschung.dokumente > 0) {
    teile.push(
      loeschung.dokumente === 1
        ? "1 Dokument mit seiner Datei"
        : `${String(loeschung.dokumente)} Dokumente mit ihren Dateien`,
    );
  }
  if (loeschung.wiedervorlagen > 0) {
    // Vorschlag für den Wortlaut, den Henry entscheidet (M9b).
    teile.push(
      loeschung.wiedervorlagen === 1
        ? "1 Wiedervorlage"
        : `${String(loeschung.wiedervorlagen)} Wiedervorlagen`,
    );
  }
  if (loeschung.glaeubiger) {
    teile.push(`der Gläubiger „${glaeubigerName}“, den keine andere Akte nutzt`);
  }
  const letzter = teile.pop() ?? "";
  return teile.length > 0 ? `${teile.join(", ")} und ${letzter}` : letzter;
}

export function AkteLoeschen({
  akteId,
  glaeubigerName,
  loeschung,
}: {
  akteId: string;
  glaeubigerName: string;
  loeschung: Loeschung;
}) {
  const [fragen, setFragen] = useState(false);
  const [fehler, setFehler] = useState<string | null>(null);
  const rueckfrage = useRef<HTMLDivElement>(null);

  useEffect(() => {
    if (fragen) rueckfrage.current?.focus();
  }, [fragen]);

  async function loesche() {
    const { error } = await api.DELETE("/api/verbindlichkeiten/akten/{akte_id}", {
      params: { path: { akte_id: akteId } },
    });
    setFragen(false);
    if (error) {
      setFehler(fehlertext(error));
    } else {
      window.location.hash = "#/akten";
    }
  }

  return (
    <section aria-labelledby="akte-loeschen" className="kern-stack">
      <h2 className="kern-heading-medium" id="akte-loeschen">
        Akte löschen
      </h2>
      {fehler && <Meldung art="danger">{fehler}</Meldung>}
      {!loeschung.moeglich ? (
        <p className="kern-body">
          Diese Akte hat Buchungen. Sie lässt sich nicht löschen, nur schließen: mit dem Ereignis „
          {EREIGNISTYP.akte_geschlossen}“ unter „Ereignis erfassen“ oder, wenn sie irrtümlich
          angelegt wurde, als irrtümlich angelegt.
        </p>
      ) : fragen ? (
        <div
          className="kern-stack"
          role="group"
          aria-labelledby="akte-loeschen-frage"
          tabIndex={-1}
          ref={rueckfrage}
        >
          <Meldung art="warning">
            <span id="akte-loeschen-frage">Akte „{glaeubigerName}“ endgültig löschen?</span> Es
            verschwinden {wasVerschwindet(loeschung, glaeubigerName)}. In älteren Sicherungen bleibt
            sie bis zu deren Ablauf enthalten.
          </Meldung>
          <div className="fm-aktionen">
            <button
              type="button"
              className="kern-btn kern-btn--primary"
              onClick={() => void loesche()}
            >
              <span className="kern-label">Endgültig löschen</span>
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
            Diese Akte hat keine Buchungen und lässt sich endgültig löschen, etwa wenn sie
            irrtümlich angelegt wurde.
          </p>
          <div className="fm-aktionen">
            <button
              type="button"
              className="kern-btn kern-btn--secondary"
              onClick={() => setFragen(true)}
            >
              <span className="kern-label">Akte löschen</span>
            </button>
          </div>
        </>
      )}
    </section>
  );
}
