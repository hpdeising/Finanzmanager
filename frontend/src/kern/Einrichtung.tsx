// SPDX-License-Identifier: AGPL-3.0-or-later
// Einrichtung des Haushalts beim ersten Start: Das Bundesland bestimmt die Feiertage für
// Fristen und Verjährung (Fachkonzept Kap. 5.4). Dazu kommt der erste Benutzer; danach ist er
// angemeldet (Fachkonzept 11.1, Entscheidung vom 08.12.2026: ein Benutzer je Haushalt in M8).
// Der Einmalcode aus dem Terminal belegt, dass hier die Person einrichtet, die installiert hat
// (Fachkonzept 11.1, 11.2); sonst könnte das jedes Gerät, das die Oberfläche erreicht.
import { useState, type FormEvent } from "react";

import { api, fehlertext, type Schemas } from "./api/client";
import { Meldung } from "./Meldung";

export const BUNDESLAENDER: ReadonlyArray<readonly [string, string]> = [
  ["BW", "Baden-Württemberg"],
  ["BY", "Bayern"],
  ["BE", "Berlin"],
  ["BB", "Brandenburg"],
  ["HB", "Bremen"],
  ["HH", "Hamburg"],
  ["HE", "Hessen"],
  ["MV", "Mecklenburg-Vorpommern"],
  ["NI", "Niedersachsen"],
  ["NW", "Nordrhein-Westfalen"],
  ["RP", "Rheinland-Pfalz"],
  ["SL", "Saarland"],
  ["SN", "Sachsen"],
  ["ST", "Sachsen-Anhalt"],
  ["SH", "Schleswig-Holstein"],
  ["TH", "Thüringen"],
];

export const PASSWORT_MINDESTLAENGE = 12;

export function Einrichtung({ fertig }: { fertig: (sitzung: Schemas["SitzungAusgabe"]) => void }) {
  const [einmalcode, setEinmalcode] = useState("");
  const [bundesland, setBundesland] = useState("");
  const [anmeldename, setAnmeldename] = useState("");
  const [passwort, setPasswort] = useState("");
  const [wiederholung, setWiederholung] = useState("");
  const [fehler, setFehler] = useState<string | null>(null);

  async function absenden(ereignis: FormEvent) {
    ereignis.preventDefault();
    if (passwort !== wiederholung) {
      setFehler("Die beiden Passwörter stimmen nicht überein.");
      return;
    }
    const { data, error } = await api.POST("/api/haushalt", {
      body: { bundesland, anmeldename, passwort, einmalcode },
    });
    if (error || !data) {
      setFehler(fehlertext(error));
      return;
    }
    fertig(data);
  }

  return (
    <section className="kern-stack">
      <h1 className="kern-heading-large">Willkommen</h1>
      <p className="kern-body">
        Bevor es losgeht: In welchem Bundesland wohnst du? Danach richten sich die Feiertage, wenn
        bei einem Ereignis kein Gericht erfasst ist. Außerdem legst du deinen Zugang an.
      </p>
      {fehler && <Meldung art="danger">{fehler}</Meldung>}
      <form onSubmit={(e) => void absenden(e)} className="kern-stack">
        <div className="kern-form-input">
          <label className="kern-label" htmlFor="einmalcode">
            Einmalcode
          </label>
          <div className="kern-hint" id="einmalcode-hinweis">
            Den Einmalcode zeigt install.sh am Ende im Terminal an (im Testbetrieb
            ausprobieren.sh). Er gilt nur für diese Einrichtung.
          </div>
          <input
            id="einmalcode"
            className="kern-form-input__input"
            autoComplete="off"
            autoCapitalize="characters"
            spellCheck={false}
            aria-describedby="einmalcode-hinweis"
            required
            maxLength={64}
            value={einmalcode}
            onChange={(e) => setEinmalcode(e.target.value)}
          />
        </div>
        <div className="kern-form-input">
          <label className="kern-label" htmlFor="bundesland">
            Bundesland
          </label>
          <div className="kern-form-input__select-wrapper">
            <select
              id="bundesland"
              className="kern-form-input__select"
              required
              value={bundesland}
              onChange={(e) => setBundesland(e.target.value)}
            >
              <option value="">Bitte wählen</option>
              {BUNDESLAENDER.map(([kuerzel, name]) => (
                <option key={kuerzel} value={kuerzel}>
                  {name}
                </option>
              ))}
            </select>
          </div>
        </div>
        <div className="kern-form-input">
          <label className="kern-label" htmlFor="anmeldename">
            Anmeldename
          </label>
          <input
            id="anmeldename"
            className="kern-form-input__input"
            autoComplete="username"
            required
            maxLength={100}
            value={anmeldename}
            onChange={(e) => setAnmeldename(e.target.value)}
          />
        </div>
        <div className="kern-form-input">
          <label className="kern-label" htmlFor="passwort">
            Passwort
          </label>
          <div className="kern-hint" id="passwort-hinweis">
            Mindestens {PASSWORT_MINDESTLAENGE} Zeichen. Ein Satz aus mehreren Wörtern ist
            leicht zu merken und schwer zu erraten.
          </div>
          <input
            id="passwort"
            type="password"
            className="kern-form-input__input"
            autoComplete="new-password"
            aria-describedby="passwort-hinweis"
            required
            minLength={PASSWORT_MINDESTLAENGE}
            maxLength={1024}
            value={passwort}
            onChange={(e) => setPasswort(e.target.value)}
          />
        </div>
        <div className="kern-form-input">
          <label className="kern-label" htmlFor="wiederholung">
            Passwort wiederholen
          </label>
          <input
            id="wiederholung"
            type="password"
            className="kern-form-input__input"
            autoComplete="new-password"
            required
            value={wiederholung}
            onChange={(e) => setWiederholung(e.target.value)}
          />
        </div>
        <div>
          <button type="submit" className="kern-btn kern-btn--primary">
            <span className="kern-label">Haushalt einrichten</span>
          </button>
        </div>
      </form>
    </section>
  );
}
