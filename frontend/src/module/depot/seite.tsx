// SPDX-License-Identifier: AGPL-3.0-or-later
// Was sich die Reiter eines Depots teilen.
import type { ReactNode } from "react";

import type { Schemas } from "../../kern/api/client";
import { formatiereDatum } from "../../kern/datum";
import { formatiereBetrag } from "../../kern/geld";
import { stuecktext, type Depotdaten, type Wertpapier } from "./texte";

export type Papiere = Map<string, Wertpapier>;
type Posten = Schemas["DepotpostenAusgabe"];

export interface Seite {
  daten: Depotdaten;
  papiere: Papiere;
  /** Nach dem Speichern: Dialog schließen und neu laden. */
  mitSchluss: (schliessen: () => void) => () => void;
  tue: (anfrage: Promise<{ error?: unknown }>) => Promise<void>;
}

export const angaben = (teile: (string | null | undefined | false)[]) =>
  teile.filter(Boolean).join(" · ");

export function Postenliste({ posten, art }: { posten: Posten[]; art: Wertpapier["art"] | undefined }) {
  return (
    <ul>
      {posten.map((p) => (
        <li key={p.vorgang_id}>
          {formatiereDatum(p.angeschafft_am)}: {stuecktext(p.stueck, art)},{" "}
          {p.einstand === null ? "Einstand unbekannt" : `Einstand ${formatiereBetrag(p.einstand)}`}
        </li>
      ))}
    </ul>
  );
}

/** Eine Zahl mit Titel darüber und Bezug darunter; steht in einer `dl`. */
export function Kennzahl({
  titel,
  wert,
  richtung,
  children,
}: {
  titel: string;
  wert: string;
  /** Färbt Gewinn und Verlust; das Vorzeichen steht immer dabei. */
  richtung?: string | undefined;
  children?: ReactNode;
}) {
  return (
    <div className="fm-kennzahlen__feld">
      <dt>{titel}</dt>
      <dd>
        <span className={`fm-kennzahlen__wert ${richtung ?? ""}`}>{wert}</span>
        {children}
      </dd>
    </div>
  );
}
