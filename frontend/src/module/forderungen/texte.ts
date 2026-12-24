// SPDX-License-Identifier: AGPL-3.0-or-later
// Anzeigenamen der eigenen Forderungen (Fachkonzept E-70). Die Typen erzwingen einen Namen für
// jeden Wert der Schnittstelle, den dieses Modul nutzt.
import type { Schemas } from "../../kern/api/client";
import { formatiereDatum } from "../../kern/datum";
import { formatiereBetrag } from "../../kern/geld";

export type Forderung = Schemas["ForderungAusgabe"];
export type Bestandteil = Schemas["ForderungsbestandteilAusgabe"];
export type Ereignis = Schemas["ForderungsereignisAusgabe"];
export type Titel = Schemas["ForderungstitelAusgabe"];
export type Zinsregel = Schemas["ZinsregelSchema"];

export const NICHT_LESBAR = "Nicht lesbar";

export const ZUSTAND: Record<Schemas["Forderungszustand"], string> = {
  offen: "Offen",
  ausgeglichen: "Ausgeglichen",
  irrtuemlich: "Irrtümlich angelegt",
  nicht_berechnet: "Nicht berechnet",
};

type Art = Exclude<Schemas["Bestandteilart"], "nebenforderung_unaufgeteilt">;
export const BESTANDTEILART: Record<Art, string> = {
  hauptforderung: "Hauptforderung",
  zinsen: "Zinsen (fester Betrag)",
  kosten_vorgerichtlich: "Vorgerichtliche Kosten",
  kosten_verfahren: "Verfahrenskosten",
  kosten_vollstreckung: "Vollstreckungskosten",
};

export const ZINSREGELTYP: Record<Schemas["Zinsregeltyp"], string> = {
  fest: "Fester Jahreszins",
  basiszins_plus: "Basiszinssatz + Aufschlag",
  gesetzlich_288_1: "Basiszinssatz + 5 Prozentpunkte (§ 288 Abs. 1 S. 2 BGB)",
  gesetzlich_288_2: "Basiszinssatz + 9 Prozentpunkte (§ 288 Abs. 2 BGB)",
  kostenfestsetzung: "Kostenfestsetzung: Basiszinssatz + 5 Prozentpunkte (§ 104 Abs. 1 S. 2 ZPO)",
  keine: "Keine Zinsen (Pause)",
};

type Gruppe = Exclude<Schemas["Gruppe"], "nebenforderung">;
export const GRUPPE: Record<Gruppe, string> = {
  kosten: "Kosten",
  zinsen: "Zinsen",
  hauptforderung: "Hauptforderung",
};

// Ereignisse ohne Buchung, die der Nutzer hier erfassen kann.
export const EREIGNIS = {
  erlass: "Verzicht",
  ratenplan_vereinbart: "Ratenplan vereinbart",
  ratenplan_beendet: "Ratenplan beendet",
  anerkenntnis: "Anerkenntnis",
  zahlung_zurueckgegeben: "Zahlung ging zurück",
  zustellung_mahnbescheid: "Mahnbescheid zugestellt",
  mahnverfahren_ohne_titel_beendet: "Mahnverfahren ohne Titel beendet",
  letzte_verfahrenshandlung: "Letzte Verfahrenshandlung",
  zustellung_vollstreckungsbescheid: "Vollstreckungsbescheid zugestellt",
  einspruch: "Einspruch",
  zustellung_urteil: "Urteil zugestellt",
  rechtskraft: "Rechtskraft",
  zustellung_kostenfestsetzungsbeschluss: "Kostenfestsetzungsbeschluss zugestellt",
  sofortige_beschwerde: "Sofortige Beschwerde (gegen Kostenfestsetzung)",
  erinnerung: "Erinnerung (gegen Kostenfestsetzung)",
  errichtung_titel: "Titel errichtet (Vergleich, Urkunde)",
  vollstreckungsantrag: "Vollstreckungsantrag",
  vollstreckungshandlung: "Vollstreckungshandlung",
} as const;
export type Ereignisart = keyof typeof EREIGNIS;

export const ereignisname = (typ: string): string =>
  typ === "zahlung" ? "Zahlung erhalten" : (EREIGNIS[typ as Ereignisart] ?? typ);

export const TITELART: Record<Schemas["Forderungstitelart"], string> = {
  vollstreckungsbescheid: "Vollstreckungsbescheid",
  urteil: "Urteil",
  versaeumnisurteil: "Versäumnisurteil",
  kostenfestsetzungsbeschluss: "Kostenfestsetzungsbeschluss",
  vergleich_gerichtlich: "Gerichtlicher Vergleich",
  vollstreckbare_urkunde: "Vollstreckbare Urkunde",
  sonstiger: "Sonstiger Titel",
};

export const titelname = (t: Titel) =>
  [TITELART[t.art], t.stelle, t.aktenzeichen].filter(Boolean).join(", ");

export const FEHLT: Record<string, string> = {
  faelligkeit: "Nicht berechnet: Der Tag der Fälligkeit fehlt.",
  entstehung: "Nicht berechnet: Der Tag der Entstehung fehlt.",
};

/** Eigene Bezeichnung des Bestandteils, sonst der Name, den das Programm vergeben hat. */
export const teilname = (b: Bestandteil) =>
  b.bezeichnung ? `${b.bezeichnung} (${b.kennung})` : b.kennung;

/** "4.5" → "4,5 %" */
export const prozent = (satz: string) => `${satz.replace(".", ",")}\u00a0%`;

export function zinsregeltext(r: Zinsregel): string {
  const satz =
    r.typ === "fest" && r.satz
      ? `${prozent(r.satz)} im Jahr`
      : r.typ === "basiszins_plus" && r.aufschlag
        ? `Basiszinssatz + ${r.aufschlag.replace(".", ",")} Prozentpunkte`
        : ZINSREGELTYP[r.typ];
  const zeit = [r.ab && `ab ${formatiereDatum(r.ab)}`, r.bis && `bis ${formatiereDatum(r.bis)}`];
  return [satz, ...zeit].filter(Boolean).join(" ");
}

/** Was ein Ereignis zusätzlich zu Art und Tag nennt. */
export function ereignisangaben(e: Ereignis, titel: Titel[]): string {
  const genannt = titel.find((t) => t.id === e.titel_id);
  return [
    e.typ !== "zahlung" && e.betrag && formatiereBetrag(e.betrag),
    e.rate && `${formatiereBetrag(e.rate)} im Monat`,
    e.umfang === "rest" && "der ganze Rest",
    ...e.bestandteile,
    e.versaeumnisurteil && "Versäumnisurteil",
    genannt && titelname(genannt),
  ]
    .filter(Boolean)
    .join(" · ");
}

/** Nichts mehr offen: durch Zahlungen oder, ganz oder zum Teil, durch einen Verzicht. */
export const ERLEDIGUNG: Record<Schemas["Erledigung"], string> = {
  bezahlt: "Bezahlt",
  erledigt: "Erledigt",
};
