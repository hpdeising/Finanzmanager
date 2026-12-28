// SPDX-License-Identifier: AGPL-3.0-or-later
// Felder einer regelmäßigen oder einmaligen Zahlung, gemeinsam für Posten und „Was wäre, wenn“.
import { useState } from "react";

import { morgen } from "../../kern/datum";
import { Auswahl, paare, Textfeld } from "../../kern/formular";
import { betragAusEingabe, betragZurEingabe } from "../../kern/geld";
import { folgetage, RHYTHMUS, type Rhythmus } from "../../kern/rhythmus";
import { RICHTUNG, type Richtung, type Zusatz } from "./texte";

export function useZahlung(anfang: Zusatz | null) {
  const [richtung, setRichtung] = useState<Richtung>(anfang?.richtung ?? "ausgabe");
  const [betrag, setBetrag] = useState(anfang ? betragZurEingabe(anfang.betrag) : "");
  const [rhythmus, setRhythmus] = useState<Rhythmus>(anfang?.rhythmus ?? "monatlich");
  // Zahlungen am heutigen Tag stecken schon im Startbestand und zählten nicht mit (Kap. 5.6).
  const [beginn, setBeginn] = useState(anfang?.beginn ?? morgen());
  const [ende, setEnde] = useState(anfang?.ende ?? "");
  /** Die Angaben für die Schnittstelle oder die Meldung, was daran fehlt. */
  function lies(): Zusatz | string {
    const text = betragAusEingabe(betrag);
    if (text === null) return "Der Betrag ist ungültig, etwa 650,00.";
    return {
      richtung,
      betrag: text,
      rhythmus,
      beginn,
      ende: rhythmus === "einmalig" || ende === "" ? null : ende,
    };
  }
  return {
    lies,
    felder: {
      richtung,
      setRichtung,
      betrag,
      setBetrag,
      rhythmus,
      setRhythmus,
      beginn,
      setBeginn,
      ende,
      setEnde,
    },
  };
}

export function Zahlungsfelder({
  id,
  felder: f,
  kurz = false,
}: {
  id: string;
  /** Ohne Hinweise, wenn die Felder nebeneinander stehen. */
  kurz?: boolean;
  felder: ReturnType<typeof useZahlung>["felder"];
}) {
  const einmalig = f.rhythmus === "einmalig";
  const danach = kurz ? undefined : folgetage(f.rhythmus);
  return (
    <>
      <Auswahl
        id={`${id}-richtung`}
        label="Richtung"
        werte={paare(RICHTUNG)}
        wert={f.richtung}
        setWert={f.setRichtung}
      />
      <Textfeld
        id={`${id}-betrag`}
        label="Betrag in Euro"
        betrag
        wert={f.betrag}
        setWert={f.setBetrag}
      />
      <Auswahl
        id={`${id}-rhythmus`}
        label="Wie oft"
        werte={paare(RHYTHMUS)}
        wert={f.rhythmus}
        setWert={f.setRhythmus}
      />
      <Textfeld
        id={`${id}-beginn`}
        label={einmalig ? "Tag" : "Erstes Mal am"}
        {...(danach ? { hinweis: danach } : {})}
        type="date"
        wert={f.beginn}
        setWert={f.setBeginn}
      />
      {!einmalig && (
        <Textfeld
          id={`${id}-ende`}
          label="Bis"
          {...(kurz ? {} : { hinweis: "Leer, wenn kein Ende feststeht." })}
          optional
          type="date"
          wert={f.ende}
          setWert={f.setEnde}
        />
      )}
    </>
  );
}
