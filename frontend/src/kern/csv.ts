// SPDX-License-Identifier: AGPL-3.0-or-later
// Eine Tabelle als CSV-Datei speichern (Fachkonzept Kap. 5.7, E-82): Semikolon, Dezimalkomma und
// UTF-8 mit Kennung am Anfang, damit Excel Umlaute erkennt. Die Datei entsteht im Browser.
import { bieteAn } from "./Anschrift";

/** Freier Text oder Zahl der Schnittstelle ("-1234.5"); null ergibt ein leeres Feld. */
export type Zelle = string | { zahl: string } | null;

/** Was eine Tabellenkalkulation als Formel lesen würde, bekommt ein Hochkomma davor. */
const entschaerft = (text: string) => (/^\s*[=+\-@]|^[\t\r\n]/.test(text) ? `'${text}` : text);

function feld(zelle: Zelle): string {
  if (zelle === null) return "";
  if (typeof zelle !== "string") return zelle.zahl.replace(".", ",");
  const text = entschaerft(zelle);
  return /[;"\r\n]/.test(text) ? `"${text.replace(/"/g, '""')}"` : text;
}

export const alsCsv = (zeilen: Zelle[][]) =>
  zeilen.map((zeile) => `${zeile.map(feld).join(";")}\r\n`).join("");

export const speichereCsv = (zeilen: Zelle[][], dateiname: string) =>
  bieteAn(new Blob(["\uFEFF", alsCsv(zeilen)], { type: "text/csv;charset=utf-8" }), dateiname);
