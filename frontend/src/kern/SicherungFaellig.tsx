// SPDX-License-Identifier: AGPL-3.0-or-later
// Hinweis nach neuem Passwort oder neuem Wiederherstellungsschlüssel (Fachkonzept 11.1, E-44):
// Der Kopf einer Sicherung trägt die Umschläge des DEK zum Zeitpunkt der Sicherung. Eine
// ältere Sicherung öffnet deshalb nur das damalige Geheimnis; mit dem neuen öffnet erst die
// nächste. Die App zeigt den Hinweis, bis er geschlossen oder die Seite neu geladen wird.
import { Meldung } from "./Meldung";

export const ALTE_SICHERUNGEN =
  "Ältere Sicherungen öffnen nur das damalige Passwort oder der damalige Wiederherstellungsschlüssel.";

export function SicherungFaellig({ schliessen }: { schliessen: () => void }) {
  return (
    <div className="kern-stack">
      <Meldung art="warning">
        Lege jetzt eine neue Sicherung an, im Testbetrieb mit <code>./sichern.sh</code>.{" "}
        {ALTE_SICHERUNGEN}
      </Meldung>
      <div>
        <button type="button" className="kern-btn kern-btn--tertiary" onClick={schliessen}>
          <span className="kern-label">Hinweis schließen</span>
        </button>
      </div>
    </div>
  );
}
