// SPDX-License-Identifier: AGPL-3.0-or-later
// Anzeigenamen für den Import (Fachkonzept Kap. 8). Die Typen erzwingen einen Namen je Wert.
import type { Schemas } from "../api/client";

export const FORMAT: Record<Schemas["Format"], string> = {
  camt053: "CAMT.053 (Kontoauszug der Bank)",
  csv: "CSV oder Excel (.xlsx) mit Profil",
};

export const WERTSTELLUNG_AUS: Record<Schemas["WertstellungAus"], string> = {
  buchungstag: "Buchungstag (Voreinstellung)",
  valuta: "Valuta",
};

export const ZEILENSTATUS: Record<Schemas["Zeilenstatus"], string> = {
  offen: "Offen",
  gebucht: "Gebucht",
};

/** Zeitstempel der Schnittstelle (UTC) in der Zeitzone des Browsers. */
export function formatiereZeitpunkt(text: string | null | undefined): string {
  if (!text) {
    return "–";
  }
  return new Date(text).toLocaleString("de-DE", { dateStyle: "medium", timeStyle: "short" });
}

/** "150.00" → "150,00" für ein Eingabefeld; nur Text, keine Zahl. */
export function betragZurEingabe(text: string): string {
  return text.replace(".", ",");
}
