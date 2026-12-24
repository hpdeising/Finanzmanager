// SPDX-License-Identifier: AGPL-3.0-or-later
// Kopf aller Seiten zu den Konten.
import { Reiterkopf } from "../../kern/Reiterkopf";

const BEREICHE = [
  ["#/konten", "Konten"],
  ["#/konten/umsaetze", "Umsätze"],
  ["#/konten/zuordnen", "Zuordnen"],
  ["#/konten/monat", "Monat"],
  ["#/konten/kategorien", "Kategorien"],
] as const;

export type Bereich = (typeof BEREICHE)[number][0];

export function Kontenkopf({ aktiv }: { aktiv: Bereich }) {
  return <Reiterkopf titel="Konten" name="Bereiche der Konten" bereiche={BEREICHE} aktiv={aktiv} />;
}
