// SPDX-License-Identifier: AGPL-3.0-or-later
// Haushalt (Fachkonzept 11.1, Rechte; E-51, E-53): Betriebsart, die aktiven Personen und für
// Verwalter die Einladungen. Jeder angemeldete Benutzer sieht die Liste der Personen; einladen
// und Einladungen zurückziehen darf nur ein Verwalter. Lädt er die zweite Person ein, wählt er
// dabei die Betriebsart, nicht im Installer (E-53).
// Der Einladungscode steht nur in der Antwort, die ihn erzeugt hat; die Seite hält ihn nur im
// Arbeitsspeicher, bis sie verlassen wird, nie im Speicher des Browsers.
// Entfernen, Freigaben und der Wechsel der Betriebsart folgen in einem eigenen Schritt.
import { useCallback, useEffect, useState, type FormEvent } from "react";

import { api, fehlertext, type Schemas } from "./api/client";
import { formatiereZeitpunkt } from "./datum";
import { Meldung } from "./Meldung";

type Betriebsart = Schemas["HaushaltAusgabe"]["betriebsart"];
type Gewaehlt = Exclude<Betriebsart, "einzel">;

export const BETRIEBSART: Record<Betriebsart, string> = {
  einzel: "Eine Person",
  haushalt_gemeinsam: "Gemeinsam",
  haushalt_getrennt: "Getrennt",
};

export const BETRIEBSART_TEXT: Record<Betriebsart, string> = {
  einzel: "Im Haushalt gibt es nur dich.",
  haushalt_gemeinsam: "Alle Personen sehen und bearbeiten alle Akten.",
  haushalt_getrennt:
    "Jede Person sieht nur ihre eigenen Akten und die, die ihr jemand freigegeben hat.",
};

/**
 * Grenze der Trennung (P-21). Vorschlag für den Wortlaut, den Henry entscheidet (Fachkonzept
 * 11.1, Rechte); hier in der Anrede der Oberfläche.
 */
export const GRENZE_DER_TRENNUNG =
  "Andere Personen sehen deine Akten in der Oberfläche nicht. Wer den Rechner verwaltet oder " +
  "eine Sicherung öffnen kann, sieht alle Daten des Haushalts.";

const WAHL: ReadonlyArray<readonly [Gewaehlt, string]> = [
  [
    "haushalt_gemeinsam",
    "Gemeinsam: Alle Personen sehen und bearbeiten alle Akten. Später lässt sich der Haushalt " +
      "noch auf „getrennt“ umstellen.",
  ],
  [
    "haushalt_getrennt",
    "Getrennt: Jede Person sieht nur ihre eigenen Akten und die, die ihr jemand freigibt. " +
      "Zurück auf „gemeinsam“ geht es danach nicht.",
  ],
];

type Neu = Schemas["NeueEinladungAusgabe"];

function Einladen({
  einzel,
  eingeladen,
}: {
  einzel: boolean;
  eingeladen: (einladung: Neu) => void;
}) {
  const [betriebsart, setBetriebsart] = useState<Gewaehlt | null>(null);
  const [fehler, setFehler] = useState<string | null>(null);
  const [sendet, setSendet] = useState(false);

  async function absenden(ereignis: FormEvent) {
    ereignis.preventDefault();
    if (einzel && betriebsart === null) {
      setFehler("Bitte wähle, wie ihr den Haushalt nutzen wollt.");
      return;
    }
    setSendet(true);
    const { data, error } = await api.POST("/api/einladungen", {
      body: einzel ? { betriebsart } : {},
    });
    setSendet(false);
    if (error || !data) {
      setFehler(fehlertext(error));
      return;
    }
    setFehler(null);
    setBetriebsart(null);
    eingeladen(data);
  }

  return (
    <form onSubmit={(e) => void absenden(e)} className="kern-stack">
      {fehler && <Meldung art="danger">{fehler}</Meldung>}
      {einzel && (
        <fieldset className="kern-fieldset">
          <legend className="kern-label">Wie wollt ihr den Haushalt nutzen?</legend>
          <div className="kern-fieldset__body kern-stack">
            <p className="kern-body">
              Das gilt ab der Annahme der Einladung für alle Akten. Akten, die es schon gibt,
              bleiben deine.
            </p>
            {WAHL.map(([wert, text]) => (
              <div className="kern-form-check" key={wert}>
                <input
                  id={`h-betriebsart-${wert}`}
                  type="radio"
                  name="betriebsart"
                  className="kern-form-check__radio"
                  checked={betriebsart === wert}
                  onChange={() => setBetriebsart(wert)}
                />
                <label className="kern-label" htmlFor={`h-betriebsart-${wert}`}>
                  {text}
                </label>
              </div>
            ))}
            {betriebsart === "haushalt_getrennt" && (
              <Meldung art="info">{GRENZE_DER_TRENNUNG}</Meldung>
            )}
          </div>
        </fieldset>
      )}
      <div>
        <button type="submit" className="kern-btn kern-btn--primary" disabled={sendet}>
          <span className="kern-label">Einladung erzeugen</span>
        </button>
      </div>
    </form>
  );
}

function NeueEinladung({ einladung }: { einladung: Neu }) {
  return (
    <div className="kern-stack" role="status">
      <h3 className="kern-heading-small">Einladungscode</h3>
      <p className="fm-schluessel">
        <code>{einladung.einladungscode}</code>
      </p>
      <p className="kern-body">
        Gib den Code der Person selbst, nicht per E-Mail oder Chat. Sie öffnet diese Seite auf ihrem
        Gerät, wählt bei der Anmeldung „Einladung annehmen“ und legt Anmeldename und Passwort fest.
        Der Code gilt einmal und bis {formatiereZeitpunkt(einladung.gueltig_bis)}. Er wird nur jetzt
        angezeigt.
      </p>
    </div>
  );
}

function OffeneEinladungen({
  einladungen,
  zurueckgezogen,
}: {
  einladungen: Schemas["EinladungAusgabe"][];
  zurueckgezogen: () => void;
}) {
  const [fehler, setFehler] = useState<string | null>(null);

  async function ziehZurueck(id: string) {
    const { error } = await api.DELETE("/api/einladungen/{einladung_id}", {
      params: { path: { einladung_id: id } },
    });
    setFehler(error ? fehlertext(error) : null);
    zurueckgezogen();
  }

  if (einladungen.length === 0) {
    return <p className="kern-body">Keine offenen Einladungen.</p>;
  }
  return (
    <div className="kern-stack">
      {fehler && <Meldung art="danger">{fehler}</Meldung>}
      <div className="kern-table-responsive">
        <table className="kern-table">
          <caption className="kern-sr-only">Offene Einladungen</caption>
          <thead className="kern-table__header">
            <tr>
              <th scope="col">Erzeugt am</th>
              <th scope="col">Gültig bis</th>
              <th scope="col">Betriebsart</th>
              <th scope="col">
                <span className="kern-sr-only">Aktion</span>
              </th>
            </tr>
          </thead>
          <tbody className="kern-table__body">
            {einladungen.map((e) => (
              <tr key={e.id}>
                <td className="kern-table__cell">{formatiereZeitpunkt(e.angelegt_am)}</td>
                <td className="kern-table__cell">{formatiereZeitpunkt(e.gueltig_bis)}</td>
                <td className="kern-table__cell">
                  {e.betriebsart ? BETRIEBSART[e.betriebsart] : "–"}
                </td>
                <td className="kern-table__cell">
                  <button
                    type="button"
                    className="kern-btn kern-btn--tertiary"
                    onClick={() => void ziehZurueck(e.id)}
                  >
                    <span className="kern-label">
                      Zurückziehen
                      <span className="kern-sr-only">
                        {" "}
                        (Einladung vom {formatiereZeitpunkt(e.angelegt_am)})
                      </span>
                    </span>
                  </button>
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </div>
  );
}

interface Stand {
  haushalt: Schemas["HaushaltAusgabe"];
  personen: Schemas["BenutzerAusgabe"][];
  einladungen: Schemas["EinladungAusgabe"][] | null;
}

export function Haushalt() {
  const [stand, setStand] = useState<Stand | null>(null);
  const [fehler, setFehler] = useState<string | null>(null);
  const [neu, setNeu] = useState<Neu | null>(null);

  const lade = useCallback(async () => {
    const [haushalt, personen] = await Promise.all([
      api.GET("/api/haushalt"),
      api.GET("/api/benutzer"),
    ]);
    if (!haushalt.data || !personen.data) {
      setFehler(fehlertext(haushalt.error ?? personen.error));
      return;
    }
    const verwalter = personen.data.some((p) => p.ich && p.verwalter);
    const einladungen = verwalter ? await api.GET("/api/einladungen") : null;
    setFehler(null);
    setStand({
      haushalt: haushalt.data,
      personen: personen.data,
      einladungen: einladungen?.data ?? null,
    });
  }, []);

  useEffect(() => {
    void lade();
  }, [lade]);

  if (stand === null) {
    return fehler ? <Meldung art="danger">{fehler}</Meldung> : <p className="kern-body">Lädt …</p>;
  }
  const { haushalt, personen, einladungen } = stand;
  const verwalter = einladungen !== null;
  return (
    <section className="kern-stack">
      <h1 className="kern-heading-large">Haushalt</h1>
      <div className="fm-spalten fm-spalten--gleich">
        <div className="kern-stack">
          <h2 className="kern-heading-medium">Betriebsart: {BETRIEBSART[haushalt.betriebsart]}</h2>
          <p className="kern-body">{BETRIEBSART_TEXT[haushalt.betriebsart]}</p>
          {haushalt.betriebsart === "haushalt_getrennt" && (
            <Meldung art="info">{GRENZE_DER_TRENNUNG}</Meldung>
          )}
          <h2 className="kern-heading-medium">Personen</h2>
          <ul className="kern-list">
            {personen.map((p) => (
              <li key={p.id} className="kern-body">
                {p.anmeldename}
                {p.ich ? " (du)" : ""}
                {p.verwalter ? " – Verwalter" : ""}
              </li>
            ))}
          </ul>
        </div>
        <div className="kern-stack">
          <h2 className="kern-heading-medium">Person einladen</h2>
          {verwalter ? (
            <>
              <p className="kern-body">
                Jede Person im Haushalt hat ihren eigenen Zugang mit eigenem Passwort und eigenem
                Wiederherstellungsschlüssel.
              </p>
              {neu ? (
                <>
                  <NeueEinladung einladung={neu} />
                  <div>
                    <button
                      type="button"
                      className="kern-btn kern-btn--secondary"
                      onClick={() => setNeu(null)}
                    >
                      <span className="kern-label">Code ist weitergegeben</span>
                    </button>
                  </div>
                </>
              ) : (
                <Einladen
                  einzel={haushalt.betriebsart === "einzel"}
                  eingeladen={(einladung) => {
                    setNeu(einladung);
                    void lade();
                  }}
                />
              )}
              <h3 className="kern-heading-small">Offene Einladungen</h3>
              <OffeneEinladungen einladungen={einladungen} zurueckgezogen={() => void lade()} />
            </>
          ) : (
            <p className="kern-body">Einladen kann nur ein Verwalter des Haushalts.</p>
          )}
        </div>
      </div>
    </section>
  );
}
