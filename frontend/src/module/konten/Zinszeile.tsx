// SPDX-License-Identifier: AGPL-3.0-or-later
// Tägliche Zinsen eines Geldmarktfonds in einem Monat als eine Zeile der Umsatzliste (Fachkonzept
// Kap. 5.11, E-84). Aufgeklappt stehen die einzelnen Tage da.
import { ChevronDown } from "lucide-react";
import type { ReactNode } from "react";

import type { Schemas } from "../../kern/api/client";
import { formatiereBetrag, istNull } from "../../kern/geld";

export function Zinszeile({
  zinsen: z,
  waehrung,
  monat,
  konto,
  children,
}: {
  zinsen: Schemas["ZinsmonatAusgabe"];
  waehrung: string;
  /** "April 2026" */
  monat: string;
  /** Nur, wenn die Liste mehrere Konten zeigen kann. */
  konto: string | null;
  children: ReactNode;
}) {
  const neben = [
    `${z.umsatz_ids.length} Tage`,
    !istNull(z.gebuehren) &&
      `nach Abzug von ${formatiereBetrag(z.gebuehren, waehrung)} Gebühren`,
    konto,
  ].filter(Boolean);
  return (
    <li className="fm-zeile">
      <details className="fm-aufklapper fm-zinszeile">
        <summary>
          <ChevronDown aria-hidden="true" className="fm-symbol" />
          <span className="fm-zinszeile__titel">
            <span>Zinsen im {monat}</span>
            <span className="fm-klein fm-leise fm-umbruch">{neben.join(" · ")}</span>
          </span>
          <span className="fm-betrag fm-fett">{formatiereBetrag(z.betrag, waehrung)}</span>
        </summary>
        <ul className="fm-zeilen">{children}</ul>
      </details>
    </li>
  );
}
