// SPDX-License-Identifier: AGPL-3.0-or-later
// Kurswert und Einstand aller Depots als zwei Linien (Fachkonzept Kap. 5.7, 10, E-83). Fehlt ein
// Kurs, reißen beide. Ein Punkt lässt sich mit Zeiger, Finger oder Pfeiltasten wählen; was er
// nennt, zeigt der Kopf des Widgets. Dieselben Zahlen stehen als Tabelle darunter. Zahlen aus
// Beträgen entstehen hier nur für die Lage auf dem Bildschirm.
import type { KeyboardEvent, PointerEvent } from "react";

import type { Schemas } from "../../kern/api/client";
import { formatiereDatum } from "../../kern/datum";
import { formatiereZahl } from "../../kern/geld";
import { achsenwerte } from "../../kern/Verlaufslinie";

export type Punkt = Schemas["VerlaufspunktAusgabe"];

const MONATE = "Jan Feb Mär Apr Mai Jun Jul Aug Sep Okt Nov Dez".split(" ");
const HOECHSTENS = 7;

/** Tage mit Beschriftung: Monatsanfänge in gleichem Abstand, bei wenigen Wochen Anfang und Ende. */
export function beschriftungen(von: string, bis: string): { tag: string; kurz: string }[] {
  const nummer = (tag: string) => Number(tag.slice(0, 4)) * 12 + Number(tag.slice(5, 7)) - 1;
  const [erster, letzter] = [nummer(von) + (von.endsWith("-01") ? 0 : 1), nummer(bis)];
  if (letzter - erster < 2) {
    return [...new Set([von, bis])].map((tag) => ({ tag, kurz: formatiereDatum(tag) }));
  }
  const jeder = (schritt: number) =>
    Array.from({ length: letzter - erster + 1 }, (_, i) => erster + i).filter(
      (n) => n % schritt === 0,
    );
  let schritt = 1;
  for (const naechster of [2, 3, 6, 12, 24, 60, 120, 240]) {
    if (jeder(schritt).length <= HOECHSTENS) break;
    schritt = naechster;
  }
  return jeder(schritt).map((n) => {
    const [jahr, monat] = [Math.floor(n / 12), n % 12];
    return {
      tag: `${jahr}-${String(monat + 1).padStart(2, "0")}-01`,
      kurz: schritt >= 12 ? String(jahr) : `${MONATE[monat]} ${String(jahr).slice(2)}`,
    };
  });
}

/** Zusammenhängende Stücke einer Reihe. */
function stuecke(punkte: Punkt[], reihe: "kurswert" | "einstand"): [string, number][][] {
  const ergebnis: [string, number][][] = [[]];
  for (const p of punkte) {
    const wert = p[reihe];
    if (wert === null) ergebnis.push([]);
    else ergebnis.at(-1)!.push([p.tag, Number(wert)]);
  }
  return ergebnis.filter((s) => s.length > 0);
}

export function Verlaufsbild({
  punkte,
  abNull,
  gewaehlt,
  waehle,
  text,
}: {
  punkte: Punkt[];
  /** Ob die Achse bei null beginnt; sonst darf sie höher beginnen. */
  abNull: boolean;
  gewaehlt: number | null;
  /** Mit null gilt wieder heute. */
  waehle: (stelle: number | null) => void;
  /** Was der gewählte Punkt sagt, für Vorleseprogramme. */
  text: string;
}) {
  const letzter = punkte.length - 1;
  const stelle = gewaehlt ?? letzter;
  const [von, bis] = [punkte[0]!.tag, punkte[letzter]!.tag];
  const spanne = Date.parse(bis) - Date.parse(von);
  const x = (tag: string) =>
    spanne === 0 ? 100 : ((Date.parse(tag) - Date.parse(von)) / spanne) * 100;
  const [kurswert, einstand] = [stuecke(punkte, "kurswert"), stuecke(punkte, "einstand")];
  const achse = achsenwerte(
    [...kurswert, ...einstand].flat().map(([, wert]) => wert),
    abNull,
  );
  const [oben, unten] = [achse[0]!, achse.at(-1)!];
  const y = (wert: number) => ((oben - wert) / (oben - unten)) * 100;
  const lage = ([tag, wert]: [string, number]) => `${x(tag)},${y(wert)}`;
  /** Ein Punkt allein steht doppelt da, sonst zeichnet der Browser nichts. */
  const punktliste = (s: [string, number][]) =>
    (s.length === 1 ? [s[0]!, s[0]!] : s).map(lage).join(" ");
  const allein = (s: unknown[]) => (s.length === 1 ? " fm-depotverlauf__linie--allein" : "");

  function zeige(e: PointerEvent<HTMLDivElement>) {
    const { left, width } = e.currentTarget.getBoundingClientRect();
    const ziel = width === 0 ? 100 : ((e.clientX - left) / width) * 100;
    const abstand = (i: number) => Math.abs(x(punkte[i]!.tag) - ziel);
    waehle(punkte.reduce((beste, _, i) => (abstand(i) < abstand(beste) ? i : beste), 0));
  }
  function taste(e: KeyboardEvent) {
    const ziel = {
      ArrowLeft: stelle - 1,
      ArrowDown: stelle - 1,
      ArrowRight: stelle + 1,
      ArrowUp: stelle + 1,
      PageDown: stelle - 4,
      PageUp: stelle + 4,
      Home: 0,
      End: letzter,
      Escape: letzter,
    }[e.key];
    if (ziel === undefined) return;
    e.preventDefault();
    waehle(Math.max(0, Math.min(letzter, ziel)));
  }

  const punkt = punkte[stelle]!;
  return (
    <div className="fm-verlaufslinie__bild fm-depotverlauf__zeichnung">
      <div className="fm-verlaufslinie__achse" aria-hidden="true">
        {achse.map((wert) => (
          <span key={wert}>{formatiereZahl(String(wert))} €</span>
        ))}
      </div>
      <div
        className="fm-verlaufslinie__flaeche"
        role="slider"
        tabIndex={0}
        aria-label="Tag im Verlauf"
        aria-valuemin={0}
        aria-valuemax={letzter}
        aria-valuenow={stelle}
        aria-valuetext={text}
        onKeyDown={taste}
        onPointerMove={zeige}
        onPointerDown={zeige}
        onPointerLeave={(e) => {
          // Ein Finger hebt sich ab, um zu lesen; ein Zeiger ist dann woanders.
          if (e.pointerType === "mouse") waehle(null);
        }}
      >
        <svg viewBox="0 0 100 100" preserveAspectRatio="none" focusable="false" aria-hidden="true">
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
          {kurswert
            .filter((s) => s.length > 1)
            .map((s) => (
              <polygon
                key={s[0]![0]}
                className="fm-depotverlauf__grund"
                points={`${x(s[0]![0])},100 ${punktliste(s)} ${x(s.at(-1)![0])},100`}
              />
            ))}
          {gewaehlt !== null && (
            <line
              className="fm-verlaufslinie__null"
              x1={x(punkt.tag)}
              x2={x(punkt.tag)}
              y1="0"
              y2="100"
            />
          )}
          {einstand.map((s) => (
            <polyline
              key={s[0]![0]}
              className={`fm-verlaufslinie__linie fm-depotverlauf__einstand${allein(s)}`}
              points={punktliste(s)}
            />
          ))}
          {kurswert.map((s) => (
            <polyline
              key={s[0]![0]}
              className={`fm-verlaufslinie__linie fm-verlaufslinie__linie--1${allein(s)}`}
              points={punktliste(s)}
            />
          ))}
        </svg>
        {punkt.kurswert !== null && (
          <span
            className="fm-verlaufslinie__punkt fm-verlaufslinie__farbe--1"
            style={{ left: `${x(punkt.tag)}%`, top: `${y(Number(punkt.kurswert))}%` }}
          />
        )}
      </div>
      <div className="fm-verlaufslinie__stellen fm-depotverlauf__stellen" aria-hidden="true">
        {beschriftungen(von, bis).map((b) => (
          <span key={b.tag} style={{ left: `${x(b.tag)}%` }}>
            {b.kurz}
          </span>
        ))}
      </div>
    </div>
  );
}
