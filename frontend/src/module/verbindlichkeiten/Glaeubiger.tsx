// SPDX-License-Identifier: AGPL-3.0-or-later
// Angaben zu einem Gläubiger (Fachkonzept Kap. 4.5, E-57): Art, Anschrift, IBAN, Ansprechpartner,
// Telefon, E-Mail und Notiz. Die Notiz steht verschlüsselt in der Datenbank (E-62); lässt sie
// sich nicht öffnen, erscheint sie als „nicht lesbar“, und die Seite bricht nicht ab. Speichern
// ersetzt alle Angaben. Wer den Gläubiger nur über eine Akte sieht, liest ihn nur. Darunter
// stehen Schriftverkehr und Dokumente am Gläubiger, die keine Akte betreffen; beim Bearbeiten
// der Angaben treten sie zurück.
import { useCallback, useEffect, useState, type FormEvent, type ReactNode } from "react";

import { api, fehlertext, type Schemas } from "../../kern/api/client";
import { Meldung } from "../../kern/Meldung";
import { NICHT_LESBAR } from "./Aktentexte";
import { GlaeubigerEintraege } from "./GlaeubigerEintraege";
import { Wiedervorlagen } from "./Wiedervorlagen";

type Detail = Schemas["GlaeubigerDetail"];
type Art = Schemas["Glaeubigerart"];

/** Länge einer Kontaktangabe und der Notiz in Zeichen wie im Backend (Fachkonzept E-57). */
export const ZEILE = 300;
export const NOTIZ = 20000;

// Vorschlag für den Wortlaut, den Henry entscheidet (M9b): Bezeichnungen der Arten.
export const ARTEN: Record<Art, string> = {
  originaerglaeubiger: "Ursprünglicher Gläubiger",
  inkasso: "Inkassounternehmen",
  erwerber: "Forderungskäufer",
  rechtsanwalt: "Rechtsanwalt",
  sonstige: "Sonstige",
};

type Feld = "ansprechpartner" | "telefon" | "email";

// Vorschlag für den Wortlaut, den Henry entscheidet (M9b): Beschriftungen der Kontaktangaben.
// Freie Zeilen ohne Prüfung des Formats; nur die Tastatur auf dem Telefon passt sich an.
const KONTAKT: { name: Feld; titel: string; modus: "text" | "tel" | "email" }[] = [
  { name: "ansprechpartner", titel: "Ansprechpartner", modus: "text" },
  { name: "telefon", titel: "Telefon", modus: "tel" },
  { name: "email", titel: "E-Mail", modus: "email" },
];

type Entwurf = {
  name: string;
  art: Art | "";
  anschrift: string;
  iban: string;
  ansprechpartner: string;
  telefon: string;
  email: string;
  notiz: string;
};

function entwurfAus(g: Detail): Entwurf {
  return {
    name: g.name,
    art: g.art ?? "",
    anschrift: g.anschrift ?? "",
    iban: g.iban ?? "",
    ansprechpartner: g.ansprechpartner ?? "",
    telefon: g.telefon ?? "",
    email: g.email ?? "",
    notiz: g.notiz ?? "",
  };
}

function Angabe({ titel, children }: { titel: string; children: ReactNode }) {
  return (
    <div className="kern-description-list-item">
      <dt className="kern-description-list-item__key">{titel}</dt>
      <dd className="kern-description-list-item__value fm-mehrzeilig">{children}</dd>
    </div>
  );
}

export function Glaeubiger({ id }: { id: string }) {
  const [glaeubiger, setGlaeubiger] = useState<Detail | null>(null);
  const [entwurf, setEntwurf] = useState<Entwurf | null>(null);
  const [fehler, setFehler] = useState<string | null>(null);

  const lade = useCallback(() => {
    void api
      .GET("/api/verbindlichkeiten/glaeubiger/{glaeubiger_id}", {
        params: { path: { glaeubiger_id: id } },
      })
      .then(({ data, error }) => {
        if (error) {
          setFehler(fehlertext(error));
        } else {
          setFehler(null);
          setGlaeubiger(data);
        }
      });
  }, [id]);
  useEffect(lade, [lade]);

  async function speichere(ereignis: FormEvent) {
    ereignis.preventDefault();
    if (entwurf === null) return;
    const { error } = await api.PUT("/api/verbindlichkeiten/glaeubiger/{glaeubiger_id}", {
      params: { path: { glaeubiger_id: id } },
      body: { ...entwurf, art: entwurf.art === "" ? null : entwurf.art },
    });
    if (error) {
      setFehler(fehlertext(error));
      return;
    }
    setEntwurf(null);
    lade();
  }

  if (glaeubiger === null) {
    return fehler ? <Meldung art="danger">{fehler}</Meldung> : <p className="kern-body">Lädt …</p>;
  }
  const g = glaeubiger;

  return (
    <article className="kern-stack">
      <hgroup className="kern-hgroup">
        <h1 className="kern-heading-large">{g.name}</h1>
        {/* Vorschlag für den Wortlaut, den Henry entscheidet (M9b): Unterzeile. */}
        <p className="kern-subline">Gläubiger{g.art ? ` · ${ARTEN[g.art]}` : ""}</p>
      </hgroup>
      {fehler && <Meldung art="danger">{fehler}</Meldung>}
      {!g.bearbeiten && (
        <Meldung art="info">
          {/* Vorschlag für den Wortlaut, den Henry entscheidet (M9b). */}
          Du siehst diesen Gläubiger über eine Akte. Ändern kann ihn nur, wer ihn angelegt hat.
        </Meldung>
      )}
      {entwurf === null ? (
        <>
          <dl className="kern-description-list">
            {/* Vorschlag für den Wortlaut, den Henry entscheidet (M9b): Beschriftungen. */}
            <Angabe titel="Art">{g.art ? ARTEN[g.art] : "nicht angegeben"}</Angabe>
            <Angabe titel="Anschrift">{g.anschrift ?? "–"}</Angabe>
            <Angabe titel="IBAN">{g.iban ?? "–"}</Angabe>
            {KONTAKT.map(({ name, titel }) => (
              <Angabe key={name} titel={titel}>
                {g[name] ?? "–"}
              </Angabe>
            ))}
            <Angabe titel="Notiz">
              {g.notiz_nicht_lesbar ? <em>{NICHT_LESBAR}</em> : (g.notiz ?? "–")}
            </Angabe>
          </dl>
          {g.bearbeiten && (
            <div>
              <button
                type="button"
                className="kern-btn kern-btn--secondary"
                onClick={() => setEntwurf(entwurfAus(g))}
              >
                <span className="kern-label">Bearbeiten</span>
              </button>
            </div>
          )}
        </>
      ) : (
        <form className="kern-stack" onSubmit={(e) => void speichere(e)}>
          {g.notiz_nicht_lesbar && (
            <Meldung art="warning">
              {/* Vorschlag für den Wortlaut, den Henry entscheidet (M9b). */}
              Die bisherige Notiz lässt sich nicht öffnen; ihr Feld ist leer. Speichern ersetzt sie
              durch das, was im Feld steht.
            </Meldung>
          )}
          <div className="kern-form-input">
            <label className="kern-label" htmlFor="glaeubiger-name">
              Name
            </label>
            <input
              id="glaeubiger-name"
              className="kern-form-input__input"
              required
              value={entwurf.name}
              onChange={(e) => setEntwurf({ ...entwurf, name: e.target.value })}
            />
          </div>
          <div className="kern-form-input">
            <label className="kern-label" htmlFor="glaeubiger-art">
              Art <span className="kern-label__optional">(optional)</span>
            </label>
            <div className="kern-form-input__select-wrapper">
              <select
                id="glaeubiger-art"
                className="kern-form-input__select"
                value={entwurf.art}
                onChange={(e) => setEntwurf({ ...entwurf, art: e.target.value as Art | "" })}
              >
                <option value="">nicht angegeben</option>
                {Object.entries(ARTEN).map(([wert, titel]) => (
                  <option key={wert} value={wert}>
                    {titel}
                  </option>
                ))}
              </select>
            </div>
          </div>
          <div className="kern-form-input">
            <label className="kern-label" htmlFor="glaeubiger-anschrift">
              Anschrift <span className="kern-label__optional">(optional)</span>
            </label>
            <textarea
              id="glaeubiger-anschrift"
              className="kern-form-input__input"
              rows={3}
              value={entwurf.anschrift}
              onChange={(e) => setEntwurf({ ...entwurf, anschrift: e.target.value })}
            />
          </div>
          <div className="kern-form-input">
            <label className="kern-label" htmlFor="glaeubiger-iban">
              IBAN <span className="kern-label__optional">(optional)</span>
            </label>
            <input
              id="glaeubiger-iban"
              className="kern-form-input__input"
              value={entwurf.iban}
              onChange={(e) => setEntwurf({ ...entwurf, iban: e.target.value })}
            />
          </div>
          {KONTAKT.map(({ name, titel, modus }) => (
            <div className="kern-form-input" key={name}>
              <label className="kern-label" htmlFor={`glaeubiger-${name}`}>
                {titel} <span className="kern-label__optional">(optional)</span>
              </label>
              <input
                id={`glaeubiger-${name}`}
                className="kern-form-input__input"
                inputMode={modus}
                maxLength={ZEILE}
                value={entwurf[name]}
                onChange={(e) => setEntwurf({ ...entwurf, [name]: e.target.value })}
              />
            </div>
          ))}
          <div className="kern-form-input">
            <label className="kern-label" htmlFor="glaeubiger-notiz">
              Notiz <span className="kern-label__optional">(optional)</span>
            </label>
            <textarea
              id="glaeubiger-notiz"
              className="kern-form-input__input"
              rows={6}
              maxLength={NOTIZ}
              value={entwurf.notiz}
              onChange={(e) => setEntwurf({ ...entwurf, notiz: e.target.value })}
            />
          </div>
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
      {entwurf === null && <Wiedervorlagen glaeubigerId={id} />}
      {entwurf === null && <GlaeubigerEintraege glaeubigerId={id} />}
    </article>
  );
}
