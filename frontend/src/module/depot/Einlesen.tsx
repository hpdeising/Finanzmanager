// SPDX-License-Identifier: AGPL-3.0-or-later
// Vorgänge einlesen: mit der Vorlage einer Bank oder mit frei zugeordneten Spalten (Fachkonzept
// Kap. 5.7, E-71, E-74, E-79). Erkennt das Programm den Auszug einer Bank, schlägt es ihre Vorlage vor.
import { useRef, useState } from "react";

import { api, fehlertext, type Schemas } from "../../kern/api/client";
import { Auswahl, Knopf, paare } from "../../kern/formular";
import { Meldung } from "../../kern/Meldung";
import { Auszug } from "./Auszug";
import { alsInhalt, type Dateiauswahl } from "../../kern/datei";
import { AUSZUGSVORLAGE } from "./texte";
import { Vorgangsdatei } from "./Vorgangsdatei";

type Vorlage = Schemas["Auszugsvorlage"];

export function Einlesen({
  depotId,
  uebernommen,
}: {
  depotId: string;
  uebernommen: () => void;
}) {
  const [herkunft, setHerkunft] = useState<Vorlage | "andere">("andere");
  const [erkannt, setErkannt] = useState<{ vorlage: Vorlage; wahl: Dateiauswahl } | null>(null);
  const [vorgabe, setVorgabe] = useState<Dateiauswahl | null>(null);
  const [fehler, setFehler] = useState<string | null>(null);
  const zuletzt = useRef<Dateiauswahl | null>(null);

  async function erkenne(wahl: Dateiauswahl | null) {
    zuletzt.current = wahl;
    setErkannt(null);
    setFehler(null);
    if (wahl === null) return;
    const { data, error } = await api.POST("/api/depot/auszuege/erkennen", {
      body: await alsInhalt(wahl),
    });
    if (zuletzt.current !== wahl) return; // Inzwischen steht eine andere Datei da.
    if (!data) return setFehler(fehlertext(error));
    if (data.vorlage) setErkannt({ vorlage: data.vorlage, wahl });
  }

  function wechsle(neu: Vorlage | "andere", wahl: Dateiauswahl | null) {
    zuletzt.current = null;
    setHerkunft(neu);
    setVorgabe(wahl);
    setErkannt(null);
    setFehler(null);
  }

  return (
    <div className="kern-stack">
      <Auswahl
        id="e-herkunft"
        label="Woher kommt die Datei?"
        hinweis="Für die genannten Banken ordnest du keine Spalten zu."
        werte={[...paare(AUSZUGSVORLAGE), ["andere", "Andere Datei"]]}
        wert={herkunft}
        setWert={(neu) => wechsle(neu, null)}
      />
      {fehler && <Meldung art="danger">{fehler}</Meldung>}
      {erkannt && (
        <>
          <Meldung art="info">
            Das sieht nach einem Auszug von {AUSZUGSVORLAGE[erkannt.vorlage]} aus. Mit der passenden
            Vorlage ordnest du keine Spalten zu.
          </Meldung>
          <div>
            <Knopf art="secondary" onClick={() => wechsle(erkannt.vorlage, erkannt.wahl)}>
              {`Mit der Vorlage „${AUSZUGSVORLAGE[erkannt.vorlage]}“ einlesen`}
            </Knopf>
          </div>
        </>
      )}
      {herkunft === "andere" ? (
        <Vorgangsdatei
          depotId={depotId}
          uebernommen={uebernommen}
          gewaehlt={(wahl) => void erkenne(wahl)}
        />
      ) : (
        <Auszug
          key={herkunft}
          depotId={depotId}
          vorlage={herkunft}
          vorgabe={vorgabe}
          uebernommen={uebernommen}
        />
      )}
    </div>
  );
}
