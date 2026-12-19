// SPDX-License-Identifier: AGPL-3.0-or-later
// Ampel der Fristen im Dashboard und der Verjährung an der Akte (Fachkonzept Kap. 5.4, Kap. 10).
// Farbe und Tage bis zum Ende liefert das Backend nach einer Regel für beide; hier wird nur
// dargestellt, nichts berechnet. Die Farbe steht immer auch als Wort da.
import { type Schemas } from "../../kern/api/client";

const AMPEL: Record<Schemas["Ampel"], [string, string]> = {
  rot: ["Rot", "kern-badge--danger"],
  gelb: ["Gelb", "kern-badge--warning"],
  gruen: ["Grün", "kern-badge--success"],
};

export function Ampel({ ampel }: { ampel: Schemas["Ampel"] }) {
  const [wort, klasse] = AMPEL[ampel];
  return (
    <span className={`kern-badge ${klasse}`}>
      <span className="kern-label">{wort}</span>
    </span>
  );
}

/**
 * Tage bis zum Ende, wie sie das Backend liefert: 0 ist der letzte Tag, danach negativ.
 *
 * „abgelaufen“ ist ein Vorschlag für den Wortlaut, den der Maintainer entscheidet: Das Widget
 * zeigt nur Fristen, die heute oder später enden, und hatte dafür bisher keinen Text.
 */
export function restTage(tage: number): string {
  if (tage < 0) {
    return "abgelaufen";
  }
  return tage === 0 ? "heute" : tage === 1 ? "noch 1 Tag" : `noch ${tage} Tage`;
}
