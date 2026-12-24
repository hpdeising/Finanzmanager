// SPDX-License-Identifier: AGPL-3.0-or-later
// Bausteine für Formulare: Beschriftung, Hinweis und Feld gehören immer zusammen, damit jedes Feld
// einen Namen hat und sein Hinweis vorgelesen wird.
import type { HTMLInputTypeAttribute, ReactNode } from "react";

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

const beschrieben = (id: string, hinweis: string | undefined) =>
  hinweis ? { "aria-describedby": `${id}-hinweis` } : {};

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
  maxLength,
}: Feld & {
  wert: string;
  setWert: (wert: string) => void;
  type?: HTMLInputTypeAttribute;
  /** Zahlen mit Komma: Handys zeigen dafür die passende Tastatur. */
  betrag?: boolean;
  /** Feld zum Filtern einer Liste: nie verlangt, ohne den Zusatz „optional“. */
  filter?: boolean;
  maxLength?: number;
}) {
  return (
    <div className="kern-form-input">
      <Beschriftung id={id} label={label} optional={optional} />
      <Hinweis id={id} text={hinweis} />
      <input
        id={id}
        type={type}
        className="kern-form-input__input"
        autoComplete="off"
        required={!optional && !filter}
        value={wert}
        onChange={(e) => setWert(e.target.value)}
        {...(betrag ? { inputMode: "decimal" as const } : {})}
        {...(maxLength ? { maxLength } : {})}
        {...beschrieben(id, hinweis)}
      />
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
}: {
  id: string;
  label: string;
  wert: boolean;
  setWert: (wert: boolean) => void;
}) {
  return (
    <div className="kern-form-check">
      <input
        id={id}
        type="checkbox"
        className="kern-form-check__checkbox"
        checked={wert}
        onChange={(e) => setWert(e.target.checked)}
      />
      <label className="kern-label" htmlFor={id}>
        {label}
      </label>
    </div>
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
