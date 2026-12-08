// SPDX-License-Identifier: AGPL-3.0-or-later
// Passwort vergessen (Fachkonzept 11.1, E-42): Anmeldename und Wiederherstellungsschlüssel
// setzen ein neues Passwort. Danach sind alle Sitzungen beendet und der Benutzer ist neu
// angemeldet. Die Sperre nach Fehlversuchen gilt auch hier; ein Fehlschlag sagt nie, was
// nicht stimmt.
import { useState, type FormEvent } from "react";

import { api, fehlertext, type Schemas } from "./api/client";
import { PASSWORT_MINDESTLAENGE } from "./Einrichtung";
import { Meldung } from "./Meldung";

export function PasswortVergessen({
  angemeldet,
}: {
  angemeldet: (sitzung: Schemas["SitzungAusgabe"]) => void;
}) {
  const [anmeldename, setAnmeldename] = useState("");
  const [schluessel, setSchluessel] = useState("");
  const [neu, setNeu] = useState("");
  const [wiederholung, setWiederholung] = useState("");
  const [fehler, setFehler] = useState<string | null>(null);
  const [sendet, setSendet] = useState(false);

  async function absenden(ereignis: FormEvent) {
    ereignis.preventDefault();
    if (neu !== wiederholung) {
      setFehler("Die beiden neuen Passwörter stimmen nicht überein.");
      return;
    }
    setSendet(true);
    const { data, error } = await api.POST("/api/passwort-vergessen", {
      body: { anmeldename, wiederherstellungsschluessel: schluessel, neues_passwort: neu },
    });
    setSendet(false);
    if (error || !data) {
      setSchluessel("");
      setFehler(fehlertext(error));
      return;
    }
    angemeldet(data);
  }

  return (
    <section className="kern-stack">
      <h1 className="kern-heading-large">Passwort vergessen</h1>
      <p className="kern-body">
        Mit deinem Wiederherstellungsschlüssel setzt du ein neues Passwort. Danach sind alle
        Sitzungen beendet, und du bist mit dem neuen Passwort angemeldet.
      </p>
      {fehler && <Meldung art="danger">{fehler}</Meldung>}
      <form onSubmit={(e) => void absenden(e)} className="kern-stack">
        <div className="kern-form-input">
          <label className="kern-label" htmlFor="anmeldename">
            Anmeldename
          </label>
          <input
            id="anmeldename"
            className="kern-form-input__input"
            autoComplete="username"
            required
            value={anmeldename}
            onChange={(e) => setAnmeldename(e.target.value)}
          />
        </div>
        <div className="kern-form-input">
          <label className="kern-label" htmlFor="wiederherstellungsschluessel">
            Wiederherstellungsschlüssel
          </label>
          <div className="kern-hint" id="wiederherstellungsschluessel-hinweis">
            Groß- und Kleinschreibung und Bindestriche zählen nicht.
          </div>
          <input
            id="wiederherstellungsschluessel"
            className="kern-form-input__input"
            autoComplete="off"
            spellCheck={false}
            aria-describedby="wiederherstellungsschluessel-hinweis"
            required
            value={schluessel}
            onChange={(e) => setSchluessel(e.target.value)}
          />
        </div>
        <div className="kern-form-input">
          <label className="kern-label" htmlFor="passwort-neu">
            Neues Passwort
          </label>
          <div className="kern-hint" id="passwort-neu-hinweis">
            Mindestens {PASSWORT_MINDESTLAENGE} Zeichen.
          </div>
          <input
            id="passwort-neu"
            type="password"
            className="kern-form-input__input"
            autoComplete="new-password"
            aria-describedby="passwort-neu-hinweis"
            required
            minLength={PASSWORT_MINDESTLAENGE}
            maxLength={1024}
            value={neu}
            onChange={(e) => setNeu(e.target.value)}
          />
        </div>
        <div className="kern-form-input">
          <label className="kern-label" htmlFor="passwort-wiederholung">
            Neues Passwort wiederholen
          </label>
          <input
            id="passwort-wiederholung"
            type="password"
            className="kern-form-input__input"
            autoComplete="new-password"
            required
            value={wiederholung}
            onChange={(e) => setWiederholung(e.target.value)}
          />
        </div>
        <div>
          <button type="submit" className="kern-btn kern-btn--primary" disabled={sendet}>
            <span className="kern-label">Passwort neu setzen</span>
          </button>
        </div>
      </form>
      <p className="kern-body">
        <a className="kern-link" href="#/">
          Zurück zur Anmeldung
        </a>
      </p>
    </section>
  );
}
