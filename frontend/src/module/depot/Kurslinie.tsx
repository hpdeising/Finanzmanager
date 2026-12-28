// SPDX-License-Identifier: AGPL-3.0-or-later
// Kurse der zwölf Monate als kleine Linie (Fachkonzept Kap. 5.7 „Auswerten“ Nr. 7, E-82). Fehlen
// mehr als 31 Tage, reißt sie; ein Kurs für sich ist ein Punkt. Zahlen entstehen hier nur für die
// Lage auf dem Bildschirm. Alle Kurse stehen als Tabelle in den Einzelheiten.
import { kurstext, type Auswertung, type Auswertungszeile, type Wertpapierart } from "./texte";

const BREITE = 96;
const HOEHE = 28;
const RAND = 3;
export const ZU_WENIGE = "Zu wenige Kurse";

export function Kurslinie({
  kurse,
  art,
  auswertung: { beginn, stichtag },
}: {
  kurse: Auswertungszeile["kurse"];
  art: Wertpapierart | undefined;
  auswertung: Auswertung;
}) {
  const alle = kurse.flat();
  if (alle.length < 2) return <span className="fm-klein fm-leise">{ZU_WENIGE}</span>;
  const werte = alle.map((k) => Number(k.kurs));
  const [unten, oben] = [Math.min(...werte), Math.max(...werte)];
  const [von, bis] = [Date.parse(beginn), Date.parse(stichtag)];
  const x = (tag: string) => RAND + ((Date.parse(tag) - von) / (bis - von)) * (BREITE - 2 * RAND);
  const y = (kurs: string) =>
    oben === unten
      ? HOEHE / 2
      : HOEHE - RAND - ((Number(kurs) - unten) / (oben - unten)) * (HOEHE - 2 * RAND);
  const text = `Kurs in 12 Monaten von ${kurstext(alle[0]!.kurs, art)} auf ${kurstext(alle.at(-1)!.kurs, art)}`;
  return (
    <svg
      className="fm-kurslinie"
      width={BREITE}
      height={HOEHE}
      viewBox={`0 0 ${BREITE} ${HOEHE}`}
      role="img"
      aria-label={text}
    >
      <title>{text}</title>
      {kurse.map((teil) =>
        teil.length === 1 ? (
          <circle key={teil[0]!.tag} cx={x(teil[0]!.tag)} cy={y(teil[0]!.kurs)} r="1.5" />
        ) : (
          <polyline
            key={teil[0]!.tag}
            points={teil.map((k) => `${x(k.tag).toFixed(1)},${y(k.kurs).toFixed(1)}`).join(" ")}
          />
        ),
      )}
    </svg>
  );
}
