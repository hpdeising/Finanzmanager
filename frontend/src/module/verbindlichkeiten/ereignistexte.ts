// SPDX-License-Identifier: AGPL-3.0-or-later
// Ereignisse und Merkmale einer Akte in Worten, für den Überblick und den Verlauf der Akte. Die
// Texte nennen nur, was der Server liefert; gerechnet wird hier nichts.
import { type Schemas } from "../../kern/api/client";
import { formatiereDatum } from "../../kern/datum";
import { formatiereBetrag } from "../../kern/geld";
import {
  BESTANDTEILART,
  BESTREITENSUMFANG,
  ERLASSUMFANG,
  MERKMAL,
  VERGLEICHSPARTEI,
} from "./texte";
import { titelText } from "./Titel";

/**
 * Angaben zur Eintragungsanordnung, zum Vertreterwechsel, zum Vergleich, zum Erlass oder der
 * Titel, auf den das Ereignis verweist, in einer Zeile (Fachkonzept Kap. 4.5, E-58, E-59); sonst
 * leer.
 */
export function angabenText(
  e: Schemas["EreignisAusgabe"],
  titel: Schemas["TitelAusgabe"][],
  bestandteile: Schemas["BestandteilAusgabe"][],
): string {
  if (e.titel_id) {
    const genannt = titel.find((t) => t.id === e.titel_id);
    return genannt ? titelText(genannt) : "";
  }
  if (e.typ === "forderung_bestritten") {
    return bestreitenText(e.umfang, e.bestritten_betrag);
  }
  if (e.typ === "vergleich_angeboten") {
    return angebotText(e.von, e.gueltig_bis);
  }
  if (e.typ === "vergleich_vereinbart") {
    return vereinbarungText(e.zahlbar_bis, e.rate);
  }
  if (e.typ === "erlass") {
    return erlassText(e.umfang, e.bestandteile, bestandteile);
  }
  if (e.typ === "nebenforderung_aufgeteilt") {
    return e.bestandteile.join(", ");
  }
  if (e.typ === "vertreterwechsel") {
    return e.vertreter ? e.vertreter.name : "kein Vertreter";
  }
  if (e.typ !== "eintragungsanordnung") return "";
  return [
    e.bekanntgabe_am ? `Bekanntgabe ${formatiereDatum(e.bekanntgabe_am)}` : null,
    e.dr_aktenzeichen,
    e.gerichtsvollzieher,
  ]
    .filter(Boolean)
    .join(" · ");
}

/** Umfang und bestrittener Betrag in Worten, etwa „teilweise bestritten: 250,00 €“ (E-57). */
export function bestreitenText(
  umfang: Schemas["EreignisAusgabe"]["umfang"],
  betrag: string | null,
): string {
  if (umfang !== "ganz" && umfang !== "teilweise") return "";
  return BESTREITENSUMFANG[umfang] + (betrag ? `: ${formatiereBetrag(betrag)}` : "");
}

// Angaben zum Erlass (E-58, P-27).
/** Umfang und gewählte Bestandteile, etwa „ein Betrag, nur auf: Vorgerichtliche Kosten“. */
function erlassText(
  umfang: Schemas["EreignisAusgabe"]["umfang"],
  gewaehlt: string[],
  bestandteile: Schemas["BestandteilAusgabe"][],
): string {
  if (umfang !== "rest" && umfang !== "betrag") return "";
  const namen = gewaehlt.map((kennung) => {
    const b = bestandteile.find((x) => x.kennung === kennung);
    return b ? BESTANDTEILART[b.art] : kennung;
  });
  return ERLASSUMFANG[umfang] + (namen.length > 0 ? `, nur auf: ${namen.join(", ")}` : "");
}

// Angaben zum Vergleich (E-58).
/** Wer den Vergleich anbietet und bis wann, etwa „vom Schuldner, gültig bis 31.01.2026“. */
function angebotText(von: Schemas["Vergleichspartei"] | null, gueltigBis: string | null): string {
  return [
    von ? `vom ${VERGLEICHSPARTEI[von]}` : null,
    gueltigBis ? `gültig bis ${formatiereDatum(gueltigBis)}` : null,
  ]
    .filter(Boolean)
    .join(", ");
}

/** Frist und Rate eines vereinbarten Vergleichs, etwa „zahlbar bis 31.12.2026, Rate 25,00 €“. */
function vereinbarungText(zahlbarBis: string | null, rate: string | null): string {
  return [
    zahlbarBis ? `zahlbar bis ${formatiereDatum(zahlbarBis)}` : null,
    rate ? `Rate ${formatiereBetrag(rate)}` : null,
  ]
    .filter(Boolean)
    .join(", ");
}

/**
 * Angaben, die die Oberfläche am Merkmal zeigt: Umfang, Betrag und Beginn des Bestreitens
 * (E-57), Angebot oder Vereinbarung eines Vergleichs (E-58); sonst keine.
 */
function merkmalsangaben(m: Schemas["Merkmal"], s: Schemas["StatusAusgabe"]): string[] {
  if (m === "bestritten" && s.bestreiten) {
    return [
      bestreitenText(s.bestreiten.umfang, s.bestreiten.betrag),
      `seit ${formatiereDatum(s.bestreiten.seit)}`,
    ];
  }
  if (m === "vergleich_offen" && s.vergleichsangebot) {
    const a = s.vergleichsangebot;
    return [
      formatiereBetrag(a.betrag),
      angebotText(a.von, a.gueltig_bis),
      `seit ${formatiereDatum(a.seit)}`,
    ];
  }
  if (m === "vergleich_vereinbart" && s.vergleich) {
    const v = s.vergleich;
    return [
      formatiereBetrag(v.betrag),
      vereinbarungText(v.zahlbar_bis, v.rate),
      `seit ${formatiereDatum(v.seit)}`,
    ];
  }
  return [];
}

/** Merkmale in Worten, mit ihren Angaben in Klammern (Kap. 6, E-57, E-58). */
export function merkmaleText(s: Schemas["StatusAusgabe"]): string {
  return s.merkmale
    .map((m) => {
      const angaben = merkmalsangaben(m, s).filter(Boolean);
      return angaben.length > 0 ? `${MERKMAL[m]} (${angaben.join(", ")})` : MERKMAL[m];
    })
    .join(", ");
}

/** Ereignisse der Übernahme mit Stand: Sie bleiben und lassen sich nicht löschen (E-65). */
export const UEBERNAHME_EREIGNISSE: ReadonlySet<Schemas["Ereignistyp"]> = new Set([
  "stand_uebernommen",
  "als_vollstaendig_markiert",
  "erledigt_uebernommen",
  "nebenforderung_aufgeteilt",
] as const);

/** Ein Betrag als Text ist null, etwa „0.00“. */
export function istNull(betrag: string): boolean {
  return /^-?0*(\.0*)?$/.test(betrag);
}
