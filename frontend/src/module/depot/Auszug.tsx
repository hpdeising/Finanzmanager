// SPDX-License-Identifier: AGPL-3.0-or-later
// Auszug einer Bank mit fester Vorlage einlesen: Datei wählen, Kürzel zuordnen, ansehen,
// übernehmen (Fachkonzept Kap. 5.7; E-74, E-79). Die Datei bleibt im Browser, bis alles übernommen ist,
// und geht bei jedem Schritt mit; der Server speichert sie nicht.
import { useCallback, useEffect, useRef, useState, type FormEvent } from "react";

import { api, fehlertext, type Schemas } from "../../kern/api/client";
import { Absenden } from "../../kern/formular";
import { Meldung } from "../../kern/Meldung";
import type { Kursabrufstand } from "./abruf";
import { Auszugskuerzel } from "./Auszugskuerzel";
import { Auszugsvorschau } from "./Auszugsvorschau";
import { alsInhalt, type Dateiauswahl, type Dateiinhalt } from "../../kern/datei";
import { Dateifeld } from "./Datei";
import { AUSZUGSVORLAGE, type Wertpapier } from "./texte";

type Vorschau = Schemas["AuszugVorschau"];
type Vorlage = Schemas["Auszugsvorlage"];

const NOCH_KEINE_WERTPAPIERE: Wertpapier[] = [];
const NICHTS_GELESEN: Dateiinhalt = { datei: "" };

export function Auszug({
  depotId,
  vorlage,
  vorgabe,
  uebernommen,
}: {
  depotId: string;
  vorlage: Vorlage;
  /** Schon gewählte Datei; sie wird gleich gelesen. */
  vorgabe: Dateiauswahl | null;
  uebernommen: () => void;
}) {
  const [wahl, setWahl] = useState(vorgabe);
  const [inhalt, setInhalt] = useState(NICHTS_GELESEN);
  const [vorschau, setVorschau] = useState<Vorschau | null>(null);
  const [papiere, setPapiere] = useState(NOCH_KEINE_WERTPAPIERE);
  const [kursabruf, setKursabruf] = useState<Kursabrufstand | null>(null);
  const [zuordnen, setZuordnen] = useState(false);
  const [anzahl, setAnzahl] = useState<number | null>(null);
  const [fehler, setFehler] = useState<string | null>(null);
  const [laeuft, setLaeuft] = useState(false);
  const [lauf, setLauf] = useState(0);

  const ladePapiere = useCallback(async () => {
    const { data } = await api.GET("/api/depot/wertpapiere");
    if (data) setPapiere(data);
  }, []);

  const lies = useCallback(
    async (roh: Dateiinhalt): Promise<Vorschau | null> => {
      setLaeuft(true);
      const [{ data, error }] = await Promise.all([
        api.POST("/api/depot/depots/{depot_id}/auszug/vorschau", {
          params: { path: { depot_id: depotId } },
          body: { ...roh, vorlage },
        }),
        ladePapiere(),
      ]);
      setLaeuft(false);
      setFehler(data ? null : fehlertext(error));
      setVorschau(data ?? null);
      setLauf((n) => n + 1); // Neue Vorschau, neue Auswahl.
      return data ?? null;
    },
    [depotId, vorlage, ladePapiere],
  );

  const oeffne = useCallback(
    async (gewaehlt: Dateiauswahl) => {
      setAnzahl(null);
      const roh = await alsInhalt(gewaehlt);
      setInhalt(roh);
      const [neu, abruf] = await Promise.all([lies(roh), api.GET("/api/depot/kursabruf")]);
      setKursabruf(abruf.data ?? null);
      setZuordnen(neu?.kuerzel.some((k) => k.wertpapier_id === null) ?? false);
    },
    [lies],
  );

  const begonnen = useRef(false);
  useEffect(() => {
    if (vorgabe === null || begonnen.current) return;
    begonnen.current = true;
    void oeffne(vorgabe);
  }, [vorgabe, oeffne]);

  function absenden(ereignis: FormEvent) {
    ereignis.preventDefault();
    if (wahl === null) return setFehler("Wähle eine Datei.");
    void oeffne(wahl);
  }

  function schliesse() {
    setVorschau(null);
    setInhalt(NICHTS_GELESEN);
    setWahl(null);
    setFehler(null);
  }

  if (vorschau === null) {
    return (
      <form className="kern-stack" onSubmit={absenden} aria-label="Auszug wählen">
        {anzahl !== null && (
          <Meldung art="success">
            {anzahl === 1 ? "Ein Vorgang ist" : `${anzahl} Vorgänge sind`} im Depot. Vergleiche den
            Bestand mit der App deiner Bank.
          </Meldung>
        )}
        {fehler && <Meldung art="danger">{fehler}</Meldung>}
        <p className="kern-body">
          Lade den Auszug bei {AUSZUGSVORLAGE[vorlage]} herunter und wähle ihn hier.
        </p>
        <Dateifeld wahl={wahl} setWahl={setWahl} />
        {vorgabe !== null && wahl?.datei === vorgabe.datei && (
          <p className="fm-klein fm-leise fm-umbruch">Gewählt: {vorgabe.datei.name}</p>
        )}
        <Absenden laeuft={laeuft}>{laeuft ? "Wird gelesen …" : "Auszug ansehen"}</Absenden>
      </form>
    );
  }
  if (zuordnen) {
    return (
      <Auszugskuerzel
        kuerzel={vorschau.kuerzel}
        vorlage={vorlage}
        datei={inhalt}
        papiere={papiere}
        kursabruf={kursabruf}
        laeuft={laeuft}
        geaendert={async (kuerzel, id) => {
          await ladePapiere();
          setVorschau({
            ...vorschau,
            kuerzel: vorschau.kuerzel.map((k) =>
              k.kuerzel === kuerzel ? { ...k, wertpapier_id: id } : k,
            ),
          });
        }}
        weiter={() => void lies(inhalt).then(() => setZuordnen(false))}
      />
    );
  }
  return (
    <Auszugsvorschau
      key={lauf}
      depotId={depotId}
      vorlage={vorlage}
      datei={inhalt}
      vorschau={vorschau}
      papiere={papiere}
      zuordnen={() => setZuordnen(true)}
      abbrechen={schliesse}
      neuLesen={() => void lies(inhalt)}
      fertig={(zahl) => {
        schliesse();
        setAnzahl(zahl);
        uebernommen();
      }}
    />
  );
}
