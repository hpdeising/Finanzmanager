// SPDX-License-Identifier: AGPL-3.0-or-later
// Formulare zu Depot, Wertpapier, Kurs und Sparplan (Fachkonzept E-71).
import { useEffect, useRef, useState } from "react";

import { api, fehlertext, type Schemas } from "../../kern/api/client";
import { heute } from "../../kern/datum";
import { Absenden, Auswahl, Knopf, paare, Textfeld } from "../../kern/formular";
import { betragAusEingabe, betragZurEingabe, zahlAusEingabe } from "../../kern/geld";
import { Meldung } from "../../kern/Meldung";
import { folgetage, RHYTHMUS, type Rhythmus } from "../../kern/rhythmus";
import { useSenden } from "../../kern/senden";
import {
  LAENGE,
  papiername,
  WERTPAPIERART,
  type DepotKurz,
  type Wertpapier,
  type Wertpapierart,
} from "./texte";

export const oderNichts = (text: string) => text.trim() || null;

const LEERES_FELD = (
  <Meldung art="warning">
    Ein Text lässt sich nicht öffnen; sein Feld ist leer. Speichern ersetzt ihn durch das, was im
    Feld steht.
  </Meldung>
);

export function DepotFormular({ depot, fertig }: { depot: DepotKurz | null; fertig: () => void }) {
  const [name, setName] = useState(depot?.name ?? "");
  const [bank, setBank] = useState(depot?.bank ?? "");
  const [geschlossen, setGeschlossen] = useState(depot?.geschlossen_am ?? "");
  const { fehler, laeuft, sende } = useSenden(fertig);
  return (
    <form
      className="kern-stack"
      onSubmit={(e) => {
        e.preventDefault();
        const body = { name, bank: oderNichts(bank) };
        void sende(
          depot
            ? api.PUT("/api/depot/depots/{depot_id}", {
                params: { path: { depot_id: depot.id } },
                body: { ...body, geschlossen_am: geschlossen || null },
              })
            : api.POST("/api/depot/depots", { body }),
        );
      }}
    >
      {fehler && <Meldung art="danger">{fehler}</Meldung>}
      {depot?.nicht_lesbar && LEERES_FELD}
      <Textfeld id="d-name" label="Name" wert={name} setWert={setName} maxLength={LAENGE.name} />
      <Textfeld
        id="d-bank"
        label="Bank"
        optional
        wert={bank}
        setWert={setBank}
        maxLength={LAENGE.name}
      />
      {depot && (
        <Textfeld
          id="d-geschlossen"
          label="Geschlossen am"
          hinweis="Nur für ein Depot ohne Bestand."
          type="date"
          bisHeute
          optional
          wert={geschlossen}
          setWert={setGeschlossen}
        />
      )}
      <Absenden laeuft={laeuft}>Speichern</Absenden>
    </form>
  );
}

// --- Wertpapier und Kurs ------------------------------------------------------------------------

export const LEERES_PAPIER = { isin: "", name: "", art: "etf" as Wertpapierart };

export function WertpapierFelder({
  wert,
  setWert,
}: {
  wert: typeof LEERES_PAPIER;
  setWert: (wert: typeof LEERES_PAPIER) => void;
}) {
  return (
    <>
      <Textfeld
        id="w-isin"
        label="ISIN"
        hinweis="Zwölf Stellen, steht auf der Abrechnung."
        wert={wert.isin}
        setWert={(isin) => setWert({ ...wert, isin })}
        maxLength={20}
      />
      <Textfeld
        id="w-name"
        label="Name des Wertpapiers"
        wert={wert.name}
        setWert={(name) => setWert({ ...wert, name })}
        maxLength={LAENGE.name}
      />
      <Auswahl
        id="w-art"
        label="Art des Wertpapiers"
        werte={paare(WERTPAPIERART)}
        wert={wert.art}
        setWert={(art) => setWert({ ...wert, art })}
      />
    </>
  );
}

type Geaendert = Schemas["WertpapierGeaendert"];

/** "eine Kennung und 12 abgerufene Kurse" */
function abgerufenes({ kennungen, kurse }: Geaendert): string {
  const teile = [
    kennungen > 0 && (kennungen === 1 ? "eine Kennung" : `${kennungen} Kennungen`),
    kurse > 0 && (kurse === 1 ? "ein abgerufener Kurs" : `${kurse} abgerufene Kurse`),
  ];
  return teile.filter(Boolean).join(" und ");
}

/** Neues Wertpapier oder Änderung. ``fertig`` erfährt, ob Kennung und Kurse entfernt wurden. */
export function WertpapierFormular({
  papier,
  fertig,
}: {
  papier: Wertpapier | null;
  fertig: (entfernt: boolean) => void;
}) {
  const [felder, setFelder] = useState(
    papier ? { isin: papier.isin, name: papier.name ?? "", art: papier.art } : LEERES_PAPIER,
  );
  // Mit einer neuen ISIN fragt der Server, was mit dem Abgerufenen geschieht (Fachkonzept E-81).
  const [frage, setFrage] = useState<Geaendert | null>(null);
  const [fehler, setFehler] = useState<string | null>(null);
  const [laeuft, setLaeuft] = useState(false);
  const fragefeld = useRef<HTMLDivElement>(null);
  useEffect(() => {
    if (frage) fragefeld.current?.focus();
  }, [frage]);

  async function speichere(entfernen: boolean | null) {
    setLaeuft(true);
    const antwort = papier
      ? await api.PUT("/api/depot/wertpapiere/{wertpapier_id}", {
          params: { path: { wertpapier_id: papier.id } },
          body: { ...felder, abgerufenes_entfernen: entfernen },
        })
      : await api.POST("/api/depot/wertpapiere", { body: felder });
    setLaeuft(false);
    const offen =
      antwort.data && "gespeichert" in antwort.data && !antwort.data.gespeichert
        ? antwort.data
        : null;
    setFehler(antwort.error ? fehlertext(antwort.error) : null);
    setFrage(offen);
    if (!antwort.error && offen === null) fertig(entfernen === true);
  }

  return (
    <form
      className="kern-stack"
      onSubmit={(e) => {
        e.preventDefault();
        void speichere(null);
      }}
    >
      {fehler && <Meldung art="danger">{fehler}</Meldung>}
      {papier?.nicht_lesbar && LEERES_FELD}
      {frage ? (
        <div
          ref={fragefeld}
          tabIndex={-1}
          className="kern-stack"
          role="group"
          aria-label="Neue ISIN"
        >
          <p className="kern-body">
            Eine neue ISIN heißt: ein anderes Papier. Zur bisherigen ISIN{" "}
            {frage.kennungen + frage.kurse === 1 ? "gehört" : "gehören"} {abgerufenes(frage)}. Soll
            das Programm sie entfernen? Kurse von Hand und aus Dateien bleiben immer, ebenso
            Vorgänge, Sparpläne und Kürzel.
          </p>
          <div className="fm-aktionen">
            <Knopf art="secondary" gesperrt={laeuft} onClick={() => void speichere(true)}>
              Entfernen und speichern
            </Knopf>
            <Knopf art="secondary" gesperrt={laeuft} onClick={() => void speichere(false)}>
              Behalten und speichern
            </Knopf>
            <Knopf gesperrt={laeuft} onClick={() => setFrage(null)}>
              Zurück
            </Knopf>
          </div>
        </div>
      ) : (
        <>
          <WertpapierFelder wert={felder} setWert={setFelder} />
          <Absenden laeuft={laeuft}>Speichern</Absenden>
        </>
      )}
    </form>
  );
}

/** „Wertpapier ändern“ dort, wo der Fehler auffällt: Hier ist zuerst nur die Kennzahl bekannt. */
export function WertpapierAendern({
  wertpapierId,
  fertig,
}: {
  wertpapierId: string;
  fertig: (entfernt: boolean) => void;
}) {
  const [papier, setPapier] = useState<Wertpapier | null>(null);
  const [fehler, setFehler] = useState<string | null>(null);
  useEffect(() => {
    let da = true;
    void api.GET("/api/depot/wertpapiere").then(({ data, error }) => {
      if (!da) return;
      const gefunden = data?.find((p) => p.id === wertpapierId);
      if (gefunden) setPapier(gefunden);
      else setFehler(data ? "Dieses Wertpapier gibt es nicht mehr." : fehlertext(error));
    });
    return () => {
      da = false;
    };
  }, [wertpapierId]);
  if (fehler) return <Meldung art="danger">{fehler}</Meldung>;
  if (papier === null) return <p className="kern-body">Lädt …</p>;
  return <WertpapierFormular papier={papier} fertig={fertig} />;
}

export function KursFormular({ papier, fertig }: { papier: Wertpapier; fertig: () => void }) {
  const [tag, setTag] = useState(heute());
  const [kurs, setKurs] = useState("");
  const { fehler, setFehler, laeuft, sende } = useSenden(fertig);
  const anleihe = papier.art === "anleihe";
  return (
    <form
      className="kern-stack"
      onSubmit={(e) => {
        e.preventDefault();
        const zahl = zahlAusEingabe(kurs);
        if (zahl === null) {
          setFehler("Der Kurs ist ungültig, etwa 101,25.");
          return;
        }
        void sende(
          api.POST("/api/depot/wertpapiere/{wertpapier_id}/kurse", {
            params: { path: { wertpapier_id: papier.id } },
            body: { tag, kurs: zahl },
          }),
        );
      }}
    >
      {fehler && <Meldung art="danger">{fehler}</Meldung>}
      <Textfeld
        id="k-kurs"
        label={anleihe ? "Kurs in Prozent" : "Kurs in Euro je Stück"}
        betrag
        wert={kurs}
        setWert={setKurs}
      />
      <Textfeld
        id="k-tag"
        label="Kurs vom"
        hinweis="Gibt es für diesen Tag schon einen Kurs, ersetzt ihn dieser."
        type="date"
        bisHeute
        wert={tag}
        setWert={setTag}
      />
      <Absenden laeuft={laeuft}>Speichern</Absenden>
    </form>
  );
}

// --- Sparplan -----------------------------------------------------------------------------------

export function PapierWahl({
  id,
  papiere,
  wert,
  setWert,
  leer,
}: {
  id: string;
  papiere: Wertpapier[];
  wert: string;
  setWert: (wert: string) => void;
  leer: string;
}) {
  return (
    <Auswahl
      id={id}
      label="Wertpapier"
      leer={leer}
      werte={papiere.map((p) => [p.id, `${papiername(p)} (${p.isin})`] as const)}
      wert={wert}
      setWert={setWert}
    />
  );
}

export function SparplanFormular({
  depotId,
  plan,
  papiere,
  fertig,
}: {
  depotId: string;
  plan: Schemas["SparplanAusgabe"] | null;
  papiere: Wertpapier[];
  fertig: () => void;
}) {
  const [papier, setPapier] = useState(plan?.wertpapier_id ?? "");
  const [betrag, setBetrag] = useState(plan ? betragZurEingabe(plan.betrag) : "");
  const [rhythmus, setRhythmus] = useState<Rhythmus>(plan?.rhythmus ?? "monatlich");
  const [beginn, setBeginn] = useState(plan?.beginn ?? heute());
  const [ende, setEnde] = useState(plan?.ende ?? "");
  const { fehler, setFehler, laeuft, sende } = useSenden(fertig);
  const danach = folgetage(rhythmus);
  return (
    <form
      className="kern-stack"
      onSubmit={(e) => {
        e.preventDefault();
        const zahl = betragAusEingabe(betrag);
        if (papier === "") return setFehler("Wähle ein Wertpapier.");
        if (zahl === null) return setFehler("Der Betrag ist ungültig, etwa 50,00.");
        const body = { wertpapier_id: papier, betrag: zahl, rhythmus, beginn, ende: ende || null };
        void sende(
          plan
            ? api.PUT("/api/depot/sparplaene/{sparplan_id}", {
                params: { path: { sparplan_id: plan.id } },
                body,
              })
            : api.POST("/api/depot/depots/{depot_id}/sparplaene", {
                params: { path: { depot_id: depotId } },
                body,
              }),
        );
      }}
    >
      {fehler && <Meldung art="danger">{fehler}</Meldung>}
      <PapierWahl
        id="s-papier"
        papiere={papiere}
        wert={papier}
        setWert={setPapier}
        leer="Bitte wählen"
      />
      <Textfeld id="s-betrag" label="Rate in Euro" betrag wert={betrag} setWert={setBetrag} />
      <Auswahl
        id="s-rhythmus"
        label="Rhythmus"
        werte={paare(RHYTHMUS)}
        wert={rhythmus}
        setWert={setRhythmus}
      />
      <Textfeld
        id="s-beginn"
        label="Erste Rate am"
        {...(danach ? { hinweis: danach } : {})}
        type="date"
        wert={beginn}
        setWert={setBeginn}
      />
      <Textfeld
        id="s-ende"
        label="Letzte Rate spätestens am"
        type="date"
        optional
        wert={ende}
        setWert={setEnde}
      />
      <Absenden laeuft={laeuft}>Speichern</Absenden>
    </form>
  );
}
