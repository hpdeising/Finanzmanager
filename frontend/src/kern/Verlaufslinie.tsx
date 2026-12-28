// SPDX-License-Identifier: AGPL-3.0-or-later
// Beträge über die Zeit als Linie, höchstens drei Reihen (docs/design/haushaltsbuch/gestaltung.md,
// „Diagramme“). Die Legende nennt den letzten Wert; unter dem Zeiger nennt sie den der Stelle.
// Dieselben Zahlen stehen immer als Tabelle daneben (Fachkonzept Kap. 10), deshalb ist die
// Zeichnung selbst für Vorleseprogramme verborgen. Zahlen aus Beträgen entstehen hier nur für die
// Lage auf dem Bildschirm; angezeigt werden die Beträge des Servers.
import { useState, type PointerEvent } from "react";

import { formatiereBetrag } from "./geld";

export type Stelle = { name: string; kurz: string };
export type Reihe = { name: string; werte: string[] };

const ACHSE = new Intl.NumberFormat("de-DE", { maximumFractionDigits: 0 });

/** Runde Werte der Achse von oben nach unten; mit `abNull` ist die Null immer dabei. */
export function achsenwerte(werte: number[], abNull = true): number[] {
  const alle = abNull || werte.length === 0 ? [0, ...werte] : werte;
  const oben = Math.max(...alle);
  const unten = Math.min(...alle);
  const grob = Math.max(1, (oben - unten) / 4);
  const zehner = 10 ** Math.floor(Math.log10(grob));
  const schritt = ([1, 2, 5].find((f) => f * zehner >= grob) ?? 10) * zehner;
  const letzte = Math.floor(unten / schritt);
  // Ohne Unterschied zwischen den Werten bliebe sonst ein einziger Wert und keine Höhe.
  const erste = Math.max(Math.ceil(oben / schritt), letzte + 1);
  return Array.from({ length: erste - letzte + 1 }, (_, i) => (erste - i) * schritt);
}

export function Verlaufslinie({ stellen, reihen }: { stellen: Stelle[]; reihen: Reihe[] }) {
  const [gezeigt, setGezeigt] = useState<number | null>(null);
  const letzte = stellen.length - 1;
  if (letzte < 1) return null;
  const stelle = Math.min(gezeigt ?? letzte, letzte);
  const achse = achsenwerte(reihen.flatMap((r) => r.werte.map(Number)));
  const oben = achse[0]!;
  const hoehe = oben - achse.at(-1)!;
  const x = (i: number) => (i / letzte) * 100;
  const y = (wert: number) => ((oben - wert) / hoehe) * 100;
  function zeige(e: PointerEvent<HTMLDivElement>) {
    const { left, width } = e.currentTarget.getBoundingClientRect();
    const anteil = width === 0 ? 1 : (e.clientX - left) / width;
    setGezeigt(Math.max(0, Math.min(letzte, Math.round(anteil * letzte))));
  }
  return (
    <figure className="fm-verlaufslinie">
      <figcaption className="fm-verlaufslinie__legende">
        <span className="fm-fett">{stellen[stelle]!.name}</span>
        {reihen.map((r, nr) => (
          <span key={r.name}>
            <span className={`fm-verlaufslinie__farbe fm-verlaufslinie__farbe--${nr + 1}`} />
            {r.name}: <span className="fm-zahl">{formatiereBetrag(r.werte[stelle] ?? "")}</span>
          </span>
        ))}
      </figcaption>
      <div className="fm-verlaufslinie__bild" aria-hidden="true">
        <div className="fm-verlaufslinie__achse">
          {achse.map((wert) => (
            <span key={wert}>{ACHSE.format(wert)} €</span>
          ))}
        </div>
        <div
          className="fm-verlaufslinie__flaeche"
          onPointerMove={zeige}
          onPointerDown={zeige}
          onPointerLeave={() => setGezeigt(null)}
        >
          <svg viewBox="0 0 100 100" preserveAspectRatio="none" focusable="false">
            {achse.map((wert) => (
              <line
                key={wert}
                className={wert === 0 ? "fm-verlaufslinie__null" : "fm-verlaufslinie__raster"}
                x1="0"
                x2="100"
                y1={y(wert)}
                y2={y(wert)}
              />
            ))}
            {gezeigt !== null && (
              <line
                className="fm-verlaufslinie__null"
                x1={x(stelle)}
                x2={x(stelle)}
                y1="0"
                y2="100"
              />
            )}
            {reihen.map((r, nr) => (
              <polyline
                key={r.name}
                className={`fm-verlaufslinie__linie fm-verlaufslinie__linie--${nr + 1}`}
                points={r.werte.map((wert, i) => `${x(i)},${y(Number(wert))}`).join(" ")}
              />
            ))}
          </svg>
          {reihen.map((r, nr) => (
            <span
              key={r.name}
              className={`fm-verlaufslinie__punkt fm-verlaufslinie__farbe--${nr + 1}`}
              style={{ left: `${x(stelle)}%`, top: `${y(Number(r.werte[stelle]))}%` }}
            />
          ))}
        </div>
        <div className="fm-verlaufslinie__stellen">
          {stellen.map((s, i) => (
            <span key={s.name} style={{ left: `${x(i)}%` }}>
              {s.kurz}
            </span>
          ))}
        </div>
      </div>
    </figure>
  );
}
