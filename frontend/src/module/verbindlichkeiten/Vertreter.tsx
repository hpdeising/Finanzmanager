// SPDX-License-Identifier: AGPL-3.0-or-later
// Angaben zu einem Vertreter (Fachkonzept Kap. 4.5, E-59): wer für einen Gläubiger schreibt, mit
// Art, Anschrift, Ansprechpartner, Telefon, E-Mail und Notiz. Die Notiz steht verschlüsselt in
// der Datenbank (E-62); lässt sie sich nicht öffnen, erscheint sie als „nicht lesbar“, und die
// Seite bricht nicht ab. Speichern ersetzt alle Angaben. Wer den Vertreter nur über eine Akte
// sieht, liest ihn nur.
import { useCallback, useEffect, useState, type FormEvent, type ReactNode } from "react";

import { api, fehlertext, type Schemas } from "../../kern/api/client";
import { Meldung } from "../../kern/Meldung";
import { NICHT_LESBAR } from "./Aktentexte";
import { NOTIZ, ZEILE } from "./Glaeubiger";
import { VERTRETERART } from "./texte";

type Detail = Schemas["VertreterDetail"];
type Art = Schemas["Vertreterart"];

type Feld = "ansprechpartner" | "telefon" | "email";

// Vorschlag für den Wortlaut, den Henry entscheidet (M9b): Beschriftungen wie beim Gläubiger.
const KONTAKT: { name: Feld; titel: string; modus: "text" | "tel" | "email" }[] = [
  { name: "ansprechpartner", titel: "Ansprechpartner", modus: "text" },
  { name: "telefon", titel: "Telefon", modus: "tel" },
  { name: "email", titel: "E-Mail", modus: "email" },
];

type Entwurf = {
  name: string;
  art: Art;
  anschrift: string;
  ansprechpartner: string;
  telefon: string;
  email: string;
  notiz: string;
};

function entwurfAus(v: Detail): Entwurf {
  return {
    name: v.name,
    art: v.art,
    anschrift: v.anschrift ?? "",
    ansprechpartner: v.ansprechpartner ?? "",
    telefon: v.telefon ?? "",
    email: v.email ?? "",
    notiz: v.notiz ?? "",
  };
}

type Liste = Schemas["VertreterAusgabe"][];

/**
 * Die sichtbaren Vertreter des Haushalts, geladen, sobald die Auswahl erscheint (`aktiv`); so
 * steht ein eben anderswo auf der Seite angelegter Vertreter schon darin. `nachladen` holt die
 * Liste neu.
 */
export function useVertreterliste(aktiv: boolean): [Liste, () => void] {
  const [liste, setListe] = useState<Liste>([]);
  const nachladen = useCallback(() => {
    void api.GET("/api/verbindlichkeiten/vertreter").then(({ data }) => {
      if (data) setListe(data);
    });
  }, []);
  useEffect(() => {
    if (aktiv) nachladen();
  }, [aktiv, nachladen]);
  return [liste, nachladen];
}

const NEU = "neu";

/** Auswahl in einem Formular: leer, ein bestehender Vertreter oder ein neuer mit Name und Art. */
export type VertreterWahl = { wahl: string; name: string; art: Art };
export const KEINE_WAHL: VertreterWahl = { wahl: "", name: "", art: "inkasso" };

export function VertreterFelder({
  id,
  leer,
  liste,
  wert,
  setWert,
}: {
  id: string;
  leer: string;
  liste: Liste;
  wert: VertreterWahl;
  setWert: (wert: VertreterWahl) => void;
}) {
  return (
    <>
      <div className="kern-form-input">
        <label className="kern-label" htmlFor={id}>
          Vertreter
        </label>
        <div className="kern-form-input__select-wrapper">
          <select
            id={id}
            className="kern-form-input__select"
            value={wert.wahl}
            onChange={(e) => setWert({ ...wert, wahl: e.target.value })}
          >
            <option value="">{leer}</option>
            {liste.map((v) => (
              <option key={v.id} value={v.id}>
                {v.name} ({VERTRETERART[v.art]})
              </option>
            ))}
            {/* Vorschlag für den Wortlaut, den Henry entscheidet (M9b). */}
            <option value={NEU}>Neuen Vertreter anlegen …</option>
          </select>
        </div>
      </div>
      {wert.wahl === NEU && (
        <>
          <div className="kern-form-input">
            <label className="kern-label" htmlFor={`${id}-name`}>
              Name des Vertreters
            </label>
            <input
              id={`${id}-name`}
              className="kern-form-input__input"
              required
              maxLength={ZEILE}
              value={wert.name}
              onChange={(e) => setWert({ ...wert, name: e.target.value })}
            />
          </div>
          <div className="kern-form-input">
            <label className="kern-label" htmlFor={`${id}-art`}>
              Art des Vertreters
            </label>
            <div className="kern-form-input__select-wrapper">
              <select
                id={`${id}-art`}
                className="kern-form-input__select"
                value={wert.art}
                onChange={(e) => setWert({ ...wert, art: e.target.value as Art })}
              >
                {Object.entries(VERTRETERART).map(([schluessel, titel]) => (
                  <option key={schluessel} value={schluessel}>
                    {titel}
                  </option>
                ))}
              </select>
            </div>
          </div>
        </>
      )}
    </>
  );
}

/**
 * Die ID des gewählten Vertreters, `null` für keinen. Einen neuen legt sie zuerst an; danach
 * steht er in der Auswahl, damit ein zweites Absenden ihn nicht doppelt anlegt.
 */
export async function vertreterIdAus(
  wert: VertreterWahl,
  setWert: (wert: VertreterWahl) => void,
  nachladen: () => void,
): Promise<{ id: string | null } | { fehler: string }> {
  if (wert.wahl !== NEU) return { id: wert.wahl || null };
  const { data, error } = await api.POST("/api/verbindlichkeiten/vertreter", {
    body: { name: wert.name, art: wert.art },
  });
  if (error) return { fehler: fehlertext(error) };
  setWert({ ...KEINE_WAHL, wahl: data.id });
  nachladen();
  return { id: data.id };
}

function Angabe({ titel, children }: { titel: string; children: ReactNode }) {
  return (
    <div className="kern-description-list-item">
      <dt className="kern-description-list-item__key">{titel}</dt>
      <dd className="kern-description-list-item__value fm-mehrzeilig">{children}</dd>
    </div>
  );
}

export function Vertreter({ id }: { id: string }) {
  const [vertreter, setVertreter] = useState<Detail | null>(null);
  const [entwurf, setEntwurf] = useState<Entwurf | null>(null);
  const [fehler, setFehler] = useState<string | null>(null);

  const lade = useCallback(() => {
    void api
      .GET("/api/verbindlichkeiten/vertreter/{vertreter_id}", {
        params: { path: { vertreter_id: id } },
      })
      .then(({ data, error }) => {
        if (error) {
          setFehler(fehlertext(error));
        } else {
          setFehler(null);
          setVertreter(data);
        }
      });
  }, [id]);
  useEffect(lade, [lade]);

  async function speichere(ereignis: FormEvent) {
    ereignis.preventDefault();
    if (entwurf === null) return;
    const { error } = await api.PUT("/api/verbindlichkeiten/vertreter/{vertreter_id}", {
      params: { path: { vertreter_id: id } },
      body: entwurf,
    });
    if (error) {
      setFehler(fehlertext(error));
      return;
    }
    setEntwurf(null);
    lade();
  }

  if (vertreter === null) {
    return fehler ? <Meldung art="danger">{fehler}</Meldung> : <p className="kern-body">Lädt …</p>;
  }
  const v = vertreter;

  return (
    <article className="kern-stack">
      <hgroup className="kern-hgroup">
        <h1 className="kern-heading-large">{v.name}</h1>
        {/* Vorschlag für den Wortlaut, den Henry entscheidet (M9b): Unterzeile. */}
        <p className="kern-subline">Vertreter · {VERTRETERART[v.art]}</p>
      </hgroup>
      {fehler && <Meldung art="danger">{fehler}</Meldung>}
      {!v.bearbeiten && (
        <Meldung art="info">
          {/* Vorschlag für den Wortlaut, den Henry entscheidet (M9b). */}
          Du siehst diesen Vertreter über eine Akte. Ändern kann ihn nur, wer ihn angelegt hat.
        </Meldung>
      )}
      {entwurf === null ? (
        <>
          <dl className="kern-description-list">
            <Angabe titel="Art">{VERTRETERART[v.art]}</Angabe>
            <Angabe titel="Anschrift">{v.anschrift ?? "–"}</Angabe>
            {KONTAKT.map(({ name, titel }) => (
              <Angabe key={name} titel={titel}>
                {v[name] ?? "–"}
              </Angabe>
            ))}
            <Angabe titel="Notiz">
              {v.notiz_nicht_lesbar ? <em>{NICHT_LESBAR}</em> : (v.notiz ?? "–")}
            </Angabe>
          </dl>
          {v.bearbeiten && (
            <div>
              <button
                type="button"
                className="kern-btn kern-btn--secondary"
                onClick={() => setEntwurf(entwurfAus(v))}
              >
                <span className="kern-label">Bearbeiten</span>
              </button>
            </div>
          )}
        </>
      ) : (
        <form className="kern-stack" onSubmit={(e) => void speichere(e)}>
          {v.notiz_nicht_lesbar && (
            <Meldung art="warning">
              {/* Vorschlag für den Wortlaut, den Henry entscheidet (M9b). */}
              Die bisherige Notiz lässt sich nicht öffnen; ihr Feld ist leer. Speichern ersetzt sie
              durch das, was im Feld steht.
            </Meldung>
          )}
          <div className="kern-form-input">
            <label className="kern-label" htmlFor="vertreter-name">
              Name
            </label>
            <input
              id="vertreter-name"
              className="kern-form-input__input"
              required
              maxLength={ZEILE}
              value={entwurf.name}
              onChange={(e) => setEntwurf({ ...entwurf, name: e.target.value })}
            />
          </div>
          <div className="kern-form-input">
            <label className="kern-label" htmlFor="vertreter-art">
              Art
            </label>
            <div className="kern-form-input__select-wrapper">
              <select
                id="vertreter-art"
                className="kern-form-input__select"
                value={entwurf.art}
                onChange={(e) => setEntwurf({ ...entwurf, art: e.target.value as Art })}
              >
                {Object.entries(VERTRETERART).map(([wert, titel]) => (
                  <option key={wert} value={wert}>
                    {titel}
                  </option>
                ))}
              </select>
            </div>
          </div>
          <div className="kern-form-input">
            <label className="kern-label" htmlFor="vertreter-anschrift">
              Anschrift <span className="kern-label__optional">(optional)</span>
            </label>
            <textarea
              id="vertreter-anschrift"
              className="kern-form-input__input"
              rows={3}
              value={entwurf.anschrift}
              onChange={(e) => setEntwurf({ ...entwurf, anschrift: e.target.value })}
            />
          </div>
          {KONTAKT.map(({ name, titel, modus }) => (
            <div className="kern-form-input" key={name}>
              <label className="kern-label" htmlFor={`vertreter-${name}`}>
                {titel} <span className="kern-label__optional">(optional)</span>
              </label>
              <input
                id={`vertreter-${name}`}
                className="kern-form-input__input"
                inputMode={modus}
                maxLength={ZEILE}
                value={entwurf[name]}
                onChange={(e) => setEntwurf({ ...entwurf, [name]: e.target.value })}
              />
            </div>
          ))}
          <div className="kern-form-input">
            <label className="kern-label" htmlFor="vertreter-notiz">
              Notiz <span className="kern-label__optional">(optional)</span>
            </label>
            <textarea
              id="vertreter-notiz"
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
    </article>
  );
}
