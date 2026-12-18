// SPDX-License-Identifier: AGPL-3.0-or-later
// Darstellung der Werte eines Liquiditätsstands (Fachkonzept Kap. 1.2, 4.5). Hier wird nur Text
// umgeformt, nie gerechnet: Kein Wert wird zur JavaScript-Zahl (CLAUDE.md, Geld).
import { formatiereBetrag } from "../../kern/geld";

/** Betrag der Schnittstelle zur Anzeige; ohne Angabe ein Gedankenstrich. */
export function betrag(text: string | null | undefined): string {
  return text ? formatiereBetrag(text) : "–";
}

/** "12.5" → "12,5 %"; ohne Angabe ein Gedankenstrich. */
export function quote(text: string | null | undefined): string {
  return text ? `${text.replace(".", ",")} %` : "–";
}

/** Wert der Schnittstelle ins Eingabefeld: "1234.5" → "1234,5"; ohne Angabe leer. */
export function eingabeAus(text: string | null | undefined): string {
  return text ? text.replace(".", ",") : "";
}
