// SPDX-License-Identifier: AGPL-3.0-or-later
// Stand der Sicherung (Fachkonzept 11.1): Das Widget „Sicherung“ des Kerns zeigt im Dashboard
// nur den Zeitpunkt der letzten Sicherung. Bleibt sie aus, warnt allein das Banner über allen
// Seiten, auch über der Übersicht: nach einem gescheiterten Versuch, wenn die letzte Sicherung älter als 36 Stunden ist
// oder wenn es noch keine gibt. Die Warnung lässt sich nicht schließen; sie verschwindet erst
// mit der nächsten erfolgreichen Sicherung. Dafür fragt sie den Stand beim Seitenwechsel und
// jede Minute neu ab. Der Import dieser Datei registriert das Widget beim Kern.
import { useEffect, useState } from "react";

import { api, fehlertext, type Schemas } from "./api/client";
import { WARTEN_HOECHSTENS, WidgetLaedt, WidgetSatz } from "./dashboard/bausteine";
import { registriereWidget, type WidgetEigenschaften } from "./dashboard/register";
import { formatiereZeitpunkt } from "./datum";
import { Meldung } from "./Meldung";
import { SichernBefehl } from "./SichernBefehl";

type Stand = Schemas["SicherungsstandAusgabe"];
type Warnung = NonNullable<Stand["warnung"]>;

/** Abstand zwischen zwei Abfragen der Warnung, in Millisekunden. */
export const ABSTAND = 60_000;

const GRUND: Record<Warnung, string> = {
  ziel_ohne_markierung:
    "Sicherung gescheitert: Ziel nicht eingehängt oder falsch gewählt. Ist die Platte oder das NAS verbunden?",
  fehlgeschlagen: "Sicherung gescheitert.",
  veraltet: "Die letzte Sicherung ist älter als 36 Stunden.",
  keine: "Es gibt noch keine Sicherung.",
};

function letzteSicherung(stand: Stand): string {
  return `Letzte Sicherung: ${
    stand.letzte_sicherung ? formatiereZeitpunkt(stand.letzte_sicherung) : "noch keine"
  }`;
}

function Rat() {
  return (
    <>
      Lege jetzt eine an: im Ordner des Finanzmanagers <SichernBefehl />.
    </>
  );
}

/**
 * ``geprueft`` meldet nach jeder Antwort, dass feststeht, ob die Warnung zu sehen ist; bleibt die
 * Antwort aus, nach der Höchstwartezeit der Übersicht. Eine spätere Warnung erscheint trotzdem.
 */
export function SicherungsWarnung({
  abstand = ABSTAND,
  geprueft,
}: {
  abstand?: number;
  geprueft?: () => void;
}) {
  const [stand, setStand] = useState<Stand | null>(null);

  useEffect(() => {
    let aktiv = true;
    function frage() {
      void api
        .GET("/api/sicherungsstand")
        .then(({ data }) => {
          if (aktiv) {
            setStand(data ?? null);
          }
        })
        .finally(() => {
          // Die Antwort einer abgebauten Warnung zählt nicht; sie steht nirgends.
          if (aktiv) {
            geprueft?.();
          }
        });
    }
    frage();
    const grenze = setTimeout(() => geprueft?.(), WARTEN_HOECHSTENS);
    const zeitgeber = setInterval(frage, abstand);
    window.addEventListener("hashchange", frage);
    return () => {
      aktiv = false;
      clearTimeout(grenze);
      clearInterval(zeitgeber);
      window.removeEventListener("hashchange", frage);
    };
  }, [abstand, geprueft]);

  if (!stand?.warnung) {
    return null;
  }
  return (
    <section aria-label="Warnung zur Sicherung" className="fm-sicherungswarnung">
      <Meldung art="warning">
        {GRUND[stand.warnung]} {stand.letzte_sicherung && `${letzteSicherung(stand)}. `}
        <Rat />
      </Meldung>
    </section>
  );
}

export function SicherungWidget({ pfad }: WidgetEigenschaften) {
  const [stand, setStand] = useState<Stand | null>(null);
  const [fehler, setFehler] = useState<string | null>(null);

  useEffect(() => {
    // Der Pfad kommt vom Kern und ist immer /api/sicherungsstand.
    void api.GET(pfad as "/api/sicherungsstand").then(({ data, error }) => {
      if (error || !data) {
        setFehler(fehlertext(error));
      } else {
        setStand(data);
      }
    });
  }, [pfad]);

  if (fehler) {
    return <Meldung art="danger">{fehler}</Meldung>;
  }
  if (!stand) {
    return <WidgetLaedt />;
  }
  // Bleibt die Sicherung aus, warnt das Banner über der Seite (SicherungsWarnung); das Widget
  // zeigt nur den Stand, keinen zweiten Warnkasten.
  return <WidgetSatz>{letzteSicherung(stand)}</WidgetSatz>;
}

registriereWidget("kern.sicherung", SicherungWidget);
