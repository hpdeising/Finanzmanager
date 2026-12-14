// SPDX-License-Identifier: AGPL-3.0-or-later
// Einladung annehmen (Fachkonzept 11.1, E-51), ohne Anmeldung erreichbar: Mit dem Code vom
// Verwalter legt die Person Anmeldename und Passwort fest und ist danach angemeldet. Den
// Wiederherstellungsschlüssel zeigt danach die App einmal; bis zur Bestätigung zeigt sie nichts
// anderes (E-42). Ein falscher oder abgelaufener Code antwortet immer gleich; die Meldung kommt
// unverändert vom Server. Der Code bleibt nur im Formular, nie im Speicher des Browsers.
import { useState, type FormEvent } from "react";

import { api, fehlertext, type Schemas } from "./api/client";
import { PASSWORT_MINDESTLAENGE } from "./Einrichtung";
import { Meldung } from "./Meldung";

export function EinladungAnnehmen({
  angemeldet,
}: {
  angemeldet: (sitzung: Schemas["SitzungAusgabe"]) => void;
}) {
  const [einladungscode, setEinladungscode] = useState("");
  const [anmeldename, setAnmeldename] = useState("");
  const [passwort, setPasswort] = useState("");
  const [wiederholung, setWiederholung] = useState("");
  const [fehler, setFehler] = useState<string | null>(null);
  const [sendet, setSendet] = useState(false);

  async function absenden(ereignis: FormEvent) {
    ereignis.preventDefault();
    if (passwort !== wiederholung) {
      setFehler("Die beiden Passwörter stimmen nicht überein.");
      return;
    }
    setSendet(true);
    const { data, error } = await api.POST("/api/einladung/annahme", {
      body: { einladungscode, anmeldename, passwort },
    });
    setSendet(false);
    if (error || !data) {
      setFehler(fehlertext(error));
      return;
    }
    angemeldet(data);
  }

  return (
    <section className="kern-stack">
      <h1 className="kern-heading-large">Einladung annehmen</h1>
      <p className="kern-body">
        Den Einladungscode bekommst du von der Person, die den Haushalt verwaltet. Mit ihm legst du
        deinen eigenen Zugang an.
      </p>
      {fehler && <Meldung art="danger">{fehler}</Meldung>}
      <form onSubmit={(e) => void absenden(e)} className="kern-stack">
        <div className="kern-form-input">
          <label className="kern-label" htmlFor="einladungscode">
            Einladungscode
          </label>
          <div className="kern-hint" id="einladungscode-hinweis">
            Groß- und Kleinschreibung, Leerzeichen und Bindestriche zählen nicht. Der Code gilt
            einmal und 24 Stunden.
          </div>
          <input
            id="einladungscode"
            className="kern-form-input__input"
            autoComplete="off"
            autoCapitalize="characters"
            spellCheck={false}
            aria-describedby="einladungscode-hinweis"
            required
            maxLength={64}
            value={einladungscode}
            onChange={(e) => setEinladungscode(e.target.value)}
          />
        </div>
        <div className="kern-form-input">
          <label className="kern-label" htmlFor="einladung-anmeldename">
            Anmeldename
          </label>
          <input
            id="einladung-anmeldename"
            className="kern-form-input__input"
            autoComplete="username"
            required
            maxLength={100}
            value={anmeldename}
            onChange={(e) => setAnmeldename(e.target.value)}
          />
        </div>
        <div className="kern-form-input">
          <label className="kern-label" htmlFor="einladung-passwort">
            Passwort
          </label>
          <div className="kern-hint" id="einladung-passwort-hinweis">
            Mindestens {PASSWORT_MINDESTLAENGE} Zeichen. Ein Satz aus mehreren Wörtern ist leicht zu
            merken und schwer zu erraten.
          </div>
          <input
            id="einladung-passwort"
            type="password"
            className="kern-form-input__input"
            autoComplete="new-password"
            aria-describedby="einladung-passwort-hinweis"
            required
            minLength={PASSWORT_MINDESTLAENGE}
            maxLength={1024}
            value={passwort}
            onChange={(e) => setPasswort(e.target.value)}
          />
        </div>
        <div className="kern-form-input">
          <label className="kern-label" htmlFor="einladung-wiederholung">
            Passwort wiederholen
          </label>
          <input
            id="einladung-wiederholung"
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
            <span className="kern-label">Zugang anlegen</span>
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
