// SPDX-License-Identifier: AGPL-3.0-or-later
// Neue Sicherung nach neuem Passwort oder neuem Wiederherstellungsschlüssel (Fachkonzept 11.1,
// E-44): Der Kopf einer Sicherung trägt die Umschläge des DEK zum Zeitpunkt der Sicherung. Eine
// ältere Sicherung öffnet deshalb nur das damalige Geheimnis; mit dem neuen öffnet erst die
// nächste. Die Änderung hat einen Auftrag an den Dienst „sicherung“ angelegt; der Hinweis fragt
// dessen Stand ab, bis die Sicherung fertig oder gescheitert ist. Bleibt sie zu lange aus, rät
// er zu ./sichern.sh (unter Windows sichern.ps1). Die App zeigt den Hinweis, bis er geschlossen oder die Seite neu geladen
// wird.
import { useEffect, useState } from "react";

import { api } from "./api/client";
import { Meldung } from "./Meldung";
import { SichernBefehl } from "./SichernBefehl";

export const ALTE_SICHERUNGEN =
  "Ältere Sicherungen öffnen nur das damalige Passwort oder der damalige Wiederherstellungsschlüssel.";

/** Abstand zwischen zwei Abfragen und Frist bis zum Rat zu ./sichern.sh, in Millisekunden. */
export const ABSTAND = 2000;
export const FRIST = 120_000;

type Anzeige =
  | { art: "laeuft" }
  | { art: "fertig"; datei: string }
  | { art: "gescheitert"; grund: string | null };

export function SicherungFaellig({
  auftrag,
  schliessen,
  abstand = ABSTAND,
  frist = FRIST,
}: {
  auftrag: string | null;
  schliessen: () => void;
  abstand?: number;
  frist?: number;
}) {
  const [anzeige, setAnzeige] = useState<Anzeige>(
    auftrag ? { art: "laeuft" } : { art: "gescheitert", grund: null },
  );

  useEffect(() => {
    if (!auftrag) {
      return;
    }
    let aktiv = true;
    let zeitgeber: ReturnType<typeof setTimeout> | undefined;
    const ende = Date.now() + frist;
    async function frage(auftragId: string) {
      const { data } = await api.GET("/api/sicherungsauftraege/{auftrag_id}", {
        params: { path: { auftrag_id: auftragId } },
      });
      if (!aktiv) {
        return;
      }
      if (data?.status === "fertig" && data.datei) {
        setAnzeige({ art: "fertig", datei: data.datei });
      } else if (data?.status === "fehlgeschlagen") {
        setAnzeige({ art: "gescheitert", grund: data.fehler });
      } else if (!data || Date.now() >= ende) {
        setAnzeige({ art: "gescheitert", grund: null });
      } else {
        zeitgeber = setTimeout(() => void frage(auftragId), abstand);
      }
    }
    void frage(auftrag);
    return () => {
      aktiv = false;
      clearTimeout(zeitgeber);
    };
  }, [auftrag, abstand, frist]);

  return (
    <div className="kern-stack">
      {anzeige.art === "laeuft" && (
        <Meldung art="info">
          Der Finanzmanager legt jetzt eine neue Sicherung an. {ALTE_SICHERUNGEN}
        </Meldung>
      )}
      {anzeige.art === "fertig" && (
        <Meldung art="success">
          Der Finanzmanager hat eine neue Sicherung angelegt: <code>{anzeige.datei}</code>. Bewahre
          sie zusätzlich außerhalb dieses Rechners auf. {ALTE_SICHERUNGEN}
        </Meldung>
      )}
      {anzeige.art === "gescheitert" && (
        <Meldung art="warning">
          Der Finanzmanager konnte keine neue Sicherung anlegen.
          {anzeige.grund && ` ${anzeige.grund}`} Lege jetzt eine an: im Ordner des Finanzmanagers{" "}
          <SichernBefehl />. {ALTE_SICHERUNGEN}
        </Meldung>
      )}
      <div>
        <button type="button" className="kern-btn kern-btn--tertiary" onClick={schliessen}>
          <span className="kern-label">Hinweis schließen</span>
        </button>
      </div>
    </div>
  );
}
