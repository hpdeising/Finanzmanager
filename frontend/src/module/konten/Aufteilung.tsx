// SPDX-License-Identifier: AGPL-3.0-or-later
// Einen Umsatz auf mehrere Einträge verteilen, etwa auf Kategorien oder Akten (Fachkonzept E-68).
// Beträge stehen hier ohne Vorzeichen; mit nur einem Eintrag bekommt er den ganzen Betrag.
import { Auswahl, Knopf, Textfeld } from "../../kern/formular";
import {
  betragAusEingabe,
  betragZurEingabe,
  formatiereBetrag,
  istNull,
  offenerRest,
} from "../../kern/geld";
import { EURO, inWaehrung } from "../../kern/waehrungen";

export interface Teil {
  ziel: string;
  /** Wie eingegeben; ohne Bedeutung, solange es nur einen Eintrag gibt. */
  betrag: string;
}

/** Teile mit Beträgen der Schnittstelle, oder der Grund, warum es noch nicht geht. */
export function geprueft(
  teile: Teil[],
  gesamt: string,
): { ziel: string; betrag: string }[] | string {
  if (teile.some((t) => t.ziel === "")) return "Wähle in jeder Zeile etwas aus.";
  if (teile.length === 1) return [{ ziel: teile[0]!.ziel, betrag: gesamt }];
  const fertig = teile.map((t) => ({ ziel: t.ziel, betrag: betragAusEingabe(t.betrag) }));
  if (fertig.some((t) => t.betrag === null)) return "Ein Betrag ist ungültig, etwa 12,50.";
  const rest = offenerRest(
    gesamt,
    fertig.map((t) => t.betrag ?? ""),
  );
  if (rest === null || !istNull(rest)) {
    return "Die Teile ergeben nicht den Betrag des Umsatzes. Passe sie an.";
  }
  return fertig as { ziel: string; betrag: string }[];
}

export function Aufteilung({
  id,
  label,
  werte,
  gesamt,
  waehrung = EURO,
  teile,
  setTeile,
}: {
  id: string;
  label: string;
  werte: readonly (readonly [string, string])[];
  /** Betrag des Umsatzes ohne Vorzeichen. */
  gesamt: string;
  waehrung?: string;
  teile: Teil[];
  setTeile: (teile: Teil[]) => void;
}) {
  const rest = offenerRest(
    gesamt,
    teile.map((t) => betragAusEingabe(t.betrag) ?? "0"),
  );
  const setze = (nummer: number, neu: Partial<Teil>) =>
    setTeile(teile.map((t, i) => (i === nummer ? { ...t, ...neu } : t)));
  const geteilt = teile.length > 1;
  return (
    <div className="kern-stack">
      {teile.map((teil, i) => (
        <div className="fm-stapel-eng" role="group" aria-label={`Teil ${i + 1}`} key={i}>
          <Auswahl
            id={`${id}-${i}`}
            label={geteilt ? `${label} ${i + 1}` : label}
            leer="Bitte wählen"
            werte={werte}
            wert={teil.ziel}
            setWert={(ziel) => setze(i, { ziel })}
          />
          {geteilt && (
            <>
              <Textfeld
                id={`${id}-${i}-betrag`}
                label={`Betrag ${i + 1} in ${inWaehrung(waehrung)}`}
                betrag
                wert={teil.betrag}
                setWert={(betrag) => setze(i, { betrag })}
              />
              <div>
                <Knopf onClick={() => setTeile(teile.filter((_, n) => n !== i))}>
                  Teil {i + 1} entfernen
                </Knopf>
              </div>
            </>
          )}
        </div>
      ))}
      {geteilt && rest !== null && !istNull(rest) && (
        <p className="kern-body" role="status">
          {rest.startsWith("-")
            ? `Die Teile sind zusammen um ${formatiereBetrag(rest.slice(1), waehrung)} zu hoch.`
            : `Noch nicht verteilt: ${formatiereBetrag(rest, waehrung)}`}
        </p>
      )}
      <div>
        <Knopf
          art="secondary"
          onClick={() => {
            if (!geteilt) {
              setTeile([...teile, { ziel: "", betrag: "" }]);
              return;
            }
            const offen = rest !== null && !rest.startsWith("-") && !istNull(rest) ? rest : null;
            setTeile([
              ...teile,
              { ziel: "", betrag: offen ? betragZurEingabe(offen, waehrung) : "" },
            ]);
          }}
        >
          Betrag aufteilen
        </Knopf>
      </div>
    </div>
  );
}
