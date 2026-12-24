// SPDX-License-Identifier: AGPL-3.0-or-later
// Kopf aller Seiten zu den Konten: Überschrift und Reiter, jeder mit eigener Adresse.
import { useEffect, useRef } from "react";

import { rueckeInSicht } from "../../kern/leiste";

export const BEREICHE = [
  ["#/konten", "Konten"],
  ["#/konten/umsaetze", "Umsätze"],
  ["#/konten/zuordnen", "Zuordnen"],
  ["#/konten/monat", "Monat"],
  ["#/konten/kategorien", "Kategorien"],
] as const;

export type Bereich = (typeof BEREICHE)[number][0];

export function Kontenkopf({ aktiv }: { aktiv: Bereich }) {
  const leiste = useRef<HTMLElement>(null);
  // Der aktive Reiter liegt sichtbar in der Leiste, auch wenn sie in schmalen Fenstern scrollt.
  useEffect(() => {
    const eintrag = leiste.current?.querySelector<HTMLElement>("[aria-current='page']");
    if (leiste.current && eintrag) rueckeInSicht(leiste.current, eintrag);
  }, [aktiv]);
  return (
    <>
      <h1 className="kern-heading-large">Konten</h1>
      <nav ref={leiste} className="fm-reiter" aria-label="Bereiche der Konten">
        {BEREICHE.map(([ziel, name]) => (
          <a
            key={ziel}
            className="fm-reiter__eintrag"
            href={ziel}
            aria-current={ziel === aktiv ? "page" : undefined}
          >
            {name}
          </a>
        ))}
      </nav>
    </>
  );
}
