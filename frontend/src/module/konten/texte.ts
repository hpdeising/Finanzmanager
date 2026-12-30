// SPDX-License-Identifier: AGPL-3.0-or-later
// Anzeigenamen des Moduls Konten (Fachkonzept Kap. 4.5, E-68). Die Typen erzwingen einen Namen je
// Wert.
import type { Schemas } from "../../kern/api/client";
import { formatiereDatum } from "../../kern/datum";
import { formatiereBetrag, formatiereZahl } from "../../kern/geld";
import { EURO } from "../../kern/waehrungen";

export type Konto = Schemas["BankkontoAusgabe"];
export type Umsatz = Schemas["UmsatzAusgabe"];
export type Kategorie = Schemas["KategorieAusgabe"];
export type Richtung = Schemas["Kategorierichtung"];

export const KONTOTYP: Record<Schemas["Kontotyp"], string> = {
  giro: "Girokonto",
  sparen: "Tagesgeld oder Sparen",
  bargeld: "Bargeld",
  kreditkarte: "Kreditkarte",
  geldmarktfonds: "Geldmarktfonds",
};

/** Kontoarten ohne Töpfe (Fachkonzept Kap. 5.10 und 5.11). */
export const ohneToepfe = (konto: Konto) =>
  konto.art === "kreditkarte" || konto.art === "geldmarktfonds";

export const UMSATZSTAND: Record<Schemas["Umsatzstand"], string> = {
  gebucht: "Gebucht",
  moegliche_dublette: "Vielleicht doppelt",
  dublette: "Dublette",
  storniert: "Storniert",
};

/** Höchstlänge der Notiz wie im Backend (Zeichen). */
export const NOTIZ_LAENGE = 20_000;

export const NICHT_LESBAR = "nicht lesbar";

export const kontoname = (konto: Konto | undefined) => konto?.name ?? NICHT_LESBAR;

/** "Erspartes: Urlaub" für einen Topf, sonst der Name des Kontos. */
export function kontotitel(konten: Konto[], id: string | null | undefined): string {
  const konto = konten.find((k) => k.id === id);
  return konto?.topf
    ? `${kontoname(konten.find((k) => k.id === konto.hauptkonto_id))}: ${kontoname(konto)}`
    : kontoname(konto);
}

/** Kontostand, wie ihn die Bank nennt: mit dem Geld in Töpfen. */
export const kontostand = (konto: Konto) => konto.stand_mit_toepfen ?? konto.stand;

/** Töpfe eines Kontos in der Reihenfolge der Liste. */
export const toepfeVon = (konten: Konto[], kontoId: string) =>
  konten.filter((k) => k.topf && k.hauptkonto_id === kontoId);

export const umsatzzahl = (anzahl: number) =>
  anzahl === 1 ? "1 Umsatz" : `${anzahl.toLocaleString("de-DE")} Umsätze`;

/** Statt eines Betrags an einem Konto, das bisher nur als Gegenseite vorkommt (E-80). */
export const STAND_FEHLT = "Stand noch nicht bekannt";

/** Statt eines Betrags an einem Topf, dem Entnahmen fehlen (E-78). */
export const STAND_UNKLAR = "Stand unklar";

export const NICHT_ZUGEORDNET = "Noch nicht zugeordnet";

/** Einordnung ohne Kategorie (Fachkonzept Kap. 5.10): Name und Wert in einer Auswahl. */
export const UMSCHICHTUNG = "Umschichtung";
export const UMSCHICHTUNG_WERT = "umschichtung";
export const UMSCHICHTUNG_HINWEIS =
  "Eine Umschichtung ist weder Einnahme noch Ausgabe, etwa Geld für ein Konto, das hier nicht geführt wird.";

/** Wohin sich diese Umsätze verschieben lassen: zwischen einem eigenen Konto und seinen Töpfen. */
export function verschiebeziele(konten: Konto[], umsaetze: Umsatz[]): [string, string][] {
  const gruppen = new Set(
    umsaetze.map((u) => {
      const konto = konten.find((k) => k.id === u.bankkonto_id);
      return konto?.topf ? konto.hauptkonto_id : konto?.id;
    }),
  );
  const [id] = gruppen;
  if (gruppen.size !== 1 || !id) return [];
  const toepfe = toepfeVon(konten, id);
  if (toepfe.length === 0) return [];
  const schonDort = new Set(umsaetze.map((u) => u.bankkonto_id));
  return beschreibbar(konten)
    .filter((k) => k.id === id || toepfe.includes(k))
    .filter((k) => schonDort.size > 1 || !schonDort.has(k.id))
    .map((k) => [k.id, k.topf ? kontoname(k) : NICHT_ZUGEORDNET]);
}

export const verschiebbar = (konten: Konto[], u: Umsatz) =>
  u.eigen && u.stand === "gebucht" && verschiebeziele(konten, [u]).length > 0;

export { paare } from "../../kern/formular";

/** "1 € = 1,08 USD" */
export const kurstext = (kurs: string, waehrung: string) =>
  `1\u00a0€\u00a0=\u00a0${formatiereZahl(kurs)}\u00a0${waehrung}`;

/** "92,59 € zum EZB-Kurs vom 23.12.2026 (1 € = 1,08 USD)" (Fachkonzept Kap. 5.9) */
export const umgerechnet = (u: Schemas["EurobetragAusgabe"], waehrung: string) =>
  `${formatiereBetrag(u.betrag)} ${u.eigener ? "zu deinem Kurs" : "zum EZB-Kurs"} vom ${formatiereDatum(u.tag)} (${kurstext(u.kurs, waehrung)})`;

export const istFremd = ({ waehrung }: { waehrung: string }) => waehrung !== EURO;

/** Adresse der Seite mit Kursen der EZB und eigenen Kursen. */
export const ZU_WECHSELKURSEN = "#/konten/wechselkurse";

/** Eigene, offene Konten: Nur dort lässt sich etwas erfassen. */
export const beschreibbar = (konten: Konto[]) =>
  konten.filter((k) => k.eigen && k.geschlossen_am === null);

/**
 * Geschlossene Konten, die in der Kontenliste am Ende stehen (Fachkonzept Kap. 5.10). Ein
 * geschlossenes Konto mit einem offenen Unterkonto bleibt oben, sonst fehlte dieses dort.
 */
export const abgelegte = (konten: Konto[]) =>
  konten.filter(
    (k) =>
      !k.topf &&
      k.geschlossen_am !== null &&
      !konten.some((u) => !u.topf && u.hauptkonto_id === k.id && u.geschlossen_am === null),
  );

/** Konten, unter denen dieses stehen kann: eigene, offene, die selbst oben stehen. */
export function hauptkonten(konten: Konto[], konto: Konto | null): Konto[] {
  const hatUnterkonten = konten.some((k) => !k.topf && k.hauptkonto_id === konto?.id);
  if (konto !== null && hatUnterkonten) return [];
  return beschreibbar(konten).filter((k) => k.hauptkonto_id === null && k.id !== konto?.id);
}

/** "DE02120300000000202051" → "DE02 1203 0000 0000 2020 51" */
export const formatiereIban = (iban: string) => iban.replace(/(.{4})(?=.)/g, "$1 ");

export const RICHTUNG: Record<Richtung, string> = {
  ausgabe: "Ausgaben",
  einnahme: "Einnahmen",
};

export const SUCHFELD: Record<Schemas["Suchfeld"], string> = {
  beides: "Gegenüber oder Zweck",
  gegenueber: "Gegenüber",
  zweck: "Zweck",
};

export const richtungVon = (umsatz: Umsatz): Richtung =>
  umsatz.betrag.startsWith("-") ? "ausgabe" : "einnahme";

/** Womit eine Zeile den Umsatz nennt, auch für Screenreader. */
export const umsatztitel = (u: Umsatz) =>
  u.gegenueber ??
  u.verwendungszweck ??
  (richtungVon(u) === "ausgabe" ? "Ausgabe ohne Angabe" : "Einnahme ohne Angabe");

const MONAT = new Intl.DateTimeFormat("de-DE", { month: "long", year: "numeric", timeZone: "UTC" });

/** "2026-12-24" → "Dezember 2026" */
export const monatsname = (tag: string) =>
  MONAT.format(new Date(`${tag.slice(0, 7)}-01T00:00:00Z`));

/** Einträge in ihrer Reihenfolge nach dem Monat ihres Tags gliedern. */
export function nachMonaten<T>(eintraege: readonly T[], tag: (eintrag: T) => string) {
  const monate: { monat: string; eintraege: T[] }[] = [];
  for (const eintrag of eintraege) {
    const monat = monatsname(tag(eintrag));
    const letzter = monate.at(-1);
    if (letzter?.monat === monat) letzter.eintraege.push(eintrag);
    else monate.push({ monat, eintraege: [eintrag] });
  }
  return monate;
}

/** Eine Kategorie bekommt nur ein eigener, gebuchter Umsatz, der zu nichts anderem gehört. */
export const kategorisierbar = (u: Umsatz) =>
  u.eigen && u.stand === "gebucht" && u.zuordnung === null;

/** Kategorien der Richtung zur Wahl, dazu schon benutzte, auch wenn sie ausgeblendet sind. */
export const waehlbareKategorien = (
  kategorien: Kategorie[],
  richtung: Richtung,
  benutzt: string[] = [],
) =>
  kategorien
    .filter((k) => k.richtung === richtung && (!k.ausgeblendet || benutzt.includes(k.id)))
    .map((k) => [k.id, k.name ?? NICHT_LESBAR] as const);
