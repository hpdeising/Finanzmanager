// SPDX-License-Identifier: AGPL-3.0-or-later
// Eigener Zugang (Fachkonzept 11.1, E-42): Passwort ändern und einen neuen
// Wiederherstellungsschlüssel erzeugen. Ein neues Passwort beendet alle Sitzungen; diese
// bekommt eine neue, deren CSRF-Token die App übernimmt. Darunter die
// Einrichtung des Chats in der Akte (M9d) und der Zugang für Sprachmodelle (M9c).
import { useState, type FormEvent } from "react";

import { api, fehlertext, type Schemas } from "./api/client";
import { ChatZugang } from "./ChatZugang";
import { PASSWORT_MINDESTLAENGE } from "./Einrichtung";
import { Meldung } from "./Meldung";
import { SprachmodellZugang } from "./SprachmodellZugang";
import { NeuerSchluessel } from "./Wiederherstellung";

export function Zugang({
  geaendert,
  neuerSchluessel,
}: {
  geaendert: (sitzung: Schemas["SitzungAusgabe"]) => void;
  neuerSchluessel: (schluessel: string) => void;
}) {
  const [passwort, setPasswort] = useState("");
  const [neu, setNeu] = useState("");
  const [wiederholung, setWiederholung] = useState("");
  const [fehler, setFehler] = useState<string | null>(null);
  const [erledigt, setErledigt] = useState(false);
  const [sendet, setSendet] = useState(false);

  async function absenden(ereignis: FormEvent) {
    ereignis.preventDefault();
    setErledigt(false);
    if (neu !== wiederholung) {
      setFehler("Die beiden neuen Passwörter stimmen nicht überein.");
      return;
    }
    setSendet(true);
    const { data, error } = await api.POST("/api/zugang/passwort", {
      body: { passwort, neues_passwort: neu },
    });
    setSendet(false);
    setPasswort("");
    if (error || !data) {
      setFehler(fehlertext(error));
      return;
    }
    setFehler(null);
    setNeu("");
    setWiederholung("");
    setErledigt(true);
    geaendert(data);
  }

  return (
    <section className="kern-stack">
      <h1 className="kern-heading-large">Zugang</h1>
      <div className="fm-spalten fm-spalten--gleich">
        <div className="kern-stack">
          <h2 className="kern-heading-medium">Passwort ändern</h2>
          <p className="kern-body">
            Danach sind alle anderen Sitzungen beendet, auch auf anderen Geräten.
          </p>
          {fehler && <Meldung art="danger">{fehler}</Meldung>}
          {erledigt && <Meldung art="success">Das Passwort ist geändert.</Meldung>}
          <form onSubmit={(e) => void absenden(e)} className="kern-stack">
            <div className="kern-form-input">
              <label className="kern-label" htmlFor="passwort-bisher">
                Bisheriges Passwort
              </label>
              <input
                id="passwort-bisher"
                type="password"
                className="kern-form-input__input"
                autoComplete="current-password"
                required
                value={passwort}
                onChange={(e) => setPasswort(e.target.value)}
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
                <span className="kern-label">Passwort ändern</span>
              </button>
            </div>
          </form>
        </div>
        <div className="kern-stack">
          <h2 className="kern-heading-medium">Wiederherstellungsschlüssel</h2>
          <p className="kern-body">
            Hast du den Schlüssel verloren oder hat ihn jemand anderes gesehen, erzeuge einen neuen. Der
            bisherige gilt dann sofort nicht mehr für die Anmeldung; ältere Sicherungen öffnet er
            weiter.
          </p>
          <NeuerSchluessel erzeugt={neuerSchluessel} />
        </div>
      </div>
      <ChatZugang />
      <SprachmodellZugang />
    </section>
  );
}
