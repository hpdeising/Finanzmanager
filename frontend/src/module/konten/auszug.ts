// SPDX-License-Identifier: AGPL-3.0-or-later
// Was die Person beim Einlesen eines Kontoauszugs entscheidet (Fachkonzept Kap. 8, E-78). Der
// Server speichert davon nichts, bis sie einliest; bei jedem Schritt geht alles mit.
import type { Schemas } from "../../kern/api/client";
import type { Antworten } from "./gegenseitenantwort";

export type Vorschau = Schemas["KontoauszugVorschau"];
export type KontoVorschau = Schemas["KontoVorschau"];
export type Kontoplan = Schemas["KontoplanAusgabe"];
export type TopfVorschau = Schemas["TopfVorschau"];
export type Entscheidung = Omit<Schemas["EntscheidungEingabe"], "nummer">;
/** Topf der Datei oder ein vorhandener. */
export type Topfziel = Omit<Schemas["ZeileImTopfEingabe"], "zeile">;

export interface Entscheidungen {
  /** Je Nummer eines Kontos oder Topfs aus der Vorschau. */
  orte: ReadonlyMap<number, Entscheidung>;
  /** Je Zeile der Datei. */
  zeilen: ReadonlyMap<number, Topfziel>;
  /** Stand je Topf, den die Person angibt; der Schlüssel ist `topfschluessel`. */
  topfstaende: ReadonlyMap<string, Topfziel & { stand: string }>;
  /** Je Kennung eines Vorschlags „Vielleicht gehören dir auch diese Konten“ (E-80). */
  gegenseiten: Antworten;
  trotzLuecken: boolean;
  nochmal: boolean;
}

export const NICHTS_ENTSCHIEDEN: Entscheidungen = {
  orte: new Map(),
  zeilen: new Map(),
  topfstaende: new Map(),
  gegenseiten: new Map(),
  trotzLuecken: false,
  nochmal: false,
};

export const topfschluessel = (t: TopfVorschau) => t.topf_id ?? `${t.nummer}`;

export const alsTopfziel = (t: TopfVorschau): Topfziel =>
  t.topf_id === null ? { topf_nummer: t.nummer } : { topf_id: t.topf_id };

/** Angaben zu diesen Töpfen fallen weg, etwa wenn die Umsätze in ein anderes Konto gehen. */
export function ohneTopfstaende(e: Entscheidungen, toepfe: TopfVorschau[]): Entscheidungen {
  const weg = new Set(toepfe.map(topfschluessel));
  return { ...e, topfstaende: new Map([...e.topfstaende].filter(([topf]) => !weg.has(topf))) };
}

export function mitEntscheidung(e: Entscheidungen, nummer: number, neu: Entscheidung) {
  return { ...e, orte: new Map(e.orte).set(nummer, { ...e.orte.get(nummer), ...neu }) };
}

export const alsAnfrage = (e: Entscheidungen) => ({
  entscheidungen: [...e.orte].map(([nummer, angaben]) => ({ nummer, ...angaben })),
  zeilen: [...e.zeilen].map(([zeile, ziel]) => ({ zeile, ...ziel })),
  topfstaende: [...e.topfstaende.values()],
  gegenseiten: [...e.gegenseiten].map(([kennung, antwort]) => ({ kennung, ...antwort })),
  trotz_luecken: e.trotzLuecken,
  nochmal: e.nochmal,
});

/** Ob noch offen ist, ob dieses Konto eines der vorhandenen ist. */
export const ungeklaert = (k: KontoVorschau) => k.weg === "neu" && k.gleiche_bank.length > 0;

/** Was beim Einlesen noch fehlt, als Satz; `null`, wenn nichts fehlt. */
export function esFehlt(v: Vorschau, e: Entscheidungen): string | null {
  if (v.konten.some((k) => k.weg === "offen")) return "Wähle zuerst das Konto für diese Datei.";
  if (v.konten.some(ungeklaert)) {
    return "Beantworte zuerst, ob du das Konto schon hast.";
  }
  if (v.konten.some((k) => k.plan?.frage?.antwort === "offen")) {
    return "Beantworte zuerst die Frage zum angegebenen Kontostand.";
  }
  if ((v.luecken.length > 0 || v.fehler.length > 0) && !e.trotzLuecken) {
    return "Bestätige zuerst, dass die Datei trotz der genannten Zeilen eingelesen werden soll.";
  }
  return null;
}
