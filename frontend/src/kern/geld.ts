// SPDX-License-Identifier: AGPL-3.0-or-later
// Beträge kommen und gehen als Text (CLAUDE.md, Geld). Hier wird nur Text umgeformt; kein Betrag
// wird zur JavaScript-Zahl. Einzige Rechnung ist `offenerRest` für die Anzeige beim Aufteilen,
// mit ganzen Zahlen (BigInt) in Zehntausendsteln, also exakt; geprüft wird im Backend.

const BETRAG = /^(-?)(\d+)(?:\.(\d+))?$/;

/** Geschütztes Leerzeichen: Betrag und Währung bleiben beim Umbruch einer Zeile zusammen. */
const GESCHUETZT = "\u00a0";

/** "1234.5" → "1.234,50 €"; mehr als zwei Nachkommastellen bleiben erhalten. */
export const formatiereBetrag = (text: string) => mitEinheit(text, "€");

/** "1234.5", "USD" → "1.234,50 USD" */
export const formatiereFremdbetrag = (text: string, waehrung: string) =>
  mitEinheit(text, waehrung);

function mitEinheit(text: string, einheit: string): string {
  const treffer = BETRAG.exec(text);
  if (treffer === null) {
    return text;
  }
  const [, vorzeichen = "", ganz = "0", nachkomma = ""] = treffer;
  const gruppen = ganz.replace(/\B(?=(\d{3})+(?!\d))/g, ".");
  const stellen = nachkomma.padEnd(2, "0");
  return `${vorzeichen === "-" ? "−" : ""}${gruppen},${stellen}${GESCHUETZT}${einheit}`;
}

const EINGABE = /^\d{1,15}(?:,\d{1,4})?$/;

/**
 * Eingabe wie "1.234,56" oder "1234,56" in den Text der Schnittstelle ("1234.56") umformen.
 * Liefert null, wenn die Eingabe kein Betrag ist.
 */
export function betragAusEingabe(eingabe: string): string | null {
  const ohneLeer = eingabe.replace(/\s|€/g, "");
  const ohnePunkte = /^\d{1,3}(\.\d{3})+(,\d+)?$/.test(ohneLeer)
    ? ohneLeer.replace(/\./g, "")
    : ohneLeer;
  if (!EINGABE.test(ohnePunkte)) {
    return null;
  }
  return ohnePunkte.replace(",", ".");
}

/** Wie `betragAusEingabe`, mit einem Minus davor für einen negativen Betrag. */
export function betragMitVorzeichen(eingabe: string): string | null {
  const text = eingabe.trim();
  const negativ = /^[-−]/.test(text);
  const betrag = betragAusEingabe(negativ ? text.slice(1) : text);
  return betrag !== null && negativ ? `-${betrag}` : betrag;
}

/** Betrag der Schnittstelle ins Eingabefeld: "-1234.5" → "−1234,50". */
export function betragZurEingabe(text: string): string {
  const treffer = BETRAG.exec(text);
  if (treffer === null) {
    return text;
  }
  const [, vorzeichen = "", ganz = "0", nachkomma = ""] = treffer;
  return `${vorzeichen === "-" ? "−" : ""}${ganz},${nachkomma.padEnd(2, "0")}`;
}

/** Zehntausendstel eines Betrags; null, wenn der Text kein Betrag ist. */
function ganzzahl(text: string): bigint | null {
  const treffer = BETRAG.exec(text);
  if (treffer === null || (treffer[3] ?? "").length > 4) return null;
  const wert = BigInt(`${treffer[2]}${(treffer[3] ?? "").padEnd(4, "0")}`);
  return treffer[1] === "-" ? -wert : wert;
}

/** Was von `gesamt` nach Abzug der Teile bleibt; null, wenn ein Text kein Betrag ist. */
export function offenerRest(gesamt: string, teile: string[]): string | null {
  let rest = ganzzahl(gesamt);
  for (const teil of teile) {
    const wert = ganzzahl(teil);
    if (rest === null || wert === null) return null;
    rest -= wert;
  }
  if (rest === null) return null;
  const ziffern = (rest < 0n ? -rest : rest).toString().padStart(5, "0");
  const nachkomma = ziffern.slice(-4).replace(/0{1,2}$/, "");
  return `${rest < 0n ? "-" : ""}${ziffern.slice(0, -4)}.${nachkomma}`;
}

/** Ob der Betrag null ist: "0.00", "-0.0000". */
export const istNull = (text: string) => /^-?0+(?:\.0+)?$/.test(text);

/** Der gleiche Betrag mit dem anderen Vorzeichen: "250" → "-250", "-12.5" → "12.5"; null bleibt. */
export function umgekehrt(text: string): string {
  if (istNull(text)) return ohneVorzeichen(text);
  return text.startsWith("-") ? text.slice(1) : `-${text}`;
}

/** "-12.50" → "12.50" */
export const ohneVorzeichen = (text: string) => text.replace(/^-/, "");

/** Stückzahl oder Kurs: "1234.5" → "1.234,5"; ohne Nachkommastellen bleibt es dabei. */
export function formatiereZahl(text: string): string {
  const treffer = BETRAG.exec(text);
  if (treffer === null) return text;
  const [, vorzeichen = "", ganz = "0", nachkomma = ""] = treffer;
  const stellen = nachkomma.replace(/0+$/, "");
  const gruppen = ganz.replace(/\B(?=(\d{3})+(?!\d))/g, ".");
  return `${vorzeichen === "-" ? "−" : ""}${gruppen}${stellen && `,${stellen}`}`;
}

/** Eingabe einer Stückzahl oder eines Kurses mit höchstens acht Nachkommastellen. */
export function zahlAusEingabe(eingabe: string): string | null {
  const [ganz = "", nachkomma, ...rest] = eingabe.replace(/\s|€/g, "").split(",");
  if (rest.length > 0 || !/^(\d{1,3}(\.\d{3})+|\d{1,11})$/.test(ganz)) return null;
  if (nachkomma !== undefined && !/^\d{1,8}$/.test(nachkomma)) return null;
  const zahl = ganz.replace(/\./g, "");
  return nachkomma === undefined ? zahl : `${zahl}.${nachkomma}`;
}

/** Stückzahl oder Kurs ins Eingabefeld: "1234.50" → "1234,5". */
export const zahlZurEingabe = (text: string) => formatiereZahl(text).replace(/\./g, "");
