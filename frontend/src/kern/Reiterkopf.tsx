// SPDX-License-Identifier: AGPL-3.0-or-later
// Kopf einer Gruppe von Seiten: Überschrift und Reiter, jeder mit eigener Adresse.
import { useEffect, useRef } from "react";

import { rueckeInSicht } from "./leiste";

export function Reiterkopf<T extends string>({
  titel,
  name,
  bereiche,
  aktiv,
}: {
  titel: string;
  /** Name der Leiste für Screenreader, etwa „Bereiche der Konten“. */
  name: string;
  bereiche: readonly (readonly [T, string])[];
  aktiv: T;
}) {
  const leiste = useRef<HTMLElement>(null);
  // Der aktive Reiter liegt sichtbar in der Leiste, auch wenn sie in schmalen Fenstern scrollt.
  useEffect(() => {
    const eintrag = leiste.current?.querySelector<HTMLElement>("[aria-current='page']");
    if (leiste.current && eintrag) rueckeInSicht(leiste.current, eintrag);
  }, [aktiv]);
  return (
    <>
      <h1 className="kern-heading-large">{titel}</h1>
      <nav ref={leiste} className="fm-reiter" aria-label={name}>
        {bereiche.map(([ziel, text]) => (
          <a
            key={ziel}
            className="fm-reiter__eintrag"
            href={ziel}
            aria-current={ziel === aktiv ? "page" : undefined}
          >
            {text}
          </a>
        ))}
      </nav>
    </>
  );
}
