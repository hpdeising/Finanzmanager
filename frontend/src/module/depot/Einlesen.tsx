// SPDX-License-Identifier: AGPL-3.0-or-later
// Vorgänge einlesen: mit der Vorlage einer Bank oder mit frei zugeordneten Spalten (Fachkonzept
// Kap. 5.7, E-71, E-74). Erkennt das Programm den Auszug einer Bank, schlägt es ihre Vorlage vor.
import { useRef, useState } from "react";

import { api, fehlertext, type Schemas } from "../../kern/api/client";
import { Auswahl, Knopf, paare } from "../../kern/formular";
import { Meldung } from "../../kern/Meldung";
import { Auszug } from "./Auszug";
import { alsBase64 } from "../../kern/datei";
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
  const [erkannt, setErkannt] = useState<{ vorlage: Vorlage; datei: File } | null>(null);
  const [vorgabe, setVorgabe] = useState<File | null>(null);
  const [fehler, setFehler] = useState<string | null>(null);
  const zuletzt = useRef<File | null>(null);

  async function erkenne(datei: File | null) {
    zuletzt.current = datei;
    setErkannt(null);
    setFehler(null);
    if (datei === null) return;
    const inhalt = await alsBase64(datei).catch(() => "");
    const { data, error } = await api.POST("/api/depot/auszuege/erkennen", {
      body: { datei: inhalt },
    });
    if (zuletzt.current !== datei) return; // Inzwischen steht eine andere Datei da.
    if (!data) return setFehler(fehlertext(error));
    if (data.vorlage) setErkannt({ vorlage: data.vorlage, datei });
  }

  function wechsle(neu: Vorlage | "andere", datei: File | null) {
    zuletzt.current = null;
    setHerkunft(neu);
    setVorgabe(datei);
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
            <Knopf art="secondary" onClick={() => wechsle(erkannt.vorlage, erkannt.datei)}>
              {`Mit der Vorlage „${AUSZUGSVORLAGE[erkannt.vorlage]}“ einlesen`}
            </Knopf>
          </div>
        </>
      )}
      {herkunft === "andere" ? (
        <Vorgangsdatei
          depotId={depotId}
          uebernommen={uebernommen}
          gewaehlt={(datei) => void erkenne(datei)}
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
