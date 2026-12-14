// SPDX-License-Identifier: AGPL-3.0-or-later
// Anmeldung mit Anmeldename und Passwort (Fachkonzept 11.1). Ein Fehlschlag sagt nie, ob der
// Name oder das Passwort nicht stimmt; die Meldung kommt unverändert vom Server.
import { useState, type FormEvent } from "react";

import { api, fehlertext, type Schemas } from "./api/client";
import { Meldung } from "./Meldung";

export function Anmeldung({
  angemeldet,
}: {
  angemeldet: (sitzung: Schemas["SitzungAusgabe"]) => void;
}) {
  const [anmeldename, setAnmeldename] = useState("");
  const [passwort, setPasswort] = useState("");
  const [fehler, setFehler] = useState<string | null>(null);
  const [sendet, setSendet] = useState(false);

  async function absenden(ereignis: FormEvent) {
    ereignis.preventDefault();
    setSendet(true);
    const { data, error } = await api.POST("/api/anmeldung", { body: { anmeldename, passwort } });
    setSendet(false);
    if (error || !data) {
      setPasswort("");
      setFehler(fehlertext(error));
      return;
    }
    angemeldet(data);
  }

  return (
    <section className="kern-stack">
      <h1 className="kern-heading-large">Anmelden</h1>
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
          <label className="kern-label" htmlFor="passwort">
            Passwort
          </label>
          <input
            id="passwort"
            type="password"
            className="kern-form-input__input"
            autoComplete="current-password"
            required
            value={passwort}
            onChange={(e) => setPasswort(e.target.value)}
          />
        </div>
        <div>
          <button type="submit" className="kern-btn kern-btn--primary" disabled={sendet}>
            <span className="kern-label">Anmelden</span>
          </button>
        </div>
      </form>
      <p className="kern-body">
        <a className="kern-link" href="#/passwort-vergessen">
          Passwort vergessen?
        </a>
      </p>
      <p className="kern-body">
        <a className="kern-link" href="#/einladung">
          Einladung annehmen
        </a>
      </p>
    </section>
  );
}
