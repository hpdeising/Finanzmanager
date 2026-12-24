// SPDX-License-Identifier: AGPL-3.0-or-later
// Anschriften und gemerkter Absender der Schreiben, für alle Module mit Schreiben (Fachkonzept
// Kap. 9). Den Absender merkt sich das Programm nur auf Wunsch, am Benutzer und mit seinem DEK
// verschlüsselt; im Browser bleibt nichts (E-47).
import { useEffect, useState, type ReactNode } from "react";

import { api, fehlertext, type Schemas } from "./api/client";

/** Anschrift im Formular; die Zeilen zwischen Name und Ort als ein Text, eine Zeile je Zeile. */
export type Anschrift = { name: string; zeilen: string; plz: string; ort: string };

export const LEER: Anschrift = { name: "", zeilen: "", plz: "", ort: "" };
/** Bis Migration 0015 lag ein gemerkter Absender im Speicher des Browsers (E-47). */
export const ALTER_ABSENDER_SCHLUESSEL = "finanzmanager.schreiben.absender";

export function ausDaten(daten: Schemas["PostanschriftDaten"]): Anschrift {
  return {
    name: daten.name,
    zeilen: (daten.zeilen ?? []).join("\n"),
    plz: daten.plz ?? "",
    ort: daten.ort ?? "",
  };
}

export function alsDaten(anschrift: Anschrift): Schemas["PostanschriftDaten"] {
  return {
    name: anschrift.name.trim(),
    zeilen: anschrift.zeilen
      .split("\n")
      .map((z) => z.trim())
      .filter(Boolean),
    plz: anschrift.plz.trim(),
    ort: anschrift.ort.trim(),
  };
}

/**
 * Einen Absender, den eine ältere Version im Browser gemerkt hat, löschen (E-47). Sperrt der
 * Browser den Speicher, liegt dort auch nichts.
 */
export function vergissAbsenderImBrowser(): void {
  try {
    window.localStorage.removeItem(ALTER_ABSENDER_SCHLUESSEL);
  } catch {
    // Ohne Speicher im Browser gibt es nichts zu löschen.
  }
}

function istLeer(a: Anschrift): boolean {
  return !a.name && !a.zeilen && !a.plz && !a.ort;
}

/** Datei aus dem Speicher des Browsers anbieten; sie verlässt den Rechner nicht. */
export function bieteAn(datei: Blob, name: string): void {
  const url = URL.createObjectURL(datei);
  const link = document.createElement("a");
  link.href = url;
  link.download = name;
  document.body.append(link);
  link.click();
  link.remove();
  URL.revokeObjectURL(url);
}

function Feld({ id, label, children }: { id: string; label: ReactNode; children: ReactNode }) {
  return (
    <div className="kern-form-input">
      <label className="kern-label" htmlFor={id}>
        {label}
      </label>
      {children}
    </div>
  );
}

const OPTIONAL = <span className="kern-label__optional">(optional)</span>;

export function AnschriftFelder({
  id,
  titel,
  wert,
  setWert,
  ortPflicht,
}: {
  id: string;
  titel: string;
  wert: Anschrift;
  setWert: (wert: Anschrift) => void;
  ortPflicht: boolean;
}) {
  const teil = (name: keyof Anschrift) => ({
    id: `${id}-${name}`,
    className: "kern-form-input__input",
    value: wert[name],
    onChange: (e: { target: { value: string } }) => setWert({ ...wert, [name]: e.target.value }),
  });
  return (
    <fieldset className="kern-fieldset">
      <legend className="kern-label">{titel}</legend>
      <div className="kern-fieldset__body fm-formular">
        <Feld id={`${id}-name`} label="Name">
          <input {...teil("name")} required maxLength={300} autoComplete="off" />
        </Feld>
        <Feld id={`${id}-zeilen`} label={<>Straße, Postfach, Zusätze (eine Angabe je Zeile) {OPTIONAL}</>}>
          <textarea {...teil("zeilen")} rows={3} />
        </Feld>
        <Feld id={`${id}-plz`} label={ortPflicht ? "PLZ" : <>PLZ {OPTIONAL}</>}>
          <input {...teil("plz")} required={ortPflicht} maxLength={10} inputMode="numeric" />
        </Feld>
        <Feld id={`${id}-ort`} label={ortPflicht ? "Ort" : <>Ort {OPTIONAL}</>}>
          <input {...teil("ort")} required={ortPflicht} maxLength={300} />
        </Feld>
      </div>
    </fieldset>
  );
}

/** Kästchen „Absender merken“; ohne Wunsch wird nichts gemerkt. */
export function AbsenderMerken({
  id,
  merken,
  setMerken,
}: {
  id: string;
  merken: boolean;
  setMerken: (wert: boolean) => void;
}) {
  return (
    <div className="kern-form-check">
      <input
        id={id}
        type="checkbox"
        className="kern-form-check__checkbox"
        checked={merken}
        onChange={(e) => setMerken(e.target.checked)}
      />
      <label className="kern-label" htmlFor={id}>
        Absender für die nächsten Schreiben merken (verschlüsselt gespeichert)
      </label>
    </div>
  );
}

/**
 * Absender des Formulars, vorbelegt mit dem gemerkten. Das Kästchen ist nur an, wenn schon einer
 * gemerkt ist. ``merkeOderVergiss`` läuft nach dem Erzeugen und liefert einen Fehlertext oder null.
 */
export function useAbsender() {
  const [absender, setAbsender] = useState<Anschrift>(LEER);
  const [merken, setMerken] = useState(false);
  const [gemerkt, setGemerkt] = useState(false);

  useEffect(() => {
    void api.GET("/api/absender").then(({ data }) => {
      const daten = data?.absender;
      if (daten) {
        // Wer schon tippt, behält seine Eingabe.
        setAbsender((bisher) => (istLeer(bisher) ? ausDaten(daten) : bisher));
        setMerken(true);
        setGemerkt(true);
      }
    });
  }, []);

  async function merkeOderVergiss(): Promise<string | null> {
    if (merken) {
      const { error } = await api.PUT("/api/absender", { body: alsDaten(absender) });
      if (error) return `Der Absender ließ sich nicht merken. ${fehlertext(error)}`;
      setGemerkt(true);
    } else if (gemerkt) {
      const { error } = await api.DELETE("/api/absender");
      if (error) return `Der gemerkte Absender ließ sich nicht löschen. ${fehlertext(error)}`;
      setGemerkt(false);
    }
    return null;
  }

  return { absender, setAbsender, merken, setMerken, merkeOderVergiss };
}
