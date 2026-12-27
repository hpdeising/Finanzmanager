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

// Der Tag gilt in deutscher Zeit wie im Backend; sonst wäre der vorbelegte Tag in einer anderen
// Zeitzone dort schon „in der Zukunft“.
const TAG = new Intl.DateTimeFormat("en-CA", {
  timeZone: "Europe/Berlin",
  day: "2-digit",
  month: "2-digit",
  year: "numeric",
});

/** Heutiges Datum in deutscher Zeit als YYYY-MM-DD. */
export const heute = (): string => TAG.format(new Date());

/** Das Datum von morgen, wie {@link heute}. */
export function morgen(): string {
  const wann = new Date(`${heute()}T00:00:00Z`);
  wann.setUTCDate(wann.getUTCDate() + 1);
  return wann.toISOString().slice(0, 10);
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
