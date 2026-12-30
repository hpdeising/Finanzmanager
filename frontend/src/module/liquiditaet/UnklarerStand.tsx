// SPDX-License-Identifier: AGPL-3.0-or-later
// Warnung, wenn die Vorschau mit einem Bestand rechnet, dessen Stand unklar ist (Fachkonzept
// Kap. 5.6 Nr. 11, E-78). Er kann in beide Richtungen falsch sein. An der Rechnung ändert sie nichts.
import { formatiereBetrag } from "../../kern/geld";
import { Meldung } from "../../kern/Meldung";

const AUFZAEHLUNG = new Intl.ListFormat("de-DE", { type: "conjunction" });

export function UnklarerStand({ namen, betrag }: { namen: string[]; betrag: string }) {
  const genannt = AUFZAEHLUNG.format(namen.map((name) => `„${name}“`));
  const summe = formatiereBetrag(betrag);
  return (
    <Meldung art="warning">
      {namen.length === 1
        ? `Der Stand von ${genannt} ist unklar. Die Vorschau rechnet mit ${summe}`
        : `Die Stände von ${genannt} sind unklar. Die Vorschau rechnet dafür mit zusammen ${summe}`}
      , das stimmt wahrscheinlich nicht. Wähle das ganze Konto oder gib die Stände der Töpfe an.{" "}
      <a className="kern-link" href="#/konten">
        Zu den Konten
      </a>
    </Meldung>
  );
}
