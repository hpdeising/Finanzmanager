// SPDX-License-Identifier: AGPL-3.0-or-later
// Hinweise auf fehlende Kurse im Widget „Vermögen in deinen Depots“ (Fachkonzept Kap. 5.7 Nr. 10,
// Kap. 10, E-83): Der Satz lässt sich aufklappen und nennt dann die Wertpapiere, zuerst zehn.
import { ChevronDown } from "lucide-react";
import { useLayoutEffect, useRef, useState } from "react";

import type { Schemas } from "../../kern/api/client";
import { formatiereDatum } from "../../kern/datum";
import { NICHT_LESBAR } from "./texte";

type Fehlend = Schemas["FehlendAusgabe"];
type Papier = Schemas["KurslosesPapierAusgabe"];

const ZUERST = 10;

const punkte = (n: number) => (n === 1 ? "1 Punkt" : `${n} Punkte`);

/** Bei einer Lücke der früheste fehlende Punkt und ihre Zahl. */
export const luecke = ({ papier, ab, punkte: n }: Fehlend): Eintrag => ({
  papier,
  text: `ab ${formatiereDatum(ab)}, ${punkte(n)} ohne Kurs`,
});
export const ganz = ({ papier, punkte: n }: Fehlend): Eintrag => ({
  papier,
  text: `${punkte(n)} ohne Kurs`,
});

export type Eintrag = { papier: Papier; text?: string };

export function Fehlende({
  satz,
  eintraege,
  vorher,
  nachher,
}: {
  satz: string;
  eintraege: Eintrag[];
  /** Vor dem Auf- oder Zuklappen. */
  vorher: () => void;
  /** Danach, mit dem neuen Stand. */
  nachher: (offen: boolean) => void;
}) {
  const [alle, setAlle] = useState(false);
  const rest = useRef<HTMLAnchorElement>(null);
  // Der Knopf ist nach dem Klick weg; weiter geht es beim ersten der neuen Namen.
  useLayoutEffect(() => {
    if (alle) rest.current?.focus();
  }, [alle]);
  const sichtbar = alle ? eintraege : eintraege.slice(0, ZUERST);
  return (
    <details className="fm-aufklapper" onToggle={(e) => nachher(e.currentTarget.open)}>
      <summary onClick={vorher}>
        <span>{satz}</span>
        <ChevronDown aria-hidden="true" className="fm-symbol" />
      </summary>
      <ul>
        {sichtbar.map(({ papier: p, text }, i) => (
          <li key={p.id}>
            <a
              ref={i === ZUERST ? rest : undefined}
              className="kern-link fm-umbruch"
              href={`#/depot/wertpapiere/${p.id}`}
            >
              {p.name ?? `${NICHT_LESBAR} (${p.isin})`}
            </a>
            {[p.art === "anleihe" && "Anleihe", text]
              .filter(Boolean)
              .map((teil) => ` · ${teil}`)
              .join("")}
          </li>
        ))}
      </ul>
      {sichtbar.length < eintraege.length && (
        <button type="button" className="kern-btn kern-btn--tertiary" onClick={() => setAlle(true)}>
          <span className="kern-label">Alle {eintraege.length} anzeigen</span>
        </button>
      )}
      {sichtbar.some(({ papier }) => papier.art === "anleihe") && (
        <p>
          Für Anleihen gibt es keinen Abruf. Ihre Kurse trägst du von Hand ein oder liest sie aus
          einer Datei ein.
        </p>
      )}
    </details>
  );
}
