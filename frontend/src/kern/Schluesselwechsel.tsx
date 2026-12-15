// SPDX-License-Identifier: AGPL-3.0-or-later
// Schlüsselwechsel nach dem Entfernen einer Person (Fachkonzept 11.1, E-52): Der DEK steht nur in
// einer Anfrage eines angemeldeten Benutzers zur Verfügung; deshalb treibt die Oberfläche den
// Wechsel in Abschnitten an und zeigt, wie viele Dokumente und verschlüsselte Texte (E-62) noch
// offen sind. Bricht er ab (Seite geschlossen, Server nicht erreichbar), setzt ihn die nächste
// Anmeldung eines verbleibenden Benutzers fort. Fehlt der Speicherort der Dokumente, antwortet der Server mit 503 und ändert
// nichts; dann sagt die Anzeige das in eigenen Worten, ohne Pfade, und wartet auf einen neuen
// Versuch. Ebenso, wenn der Server nicht antwortet. Ist alles neu verschlüsselt, legt der
// Server einen Sicherungsauftrag an; den meldet die Anzeige der App (E-44).
import { useCallback, useEffect, useRef, useState } from "react";

import { api, fehlertext } from "./api/client";
import { Meldung } from "./Meldung";

/** Pause zwischen zwei Abschnitten in Millisekunden. */
export const PAUSE = 200;

/** Antwort 503: Die Dokumente sind nicht erreichbar; der Server hat nichts geändert. */
export const DOKUMENTE_NICHT_ERREICHBAR =
  "Die Dokumente sind gerade nicht erreichbar. Geändert wurde nichts. Prüfe, ob der " +
  "Finanzmanager vollständig gestartet ist, und versuche es dann erneut.";

export const SERVER_NICHT_ERREICHBAR =
  "Der Server antwortet nicht. Geändert wurde nichts. Versuche es gleich noch einmal.";

type Offen = { dokumente: number; texte: number };

type Anzeige = { art: "laeuft"; offen: Offen | null } | { art: "wartet"; grund: string };

function anzahl(zahl: number, eins: string, mehrere: string): string {
  return `${zahl} ${zahl === 1 ? eins : mehrere}`;
}

/** Was noch offen ist. Texte nennt die Anzeige nur, solange welche offen sind.
 *  Vorschlag für den Wortlaut, den Henry entscheidet (M9b): „Noch 2 Dokumente und 3 Texte.“ */
export function offenText({ dokumente, texte }: Offen): string {
  const teile = [anzahl(dokumente, "Dokument", "Dokumente")];
  if (texte > 0) {
    teile.push(anzahl(texte, "Text", "Texte"));
  }
  return `Noch ${teile.join(" und ")}.`;
}

export function Schluesselwechsel({
  fertig,
  pause = PAUSE,
}: {
  fertig: (sicherungsauftrag: string | null) => void;
  pause?: number;
}) {
  const [anzeige, setAnzeige] = useState<Anzeige>({ art: "laeuft", offen: null });
  const [versuch, setVersuch] = useState(0);
  const aktiv = useRef(true);

  const weiter = useCallback(async () => {
    for (;;) {
      let antwort;
      try {
        antwort = await api.POST("/api/schluesselwechsel/abschnitt");
      } catch {
        if (aktiv.current) {
          setAnzeige({ art: "wartet", grund: SERVER_NICHT_ERREICHBAR });
        }
        return;
      }
      if (!aktiv.current) {
        return;
      }
      const { data, error, response } = antwort;
      if (!data) {
        setAnzeige({
          art: "wartet",
          grund: response.status === 503 ? DOKUMENTE_NICHT_ERREICHBAR : fehlertext(error),
        });
        return;
      }
      if (!data.laeuft) {
        fertig(data.sicherungsauftrag ?? null);
        return;
      }
      setAnzeige({
        art: "laeuft",
        offen: { dokumente: data.offene_dokumente, texte: data.offene_texte },
      });
      await new Promise((weiterMachen) => setTimeout(weiterMachen, pause));
      if (!aktiv.current) {
        return;
      }
    }
  }, [fertig, pause]);

  useEffect(() => {
    aktiv.current = true;
    void weiter();
    return () => {
      aktiv.current = false;
    };
  }, [weiter, versuch]);

  if (anzeige.art === "wartet") {
    return (
      <section className="kern-stack" aria-label="Schlüsselwechsel">
        <Meldung art="warning">Der Schlüsselwechsel wartet. {anzeige.grund}</Meldung>
        <div>
          <button
            type="button"
            className="kern-btn kern-btn--secondary"
            onClick={() => {
              setAnzeige({ art: "laeuft", offen: null });
              setVersuch((v) => v + 1);
            }}
          >
            <span className="kern-label">Erneut versuchen</span>
          </button>
        </div>
      </section>
    );
  }
  return (
    <section className="kern-stack" aria-label="Schlüsselwechsel">
      <Meldung art="info">
        {/* Vorschlag für den Wortlaut, den Henry entscheidet (M9b): „Dokumente und Texte“. */}
        Nach dem Entfernen einer Person verschlüsselt der Finanzmanager alle Dokumente und Texte mit
        einem neuen Schlüssel.{" "}
        {anzeige.offen === null ? "Das läuft gerade." : offenText(anzeige.offen)} Bitte die Seite
        offen lassen; bricht es ab, geht es bei der nächsten Anmeldung weiter.
      </Meldung>
    </section>
  );
}
