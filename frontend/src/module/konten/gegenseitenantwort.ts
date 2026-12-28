// SPDX-License-Identifier: AGPL-3.0-or-later
// Eigene Konten, die nur als Gegenseite vorkommen (Fachkonzept Kap. 5.10 und 8, E-80): die Antworten
// der Person, die Konten, die dabei zur Wahl stehen, und das Laden der Vorschläge.
import { useCallback, useEffect, useState } from "react";

import { api, fehlertext, type Schemas } from "../../kern/api/client";
import { formatiereBetrag, istNull } from "../../kern/geld";
import type { Vorschau } from "./auszug";
import { beschreibbar, hauptkonten, kontotitel, type Konto } from "./texte";

export type Vorschlag = Schemas["GegenseitenvorschlagAusgabe"];
/** Beim Einlesen kann ein Konto auch erst mit der Datei oder einem anderen Vorschlag entstehen. */
export type Antwort = Omit<Schemas["GegenseiteZurDateiEingabe"], "kennung">;
export type Antworten = ReadonlyMap<string, Antwort>;

/** Ein Konto, das zur Wahl steht. */
export interface Ziel {
  /** Wert in der Auswahl. */
  wert: string;
  name: string;
  angabe: Pick<Antwort, "konto_id" | "konto_nummer" | "wie">;
}

const ausDatei = (nummer: number) => `datei-${nummer}`;

const inDatei = (v: Vorschau | null) =>
  (v?.konten ?? []).filter((k) => k.wahl === "neu" && k.weg !== "offen");

const alsZiel = ({ nummer, name }: { nummer: number; name: string }): Ziel => ({
  wert: ausDatei(nummer),
  name: `${name} (neu aus dieser Datei)`,
  angabe: { konto_nummer: nummer },
});

/** Welches Konto es sein kann. */
export function ziele(
  konten: Konto[],
  vorschau: Vorschau | null,
  antworten: Antworten,
  kennung: string,
): Ziel[] {
  return [
    ...beschreibbar(konten)
      .filter((k) => !k.topf)
      .map((k) => ({ wert: k.id, name: kontotitel(konten, k.id), angabe: { konto_id: k.id } })),
    ...inDatei(vorschau).map(alsZiel),
    ...[...antworten]
      .filter(([andere, antwort]) => antwort.neu && andere !== kennung)
      .map(([andere, antwort]) => ({
        wert: `wie-${andere}`,
        name: `${antwort.neu!.name} (neu aus einem anderen Vorschlag)`,
        angabe: { wie: andere },
      })),
  ];
}

/** Unter welchem Konto ein neues stehen kann. */
export const darueber = (konten: Konto[], vorschau: Vorschau | null): Ziel[] => [
  ...hauptkonten(konten, null).map((k) => ({
    wert: k.id,
    name: kontotitel(konten, k.id),
    angabe: { konto_id: k.id },
  })),
  ...inDatei(vorschau)
    .filter((k) => k.unter_id === null && k.unter_nummer === null)
    .map(alsZiel),
];

/** Vorbelegtes Hauptkonto; leer, wenn es nicht zur Wahl steht. */
export function vermutetesHauptkonto(v: Vorschlag, wahl: Ziel[]): string {
  const wert = v.hauptkonto_id ?? (v.hauptkonto_nummer === null ? "" : ausDatei(v.hauptkonto_nummer));
  return wahl.some((z) => z.wert === wert) ? wert : "";
}

/** Antwort eintragen oder mit `null` zurücknehmen; wer auf ein neues Konto daraus verweist, verliert sie. */
export function mitAntwort(alt: Antworten, kennung: string, antwort: Antwort | null): Antworten {
  const neu = new Map(alt);
  if (antwort) neu.set(kennung, antwort);
  else neu.delete(kennung);
  return ohneWaisen(neu);
}

const ohneWaisen = (antworten: Antworten): Antworten =>
  new Map([...antworten].filter(([, a]) => !a.wie || antworten.get(a.wie)?.neu));

/** Antworten, deren Vorschlag es nach einer anderen Entscheidung noch gibt. */
export const nochGefragt = (antworten: Antworten, vorschlaege: Vorschlag[]): Antworten =>
  ohneWaisen(new Map([...antworten].filter(([k]) => vorschlaege.some((v) => v.kennung === k))));

/** "Hinein 500,00 €, heraus 20,00 €", je Währung. */
export const flusstext = (fluesse: Schemas["FlussAusgabe"][]) =>
  fluesse
    .map(
      (f) =>
        `Hinein ${formatiereBetrag(f.hinein, f.waehrung)}, heraus ${formatiereBetrag(f.heraus, f.waehrung)}`,
    )
    .join(" · ");

/** Statt einer Vermutung, wenn der Text nur das Konto des Umsatzes selbst nennt. */
export function unbekannteSeite({ fluesse }: Vorschlag): string {
  const hinaus = fluesse.some((f) => !istNull(f.hinein));
  const herein = fluesse.some((f) => !istNull(f.heraus));
  if (hinaus && herein) return "Welches Konto es ist, nennt der Text nicht.";
  return herein
    ? "Woher das Geld kam, nennt der Text nicht."
    : "Wohin das Geld ging, nennt der Text nicht.";
}

/** Nur die eigenen Namen, ohne die Vorschläge zu allen Umsätzen zu berechnen. */
export function useEigeneNamen() {
  const [namen, setNamen] = useState<Schemas["EigenerNameAusgabe"][] | null>(null);
  const lade = useCallback(async () => {
    const { data } = await api.GET("/api/konten/gegenseiten/namen");
    if (data) setNamen(data);
  }, []);
  useEffect(() => void lade(), [lade]);
  return { namen, lade };
}

/** Vorschläge zu schon eingelesenen Umsätzen, frühere Antworten und eigene Namen. */
export function useGegenseiten() {
  const [daten, setDaten] = useState<Schemas["GegenseitenAusgabe"] | null>(null);
  const [fehler, setFehler] = useState<string | null>(null);
  const lade = useCallback(async () => {
    const { data, error } = await api.GET("/api/konten/gegenseiten");
    if (data) setDaten(data);
    setFehler(data ? null : fehlertext(error));
  }, []);
  useEffect(() => void lade(), [lade]);
  return { daten, fehler, lade };
}
