// SPDX-License-Identifier: AGPL-3.0-or-later
// Bausteine für Formulare: Beschriftung, Hinweis und Feld gehören immer zusammen, damit jedes Feld
// einen Namen hat und sein Hinweis vorgelesen wird.
import type { HTMLInputTypeAttribute, ReactNode } from "react";

import { formatiereDatum, heute } from "./datum";

function Beschriftung({ id, label, optional }: { id: string; label: string; optional: boolean }) {
  return (
    <label className="kern-label" htmlFor={id}>
      {label}
      {optional && <span className="kern-label__optional"> (optional)</span>}
    </label>
  );
}

function Hinweis({ id, text }: { id: string; text: string | undefined }) {
  return text ? (
    <div className="kern-hint" id={`${id}-hinweis`}>
      {text}
    </div>
  ) : null;
}

/** Fehler am betroffenen Feld; vorgelesen wird er, sobald er erscheint. */
function Feldfehler({ id, text }: { id: string; text: string | null }) {
  return text ? (
    <p className="kern-error" id={`${id}-fehler`} role="alert">
      <span className="kern-icon kern-icon--danger" aria-hidden="true" />
      <span className="kern-body">{text}</span>
    </p>
  ) : null;
}

function beschrieben(id: string, hinweis: string | undefined, fehler: string | null = null) {
  const kennungen = [hinweis && `${id}-hinweis`, fehler && `${id}-fehler`].filter(Boolean);
  return {
    ...(kennungen.length > 0 ? { "aria-describedby": kennungen.join(" ") } : {}),
    ...(fehler ? { "aria-invalid": true } : {}),
  };
}

interface Feld {
  id: string;
  label: string;
  hinweis?: string | undefined;
  optional?: boolean;
}

export function Textfeld({
  id,
  label,
  hinweis,
  optional = false,
  wert,
  setWert,
  type = "text",
  betrag = false,
  filter = false,
  bisHeute = false,
  maxLength,
}: Feld & {
  wert: string;
  setWert: (wert: string) => void;
  type?: HTMLInputTypeAttribute;
  /** Zahlen mit Komma: Handys zeigen dafür die passende Tastatur. */
  betrag?: boolean;
  /** Feld zum Filtern einer Liste: nie verlangt, ohne den Zusatz „optional“. */
  filter?: boolean;
  /** Datum, das nicht in der Zukunft liegen darf: Der Kalender endet heute. */
  bisHeute?: boolean;
  maxLength?: number;
}) {
  const grenze = heute();
  const fehler =
    bisHeute && wert > grenze
      ? `Der Tag darf nicht in der Zukunft liegen. Heute ist der ${formatiereDatum(grenze)}.`
      : null;
  return (
    <div className={`kern-form-input${fehler ? " kern-form-input--error" : ""}`}>
      <Beschriftung id={id} label={label} optional={optional} />
      <Hinweis id={id} text={hinweis} />
      <input
        id={id}
        type={type}
        className={`kern-form-input__input${fehler ? " kern-form-input__input--error" : ""}`}
        autoComplete="off"
        required={!optional && !filter}
        value={wert}
        onChange={(e) => setWert(e.target.value)}
        {...(betrag ? { inputMode: "decimal" as const } : {})}
        {...(maxLength ? { maxLength } : {})}
        {...(bisHeute ? { max: grenze } : {})}
        {...beschrieben(id, hinweis, fehler)}
      />
      <Feldfehler id={id} text={fehler} />
    </div>
  );
}

export function Mehrzeilig({
  id,
  label,
  hinweis,
  optional = false,
  wert,
  setWert,
  maxLength,
}: Feld & {
  wert: string;
  setWert: (wert: string) => void;
  maxLength: number;
}) {
  return (
    <div className="kern-form-input">
      <Beschriftung id={id} label={label} optional={optional} />
      <Hinweis id={id} text={hinweis} />
      <textarea
        id={id}
        className="kern-form-input__input"
        rows={3}
        maxLength={maxLength}
        value={wert}
        onChange={(e) => setWert(e.target.value)}
        {...beschrieben(id, hinweis)}
      />
    </div>
  );
}

/** Werte und ihre Texte für `Auswahl`, in der Reihenfolge des Objekts. */
export const paare = <T extends string>(texte: Record<T, string>) =>
  Object.entries(texte) as [T, string][];

export function Auswahl<T extends string>({
  id,
  label,
  hinweis,
  optional = false,
  werte,
  wert,
  setWert,
  leer,
}: Feld & {
  werte: readonly (readonly [T, string])[];
  wert: T;
  setWert: (wert: T) => void;
  /** Erster Eintrag mit leerem Wert, etwa „Bitte wählen“ oder „Alle Konten“. */
  leer?: string;
}) {
  return (
    <div className="kern-form-input">
      <Beschriftung id={id} label={label} optional={optional} />
      <Hinweis id={id} text={hinweis} />
      <div className="kern-form-input__select-wrapper">
        <select
          id={id}
          className="kern-form-input__select"
          value={wert}
          onChange={(e) => setWert(e.target.value as T)}
          {...beschrieben(id, hinweis)}
        >
          {leer !== undefined && <option value="">{leer}</option>}
          {werte.map(([schluessel, name]) => (
            <option key={schluessel} value={schluessel}>
              {name}
            </option>
          ))}
        </select>
      </div>
    </div>
  );
}

export function Haken({
  id,
  label,
  wert,
  setWert,
  gesperrt = false,
}: {
  id: string;
  label: string;
  wert: boolean;
  setWert: (wert: boolean) => void;
  gesperrt?: boolean;
}) {
  return (
    <div className="kern-form-check">
      <input
        id={id}
        type="checkbox"
        className="kern-form-check__checkbox"
        checked={wert}
        disabled={gesperrt}
        onChange={(e) => setWert(e.target.checked)}
      />
      <label className="kern-label" htmlFor={id}>
        {label}
      </label>
    </div>
  );
}

/** Eine Frage mit wenigen Antworten, von denen genau eine gilt. */
export function Frage<T extends string>({
  id,
  frage,
  werte,
  wert,
  setWert,
}: {
  id: string;
  frage: string;
  werte: readonly (readonly [T, string])[];
  /** Leer, solange nichts gewählt ist. */
  wert: T | "";
  setWert: (wert: T) => void;
}) {
  return (
    <fieldset className="kern-fieldset">
      <legend className="kern-label">{frage}</legend>
      <div className="kern-fieldset__body kern-stack">
        {werte.map(([schluessel, text]) => (
          <div className="kern-form-check" key={schluessel}>
            <input
              id={`${id}-${schluessel}`}
              type="radio"
              name={id}
              required
              className="kern-form-check__radio"
              checked={wert === schluessel}
              onChange={() => setWert(schluessel)}
            />
            <label className="kern-label" htmlFor={`${id}-${schluessel}`}>
              {text}
            </label>
          </div>
        ))}
      </div>
    </fieldset>
  );
}

export function Absenden({ children, laeuft = false }: { children: ReactNode; laeuft?: boolean }) {
  return (
    <div className="fm-formular__absenden">
      <button type="submit" className="kern-btn kern-btn--primary" disabled={laeuft}>
        <span className="kern-label">{children}</span>
      </button>
    </div>
  );
}

/** Kleiner Knopf an einem Eintrag, etwa „Stornieren“. */
export function Knopf({
  children,
  onClick,
  art = "tertiary",
  gesperrt = false,
}: {
  children: ReactNode;
  onClick: () => void;
  art?: "secondary" | "tertiary";
  gesperrt?: boolean;
}) {
  return (
    <button
      type="button"
      className={`kern-btn kern-btn--${art} kern-btn--small`}
      disabled={gesperrt}
      onClick={onClick}
    >
      <span className="kern-label">{children}</span>
    </button>
  );
}
