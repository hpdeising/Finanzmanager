// SPDX-License-Identifier: AGPL-3.0-or-later
// Kopf aller Seiten zur Liquidität.
import { Reiterkopf } from "../../kern/Reiterkopf";

const BEREICHE = [
  ["#/liquiditaet", "Vorschau"],
  ["#/liquiditaet/posten", "Einnahmen und Ausgaben"],
  ["#/liquiditaet/staende", "Stände"],
] as const;

export function Liquiditaetskopf({ aktiv }: { aktiv: (typeof BEREICHE)[number][0] }) {
  return (
    <Reiterkopf
      titel="Liquidität"
      name="Bereiche der Liquidität"
      bereiche={BEREICHE}
      aktiv={aktiv}
    />
  );
}
