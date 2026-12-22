// SPDX-License-Identifier: AGPL-3.0-or-later
// Rechtsgrund, Notiz und Einschätzung einer Akte (Fachkonzept Kap. 4.5, E-57). Die Texte stehen
// verschlüsselt in der Datenbank (E-62); einer, der sich nicht öffnen lässt, erscheint als „nicht
// lesbar“, und die Seite bricht nicht ab. Das Programm wertet die Texte nicht aus, auch die
// Einschätzung nicht. Speichern ersetzt alle drei Texte. Notiz und Einschätzung stehen auf
// sechs Zeilen gekürzt da (Entwurf der Aktenseite vom 21.12.2026), der Rechtsgrund auf zwei.
import { useCallback, useEffect, useState, type FormEvent } from "react";

import { api, fehlertext, type Schemas } from "../../kern/api/client";
import { Kurztext } from "../../kern/Kurztext";
import { Meldung } from "../../kern/Meldung";

type Texte = Schemas["AktentexteAusgabe"];
export type Aktentext = Texte["nicht_lesbar"][number];

export const NICHT_LESBAR = "nicht lesbar";

/** Reihenfolge, Beschriftung und Länge in Zeichen wie im Backend (Fachkonzept E-57). */
export const AKTENTEXTE: {
  name: Aktentext;
  titel: string;
  laenge: number;
  zeilen: number;
  hinweis?: string;
}[] = [
  // Beschriftungen und Hinweise.
  {
    name: "rechtsgrund",
    titel: "Rechtsgrund",
    laenge: 1000,
    zeilen: 2,
    hinweis: "Woraus die Forderung stammt, etwa ein Vertrag, eine Rechnung oder ein Bescheid.",
  },
  { name: "notiz", titel: "Notiz", laenge: 20000, zeilen: 6 },
  {
    name: "einschaetzung",
    titel: "Einschätzung",
    laenge: 20000,
    zeilen: 6,
    hinweis: "Deine eigene Einschätzung. Der Finanzmanager wertet sie nicht aus.",
  },
];

type Entwurf = Record<Aktentext, string>;

function entwurfAus(texte: Texte): Entwurf {
  return {
    rechtsgrund: texte.rechtsgrund ?? "",
    notiz: texte.notiz ?? "",
    einschaetzung: texte.einschaetzung ?? "",
  };
}

export function Aktentexte({ akteId, bearbeiten }: { akteId: string; bearbeiten: boolean }) {
  const [texte, setTexte] = useState<Texte | null>(null);
  const [entwurf, setEntwurf] = useState<Entwurf | null>(null);
  const [fehler, setFehler] = useState<string | null>(null);

  const lade = useCallback(() => {
    void api
      .GET("/api/verbindlichkeiten/akten/{akte_id}/texte", {
        params: { path: { akte_id: akteId } },
      })
      .then(({ data, error }) => {
        if (error) {
          setFehler(fehlertext(error));
        } else {
          setFehler(null);
          setTexte(data);
        }
      });
  }, [akteId]);
  useEffect(lade, [lade]);

  async function speichere(ereignis: FormEvent) {
    ereignis.preventDefault();
    if (entwurf === null) return;
    const { error } = await api.PUT("/api/verbindlichkeiten/akten/{akte_id}/texte", {
      params: { path: { akte_id: akteId } },
      body: entwurf,
    });
    if (error) {
      setFehler(fehlertext(error));
      return;
    }
    setEntwurf(null);
    lade();
  }

  return (
    <section aria-labelledby="aktentexte" className="kern-stack">
      <h2 className="kern-heading-medium" id="aktentexte">
        Rechtsgrund, Notiz und Einschätzung
      </h2>
      {fehler && <Meldung art="danger">{fehler}</Meldung>}
      {texte === null ? (
        !fehler && <p className="kern-body">Lädt …</p>
      ) : entwurf === null ? (
        <>
          <dl className="fm-aktentexte">
            {AKTENTEXTE.map(({ name, titel }) => (
              <div className={`fm-aktentext fm-aktentext--${name}`} key={name}>
                <dt className="fm-titel-klein">{titel}</dt>
                <dd>
                  {texte.nicht_lesbar.includes(name) ? (
                    <em>{NICHT_LESBAR}</em>
                  ) : texte[name] ? (
                    <Kurztext zeilen={name === "rechtsgrund" ? 2 : 6} klein={false}>
                      {texte[name]}
                    </Kurztext>
                  ) : (
                    "–"
                  )}
                </dd>
              </div>
            ))}
          </dl>
          {bearbeiten && (
            <div>
              <button
                type="button"
                className="kern-btn kern-btn--secondary"
                onClick={() => setEntwurf(entwurfAus(texte))}
              >
                <span className="kern-label">Bearbeiten</span>
              </button>
            </div>
          )}
        </>
      ) : (
        <form className="kern-stack" onSubmit={(e) => void speichere(e)}>
          {texte.nicht_lesbar.length > 0 && (
            <Meldung art="warning">
              Ein bisheriger Text lässt sich nicht öffnen; sein Feld ist leer. Speichern ersetzt ihn
              durch das, was im Feld steht.
            </Meldung>
          )}
          {AKTENTEXTE.map(({ name, titel, laenge, zeilen, hinweis }) => (
            <div className="kern-form-input" key={name}>
              <label className="kern-label" htmlFor={`aktentext-${name}`}>
                {titel} <span className="kern-label__optional">(optional)</span>
              </label>
              {hinweis && (
                <div className="kern-hint" id={`aktentext-${name}-hinweis`}>
                  {hinweis}
                </div>
              )}
              <textarea
                id={`aktentext-${name}`}
                className="kern-form-input__input"
                rows={zeilen}
                maxLength={laenge}
                aria-describedby={hinweis ? `aktentext-${name}-hinweis` : undefined}
                value={entwurf[name]}
                onChange={(e) => setEntwurf({ ...entwurf, [name]: e.target.value })}
              />
            </div>
          ))}
          <div className="fm-aktionen">
            <button type="submit" className="kern-btn kern-btn--primary">
              <span className="kern-label">Speichern</span>
            </button>
            <button
              type="button"
              className="kern-btn kern-btn--tertiary"
              onClick={() => setEntwurf(null)}
            >
              <span className="kern-label">Abbrechen</span>
            </button>
          </div>
        </form>
      )}
    </section>
  );
}
