// SPDX-License-Identifier: AGPL-3.0-or-later
// Wiederherstellungsschlüssel (Fachkonzept 11.1, E-42): Er öffnet die Dokumente, wenn das
// Passwort verloren ist. Der Server gibt ihn nur einmal heraus; die Oberfläche hält ihn nur im
// Arbeitsspeicher, nie im Speicher des Browsers. Bestätigt ist die Sicherung erst, wenn der
// Schlüssel noch einmal eingegeben wird (Kap. 11.2, Ablauf Schritt 6). Bis dahin zeigt die App
// keine andere Seite.
// Nach dem Update auf M9a ersetzt die erste Anmeldung den Schlüssel sofort (E-56). Die Seite sagt
// dann deutlich, dass der bisherige nur noch ältere Sicherungen öffnet. Jeder neue Schlüssel
// gilt erst nach der Bestätigung für neue Sicherungen; ein bisheriger öffnet weiter die älteren.
import { useState, type FormEvent } from "react";

import { api, fehlertext } from "./api/client";
import { Meldung } from "./Meldung";

/** Hinweis nach dem Update auf M9a (E-56). */
export const NACH_DEM_UPDATE =
  "Mit dem Update hat jede Person im Haushalt ein eigenes Schlüsselpaar bekommen. Deshalb gibt " +
  "es einen neuen Wiederherstellungsschlüssel. Dein bisheriger gilt ab sofort nicht mehr für " +
  "die Anmeldung; er öffnet nur noch ältere Sicherungen, die vor diesem Update entstanden sind. " +
  "Bewahre ihn auf, solange du eine dieser Sicherungen brauchen könntest.";

/** Passwort abfragen und einen neuen Schlüssel erzeugen; der alte gilt sofort nicht mehr. */
export function NeuerSchluessel({ erzeugt }: { erzeugt: (schluessel: string) => void }) {
  const [passwort, setPasswort] = useState("");
  const [fehler, setFehler] = useState<string | null>(null);
  const [sendet, setSendet] = useState(false);

  async function absenden(ereignis: FormEvent) {
    ereignis.preventDefault();
    setSendet(true);
    const { data, error } = await api.POST("/api/zugang/wiederherstellungsschluessel", {
      body: { passwort },
    });
    setSendet(false);
    setPasswort("");
    if (error || !data) {
      setFehler(fehlertext(error));
      return;
    }
    setFehler(null);
    erzeugt(data.wiederherstellungsschluessel);
  }

  return (
    <form onSubmit={(e) => void absenden(e)} className="kern-stack">
      {fehler && <Meldung art="danger">{fehler}</Meldung>}
      <div className="kern-form-input">
        <label className="kern-label" htmlFor="schluessel-passwort">
          Dein Passwort
        </label>
        <input
          id="schluessel-passwort"
          type="password"
          className="kern-form-input__input"
          autoComplete="current-password"
          required
          value={passwort}
          onChange={(e) => setPasswort(e.target.value)}
        />
      </div>
      <div>
        <button type="submit" className="kern-btn kern-btn--secondary" disabled={sendet}>
          <span className="kern-label">Neuen Wiederherstellungsschlüssel erzeugen</span>
        </button>
      </div>
    </form>
  );
}

export function Wiederherstellung({
  schluessel,
  bestaetigt,
  neu,
  umgestellt = false,
}: {
  schluessel: string | null;
  bestaetigt: (sicherungsauftrag: string | null) => void;
  neu: (schluessel: string) => void;
  /** Die Anmeldung hat eben die Schlüssel aus der Zeit vor M9a umgestellt (E-56). */
  umgestellt?: boolean;
}) {
  const [eingabe, setEingabe] = useState("");
  const [fehler, setFehler] = useState<string | null>(null);
  const [sendet, setSendet] = useState(false);

  async function absenden(ereignis: FormEvent) {
    ereignis.preventDefault();
    setSendet(true);
    const { data, error } = await api.POST(
      "/api/zugang/wiederherstellungsschluessel/bestaetigung",
      { body: { wiederherstellungsschluessel: eingabe } },
    );
    setSendet(false);
    if (!data) {
      setFehler(fehlertext(error));
      return;
    }
    bestaetigt(data.sicherungsauftrag ?? null);
  }

  if (schluessel === null) {
    return (
      <section className="kern-stack">
        <h1 className="kern-heading-large">Wiederherstellungsschlüssel</h1>
        <p className="kern-body">
          Die Sicherung deines Wiederherstellungsschlüssels ist noch nicht bestätigt. Der Server
          kennt den Schlüssel nicht im Klartext und kann ihn nicht noch einmal anzeigen. Erzeuge
          deshalb einen neuen. Der bisherige gilt dann nicht mehr für die Anmeldung und öffnet nur
          noch ältere Sicherungen. Ohne bestätigten Schlüssel geht es hier nicht weiter.
        </p>
        <NeuerSchluessel erzeugt={neu} />
      </section>
    );
  }

  return (
    <section className="kern-stack">
      <h1 className="kern-heading-large">Wiederherstellungsschlüssel sichern</h1>
      {umgestellt && <Meldung art="warning">{NACH_DEM_UPDATE}</Meldung>}
      <p className="kern-body">
        Mit diesem Schlüssel setzt du dein Passwort zurück, wenn du es vergessen hast. Ohne Passwort
        und ohne diesen Schlüssel sind deine Dokumente verloren; niemand kann sie wiederherstellen.
        Schreibe ihn auf oder drucke ihn aus und bewahre ihn getrennt vom Rechner auf. Er wird nur
        dieses eine Mal angezeigt. Erst nach der Bestätigung geht es weiter.
      </p>
      <p className="kern-body">Dein Wiederherstellungsschlüssel:</p>
      <p className="fm-schluessel">
        <code>{schluessel}</code>
      </p>
      {fehler && <Meldung art="danger">{fehler}</Meldung>}
      <form onSubmit={(e) => void absenden(e)} className="kern-stack">
        <div className="kern-form-input">
          <label className="kern-label" htmlFor="bestaetigung">
            Schlüssel zur Bestätigung eingeben
          </label>
          <div className="kern-hint" id="bestaetigung-hinweis">
            Gib den Schlüssel von deiner Abschrift ein, nicht durch Kopieren. Groß- und
            Kleinschreibung und Bindestriche zählen nicht.
          </div>
          <input
            id="bestaetigung"
            className="kern-form-input__input"
            autoComplete="off"
            spellCheck={false}
            aria-describedby="bestaetigung-hinweis"
            required
            value={eingabe}
            onChange={(e) => setEingabe(e.target.value)}
          />
        </div>
        <div>
          <button type="submit" className="kern-btn kern-btn--primary" disabled={sendet}>
            <span className="kern-label">Sicherung bestätigen</span>
          </button>
        </div>
      </form>
    </section>
  );
}
