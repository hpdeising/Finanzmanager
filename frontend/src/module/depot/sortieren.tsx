// SPDX-License-Identifier: AGPL-3.0-or-later
// Eine Tabelle sortieren (Fachkonzept Kap. 5.7 „Auswerten“ Nr. 6, E-82): über die Spaltenköpfe, in
// schmalen Karten über ein Auswahlfeld. Verglichen werden die genauen Werte, nicht der Text.
import { useState } from "react";

import { Auswahl, Knopf } from "../../kern/formular";
import { vergleicheZahlen } from "../../kern/geld";

export interface Spalte<Z> {
  name: string;
  titel: string;
  /** Genauer Wert zum Sortieren; null heißt, dass es keinen gibt. */
  wert: (zeile: Z) => string | null;
  /** Text statt Zahl; ein Klick beginnt dann mit A. */
  text?: boolean;
}

const alphabetisch = new Intl.Collator("de").compare;

/** Zeilen ohne Wert stehen in beiden Richtungen am Ende; bei Gleichstand entscheidet der Name. */
export function sortiere<Z>(
  zeilen: readonly Z[],
  spalte: Spalte<Z>,
  absteigend: boolean,
  name: (zeile: Z) => string,
): Z[] {
  const vergleiche = spalte.text ? alphabetisch : vergleicheZahlen;
  return zeilen
    .map((zeile) => ({ zeile, wert: spalte.wert(zeile), name: name(zeile) }))
    .sort((a, b) => {
      if (a.wert === null || b.wert === null) {
        return (
          Number(a.wert === null) - Number(b.wert === null) || alphabetisch(a.name, b.name)
        );
      }
      const folge = vergleiche(a.wert, b.wert);
      return (absteigend ? -folge : folge) || alphabetisch(a.name, b.name);
    })
    .map(({ zeile }) => zeile);
}

export interface Sortierung<Z> {
  spalte: Spalte<Z>;
  absteigend: boolean;
  /** Nach dieser Spalte sortieren; ist sie es schon, dreht die Reihenfolge um. */
  waehle: (name: string) => void;
}

export function useSortierung<Z>(spalten: readonly Spalte<Z>[], vorgabe: string): Sortierung<Z> {
  const [stand, setStand] = useState({ name: vorgabe, absteigend: true });
  const finde = (name: string) => spalten.find((s) => s.name === name) ?? spalten[0]!;
  return {
    spalte: finde(stand.name),
    absteigend: stand.absteigend,
    waehle: (name) =>
      setStand({
        name,
        absteigend: name === stand.name ? !stand.absteigend : !finde(name).text,
      }),
  };
}

export function Kopfzelle<Z>({
  spalte,
  sortierung: { spalte: aktiv, absteigend, waehle },
}: {
  spalte: Spalte<Z>;
  sortierung: Sortierung<Z>;
}) {
  const gewaehlt = spalte.name === aktiv.name;
  return (
    <th
      scope="col"
      className="kern-table__header"
      aria-sort={gewaehlt ? (absteigend ? "descending" : "ascending") : "none"}
    >
      <button type="button" className="fm-spaltenknopf" onClick={() => waehle(spalte.name)}>
        {spalte.titel}
        <span className="fm-spaltenknopf__pfeil" aria-hidden="true">
          {gewaehlt && (absteigend ? "▼" : "▲")}
        </span>
      </button>
    </th>
  );
}

/** Dasselbe für schmale Karten; dort hat die Tabelle keine Spalten mehr. */
export function Sortierwahl<Z>({
  id,
  spalten,
  sortierung: { spalte, absteigend, waehle },
}: {
  id: string;
  spalten: readonly Spalte<Z>[];
  sortierung: Sortierung<Z>;
}) {
  return (
    <div className="fm-sortierwahl">
      <Auswahl
        id={id}
        label="Sortieren nach"
        werte={spalten.map((s) => [s.name, s.titel] as const)}
        wert={spalte.name}
        setWert={(name) => name !== spalte.name && waehle(name)}
      />
      <Knopf art="secondary" onClick={() => waehle(spalte.name)}>
        {spalte.text
          ? absteigend
            ? "Von Z bis A"
            : "Von A bis Z"
          : absteigend
            ? "Größte zuerst"
            : "Kleinste zuerst"}
      </Knopf>
    </div>
  );
}
