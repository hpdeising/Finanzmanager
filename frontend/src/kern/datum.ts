// SPDX-License-Identifier: AGPL-3.0-or-later
// Fachliche Daten kommen als YYYY-MM-DD (CLAUDE.md, Datum) und werden nur als Text umgeformt.

/** "2025-03-17" → "17.03.2025"; ohne Datum ein Gedankenstrich. */
export function formatiereDatum(text: string | null | undefined): string {
  if (!text) {
    return "–";
  }
  const [jahr, monat, tag] = text.split("-");
  return jahr && monat && tag ? `${tag}.${monat}.${jahr}` : text;
}

/** Heutiges Datum in der Zeitzone des Browsers als YYYY-MM-DD. */
export function heute(): string {
  const jetzt = new Date();
  const monat = String(jetzt.getMonth() + 1).padStart(2, "0");
  const tag = String(jetzt.getDate()).padStart(2, "0");
  return `${jetzt.getFullYear()}-${monat}-${tag}`;
}

const ZEITPUNKT = new Intl.DateTimeFormat("de-DE", {
  timeZone: "Europe/Berlin",
  day: "2-digit",
  month: "2-digit",
  year: "numeric",
  hour: "2-digit",
  minute: "2-digit",
});

/** Zeitstempel (UTC, ISO 8601) → "09.12.2026, 21:30 Uhr" in deutscher Zeit. */
export function formatiereZeitpunkt(text: string): string {
  return `${ZEITPUNKT.format(new Date(text))} Uhr`;
}
