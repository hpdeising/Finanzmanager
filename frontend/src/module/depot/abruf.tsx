// SPDX-License-Identifier: AGPL-3.0-or-later
// Kurse im Hintergrund abrufen (Fachkonzept Kap. 5.7, E-73): beim ersten Öffnen des Depots an
// einem Tag, ohne dass die Seite wartet. Ob es heute noch dran ist, entscheidet der Server. Ein
// gescheiterter Abruf wiederholt sich nicht von selbst.
import { useCallback, useEffect, useRef, useState } from "react";

import { api, type Schemas } from "../../kern/api/client";
import { formatiereZeitpunkt } from "../../kern/datum";
import { Meldung } from "../../kern/Meldung";

export type Kursabrufstand = Schemas["KursabrufAusgabe"];

/** Der laufende Abruf dieses Fensters. Wer die Seite wechselt, wartet auf denselben. */
let laufend: Promise<unknown> | null = null;

async function hole(): Promise<Kursabrufstand | null> {
  const { data } = await api.GET("/api/depot/kursabruf");
  return data ?? null;
}

export const ohneKennung = (stand: Kursabrufstand) =>
  stand.braucht_kennung
    ? stand.papiere.filter((p) => !p.anleihe && p.kennung === null).length
    : 0;

/** Kennungen in fremder Währung, für die noch keine Wechselkurse geladen werden dürfen (E-75). */
export const ohneZustimmung = (stand: Kursabrufstand) =>
  stand.ezb_zugestimmt
    ? 0
    : stand.papiere.filter((p) => p.waehrung !== null && p.waehrung !== "EUR").length;

const wertpapiere = (anzahl: number) =>
  anzahl === 1 ? "ein Wertpapier" : `${anzahl} Wertpapiere`;

/** Was ein Abruf nicht geschafft hat; ``null``, wenn er vollständig war. */
export function abruffehler(stand: Kursabrufstand): string | null {
  const { letzter } = stand;
  if (!letzter?.meldung) return null;
  const fehlt =
    letzter.offen > 0
      ? ` Für ${wertpapiere(letzter.offen)} fehlen neue Kurse; der letzte Kurs bleibt mit seinem Datum stehen.`
      : "";
  return `${letzter.meldung}${fehlt}`;
}

/** Statuszeile über den Depots; ohne eingeschalteten Kursabruf steht hier nichts. */
export function Kursstatus({ geaendert }: { geaendert: () => void }) {
  const [stand, setStand] = useState<Kursabrufstand | null>(null);
  const [laeuft, setLaeuft] = useState(false);
  const melde = useRef(geaendert);
  useEffect(() => {
    melde.current = geaendert;
  }, [geaendert]);

  const starte = useCallback(async (nochDa: () => boolean) => {
    let neu = laufend ? null : await hole();
    if (neu?.faellig && !laufend) {
      laufend = api.POST("/api/depot/kursabruf", { body: { anlass: "oeffnen" } });
    }
    const abruf = laufend;
    if (abruf) {
      if (nochDa()) setLaeuft(true);
      await abruf.catch(() => null);
      if (laufend === abruf) laufend = null;
      neu = await hole();
    }
    if (!nochDa()) return;
    setStand(neu);
    setLaeuft(false);
    if (abruf) melde.current();
  }, []);

  useEffect(() => {
    let da = true;
    void starte(() => da);
    return () => {
      da = false;
    };
  }, [starte]);

  if (laeuft) {
    return (
      <p className="fm-klein fm-leise" role="status">
        Kurse werden im Hintergrund abgerufen …
      </p>
    );
  }
  if (!stand?.eingeschaltet) return null;
  const offen = ohneKennung(stand);
  const gesperrt = ohneZustimmung(stand);
  const fehler = abruffehler(stand);
  const verweis = (
    <a className="kern-link" href="#/depot/kursabruf">
      Zum Kursabruf
    </a>
  );
  return (
    <>
      {fehler && (
        <Meldung art="warning">
          {fehler} {verweis}
        </Meldung>
      )}
      {stand.nicht_lesbar && (
        <Meldung art="warning">
          Der gespeicherte Zugang zum Kursabruf ist nicht lesbar. {verweis}
        </Meldung>
      )}
      {gesperrt > 0 && (
        <Meldung art="warning">
          Für {wertpapiere(gesperrt)} in fremder Währung braucht das Programm deine Zustimmung zu
          den Wechselkursen. {verweis}
        </Meldung>
      )}
      {(stand.letzter || offen > 0) && (
        <p className="fm-klein fm-leise">
          {stand.letzter && `Kurse zuletzt abgerufen: ${formatiereZeitpunkt(stand.letzter.am)}.`}
          {offen > 0 && (
            <>
              {" "}
              Für {wertpapiere(offen)} fehlt noch die Zuordnung. {!fehler && verweis}
            </>
          )}
        </p>
      )}
    </>
  );
}
