// SPDX-License-Identifier: AGPL-3.0-or-later
// Bausteine für Schriftverkehr an der Akte und am Gläubiger (Fachkonzept Kap. 4.5; E-57, E-62):
// Filter nach Richtung mit Suche, Formular zum Erfassen und Ändern und die Knöpfe zum Ändern
// und Löschen. Filter und Suchbegriffe gehen im Rumpf einer POST-Anfrage an den Server, nie in
// die Adresse. Die Uhrzeit gilt so, wie sie eingegeben wurde, ohne Zeitzone.
import { useState, type FormEvent, type RefObject } from "react";

import { type Schemas } from "../../kern/api/client";
import { formatiereDatum, heute } from "../../kern/datum";
import { SCHRIFTRICHTUNG } from "./texte";

export type Eintrag = Schemas["ChronikEintrag"];
export type Richtung = Schemas["Schriftrichtung"];
export type Abfrage = { richtungen: Richtung[]; suche: string };
export type Entwurf = {
  datum: string;
  uhrzeit: string;
  richtung: Richtung;
  art: string;
  text: string;
};

/** Grenzen in Zeichen wie im Backend (E-57, E-62). */
export const TEXT_LAENGE = 10000;
export const ART_LAENGE = 300;
export const SUCHE_LAENGE = 200;

export const RICHTUNGEN = Object.keys(SCHRIFTRICHTUNG) as Richtung[];
export const OHNE_FILTER: Abfrage = { richtungen: [], suche: "" };

export function leererEntwurf(): Entwurf {
  return { datum: heute(), uhrzeit: "", richtung: "eingehend", art: "", text: "" };
}

export function entwurfAus(e: Eintrag): Entwurf {
  return {
    datum: e.datum ?? heute(),
    uhrzeit: e.uhrzeit ?? "",
    richtung: e.richtung ?? "eingehend",
    art: e.art ?? "",
    text: e.text ?? "",
  };
}

/** Rumpf für Erfassen und Ändern: leere Uhrzeit und Art als null. */
export function eingabe(entwurf: Entwurf): {
  datum: string;
  uhrzeit: string | null;
  richtung: Richtung;
  art: string | null;
  text: string;
} {
  return {
    datum: entwurf.datum,
    uhrzeit: entwurf.uhrzeit || null,
    richtung: entwurf.richtung,
    art: entwurf.art.trim() || null,
    text: entwurf.text,
  };
}

/** Datum, mit Uhrzeit, wenn eine erfasst ist; ohne Zeitzone, wie eingegeben. */
export function zeitpunkt(datum: string | null, uhrzeit: string | null): string {
  return formatiereDatum(datum) + (uhrzeit ? `, ${uhrzeit} Uhr` : "");
}

export function istGefiltert(abfrage: Abfrage): boolean {
  return abfrage.richtungen.length > 0 || abfrage.suche !== "";
}

/** Filter nach Richtung und Suche; meldet die Abfrage erst beim Absenden. */
export function Suche({
  abfrage,
  onAbfrage,
  legende,
  ohneAuswahl,
  bezeichnung = "Schriftverkehr filtern",
}: {
  abfrage: Abfrage;
  onAbfrage: (abfrage: Abfrage) => void;
  legende: string;
  ohneAuswahl: string;
  /** Name der Suche für Screenreader. */
  bezeichnung?: string;
}) {
  const [filter, setFilter] = useState<Abfrage>(abfrage);

  function suche(ereignis: FormEvent) {
    ereignis.preventDefault();
    onAbfrage({ richtungen: filter.richtungen, suche: filter.suche.trim() });
  }

  function setzeZurueck() {
    setFilter(OHNE_FILTER);
    onAbfrage(OHNE_FILTER);
  }

  function waehleRichtung(richtung: Richtung, an: boolean) {
    const richtungen = an
      ? RICHTUNGEN.filter((r) => r === richtung || filter.richtungen.includes(r))
      : filter.richtungen.filter((r) => r !== richtung);
    setFilter({ ...filter, richtungen });
  }

  return (
    <form role="search" aria-label={bezeichnung} className="kern-stack" onSubmit={suche}>
      <fieldset className="kern-fieldset">
        <legend className="kern-label">{legende}</legend>
        <div className="kern-hint" id="chronik-richtung-hinweis">
          {ohneAuswahl}
        </div>
        <div className="kern-fieldset__body fm-aktionen">
          {RICHTUNGEN.map((r) => (
            <div className="kern-form-check" key={r}>
              <input
                id={`chronik-richtung-${r}`}
                type="checkbox"
                className="kern-form-check__checkbox"
                checked={filter.richtungen.includes(r)}
                onChange={(e) => waehleRichtung(r, e.target.checked)}
                aria-describedby="chronik-richtung-hinweis"
              />
              <label className="kern-label" htmlFor={`chronik-richtung-${r}`}>
                {SCHRIFTRICHTUNG[r]}
              </label>
            </div>
          ))}
        </div>
      </fieldset>
      <div className="kern-form-input">
        <label className="kern-label" htmlFor="chronik-suche">
          Suche im Schriftverkehr <span className="kern-label__optional">(optional)</span>
        </label>
        <div className="kern-hint" id="chronik-suche-hinweis">
          Jedes Wort muss im Text oder in der Art stehen; Groß- und Kleinschreibung zählen nicht.
        </div>
        <input
          id="chronik-suche"
          type="search"
          className="kern-form-input__input"
          maxLength={SUCHE_LAENGE}
          aria-describedby="chronik-suche-hinweis"
          value={filter.suche}
          onChange={(e) => setFilter({ ...filter, suche: e.target.value })}
        />
      </div>
      <div className="fm-aktionen">
        <button type="submit" className="kern-btn kern-btn--secondary">
          <span className="kern-label">Anzeigen</span>
        </button>
        {istGefiltert(abfrage) && (
          <button type="button" className="kern-btn kern-btn--tertiary" onClick={setzeZurueck}>
            <span className="kern-label">Alle zeigen</span>
          </button>
        )}
      </div>
    </form>
  );
}

/** Ändern und Löschen eines Eintrags, Löschen mit Rückfrage. */
export function Korrektur({
  rueckfrage,
  onAendern,
  onLoeschen,
  onRueckfrage,
}: {
  /** Die Rückfrage zum Löschen ist offen. */
  rueckfrage: boolean;
  onAendern: () => void;
  onLoeschen: () => void;
  onRueckfrage: (offen: boolean) => void;
}) {
  return rueckfrage ? (
    <div className="fm-aktionen">
      <button
        type="button"
        className="kern-btn kern-btn--secondary kern-btn--small"
        onClick={onLoeschen}
      >
        <span className="kern-label">Endgültig löschen</span>
      </button>
      <button
        type="button"
        className="kern-btn kern-btn--tertiary kern-btn--small"
        onClick={() => onRueckfrage(false)}
      >
        <span className="kern-label">Behalten</span>
      </button>
    </div>
  ) : (
    <div className="fm-aktionen">
      <button
        type="button"
        className="kern-btn kern-btn--tertiary kern-btn--small"
        onClick={onAendern}
      >
        <span className="kern-label">Ändern</span>
      </button>
      <button
        type="button"
        className="kern-btn kern-btn--tertiary kern-btn--small"
        onClick={() => onRueckfrage(true)}
      >
        <span className="kern-label">Löschen</span>
      </button>
    </div>
  );
}

/** Formular für einen Schriftverkehr; „Abbrechen“ nur beim Ändern. */
export function Formular({
  entwurf,
  onEntwurf,
  onSpeichern,
  onAbbrechen,
  erstesFeld,
}: {
  entwurf: Entwurf;
  onEntwurf: (entwurf: Entwurf) => void;
  onSpeichern: (ereignis: FormEvent) => void;
  onAbbrechen?: (() => void) | undefined;
  erstesFeld?: RefObject<HTMLInputElement | null>;
}) {
  const setze = (teil: Partial<Entwurf>) => onEntwurf({ ...entwurf, ...teil });
  return (
    <form className="kern-stack" onSubmit={onSpeichern}>
      <div className="fm-formular">
        <div className="kern-form-input">
          <label className="kern-label" htmlFor="sv-datum">
            Datum
          </label>
          <input
            id="sv-datum"
            ref={erstesFeld}
            type="date"
            className="kern-form-input__input"
            required
            value={entwurf.datum}
            onChange={(e) => setze({ datum: e.target.value })}
          />
        </div>
        <div className="kern-form-input">
          <label className="kern-label" htmlFor="sv-uhrzeit">
            Uhrzeit <span className="kern-label__optional">(optional)</span>
          </label>
          <input
            id="sv-uhrzeit"
            type="time"
            className="kern-form-input__input"
            value={entwurf.uhrzeit}
            onChange={(e) => setze({ uhrzeit: e.target.value })}
          />
        </div>
        <div className="kern-form-input">
          <label className="kern-label" htmlFor="sv-richtung">
            Richtung
          </label>
          <div className="kern-form-input__select-wrapper">
            <select
              id="sv-richtung"
              className="kern-form-input__select"
              value={entwurf.richtung}
              onChange={(e) => setze({ richtung: e.target.value as Richtung })}
            >
              {RICHTUNGEN.map((r) => (
                <option key={r} value={r}>
                  {SCHRIFTRICHTUNG[r]}
                </option>
              ))}
            </select>
          </div>
        </div>
        <div className="kern-form-input">
          <label className="kern-label" htmlFor="sv-art">
            Art <span className="kern-label__optional">(optional)</span>
          </label>
          <div className="kern-hint" id="sv-art-hinweis">
            Etwa Brief, E-Mail, Telefonat oder Gespräch. Wird unverschlüsselt gespeichert, nichts
            Vertrauliches eintragen.
          </div>
          <input
            id="sv-art"
            className="kern-form-input__input"
            maxLength={ART_LAENGE}
            aria-describedby="sv-art-hinweis"
            value={entwurf.art}
            onChange={(e) => setze({ art: e.target.value })}
          />
        </div>
      </div>
      <div className="kern-form-input">
        <label className="kern-label" htmlFor="sv-text">
          Text
        </label>
        <div className="kern-hint" id="sv-text-hinweis">
          Inhalt oder Zusammenfassung, bis 10.000 Zeichen. Er wird verschlüsselt gespeichert.
        </div>
        <textarea
          id="sv-text"
          className="kern-form-input__input"
          rows={8}
          required
          maxLength={TEXT_LAENGE}
          aria-describedby="sv-text-hinweis"
          value={entwurf.text}
          onChange={(e) => setze({ text: e.target.value })}
        />
      </div>
      <div className="fm-aktionen">
        <button type="submit" className="kern-btn kern-btn--primary">
          <span className="kern-label">Speichern</span>
        </button>
        {onAbbrechen && (
          <button type="button" className="kern-btn kern-btn--tertiary" onClick={onAbbrechen}>
            <span className="kern-label">Abbrechen</span>
          </button>
        )}
      </div>
    </form>
  );
}
