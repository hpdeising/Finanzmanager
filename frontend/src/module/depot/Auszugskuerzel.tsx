// SPDX-License-Identifier: AGPL-3.0-or-later
// Börsenkürzel eines Auszugs einem Wertpapier zuordnen (Fachkonzept Kap. 5.7, E-74). Geraten wird
// nichts: Auch einen Treffer der Kursquelle übernimmt erst die Person, und sie bestätigt ihn.
import { useState, type FormEvent } from "react";

import { api, fehlertext, type Schemas } from "../../kern/api/client";
import { Absenden, Auswahl, Knopf } from "../../kern/formular";
import { Meldung } from "../../kern/Meldung";
import { LEERES_PAPIER, WertpapierFelder } from "./formulare";
import { papiername, type Wertpapier, type Wertpapierart } from "./texte";

export type Kuerzel = Schemas["AuszugskuerzelAusgabe"];
type Treffer = Schemas["KurstrefferAusgabe"];

const NEU = "neu";
const ART: [RegExp, Wertpapierart][] = [
  [/etf/i, "etf"],
  [/fund|fonds/i, "fonds"],
  [/stock|share|aktie/i, "aktie"],
  [/bond|anleihe/i, "anleihe"],
];

export const zeilentext = (anzahl: number) => (anzahl === 1 ? "1 Zeile" : `${anzahl} Zeilen`);

function Trefferliste({
  treffer,
  waehle,
}: {
  treffer: Treffer[];
  waehle: (treffer: Treffer) => void;
}) {
  return (
    <section aria-label="Treffer" className="kern-stack">
      <p className="kern-body" role="status">
        {treffer.length === 0
          ? "Kein Treffer. Wähle das Wertpapier selbst oder lege es an."
          : "Dasselbe Kürzel kann an mehreren Börsen für Verschiedenes stehen. Vergleiche Name und ISIN mit der App deiner Bank."}
      </p>
      <ul className="fm-eintraege">
        {treffer.map((t) => (
          <li key={t.kennung} className="fm-stapel-eng">
            <span className="fm-fett fm-umbruch">{t.name ?? t.kennung}</span>
            <p className="fm-klein fm-leise fm-umbruch">
              {[
                t.isin ?? "ohne ISIN",
                t.boersenplatz && `Börsenplatz ${t.boersenplatz}`,
                t.waehrung,
                t.kennung,
              ]
                .filter(Boolean)
                .join(" · ")}
            </p>
            <div>
              <Knopf onClick={() => waehle(t)}>{`${t.kennung} übernehmen`}</Knopf>
            </div>
          </li>
        ))}
      </ul>
    </section>
  );
}

function Zuordnung({
  eintrag,
  vorlage,
  papiere,
  kannSuchen,
  zugeordnet,
  abbrechen,
}: {
  eintrag: Kuerzel;
  vorlage: Schemas["Auszugsvorlage"];
  papiere: Wertpapier[];
  kannSuchen: boolean;
  zugeordnet: (wertpapierId: string | null) => Promise<void>;
  abbrechen: () => void;
}) {
  const [wahl, setWahl] = useState(eintrag.wertpapier_id ?? "");
  const [neu, setNeu] = useState(LEERES_PAPIER);
  const [treffer, setTreffer] = useState<Treffer[] | null>(null);
  const [fehler, setFehler] = useState<string | null>(null);
  const [laeuft, setLaeuft] = useState<"suche" | "speichern" | null>(null);

  async function suche() {
    setLaeuft("suche");
    const { data, error } = await api.POST("/api/depot/kursabruf/suche", {
      body: { begriff: eintrag.kuerzel },
    });
    setLaeuft(null);
    setTreffer(data ?? null);
    setFehler(data ? null : fehlertext(error));
  }

  function uebernimm(t: Treffer) {
    const vorhanden = papiere.find((p) => p.isin === t.isin);
    setWahl(vorhanden?.id ?? NEU);
    setNeu({
      isin: t.isin ?? "",
      name: t.name ?? "",
      art: ART.find(([muster]) => muster.test(t.art ?? ""))?.[1] ?? "sonstiges",
    });
    setTreffer(null);
  }

  async function speichere(ereignis: FormEvent) {
    ereignis.preventDefault();
    setLaeuft("speichern");
    const { data, error } = await api.PUT("/api/depot/auszuege/kuerzel", {
      body: {
        vorlage,
        kuerzel: eintrag.kuerzel,
        ...(wahl === NEU ? { neu } : { wertpapier_id: wahl || null }),
      },
    });
    if (data) await zugeordnet(data.wertpapier_id);
    setLaeuft(null);
    setFehler(data ? null : fehlertext(error));
  }

  return (
    <form
      className="kern-stack"
      onSubmit={(e) => void speichere(e)}
      aria-label={`${eintrag.kuerzel} zuordnen`}
    >
      {kannSuchen && (
        <>
          <p className="fm-klein fm-leise">
            Die Suche sendet das Kürzel an deine Kursquelle und zählt dort als Abfrage.
          </p>
          <div>
            <Knopf art="secondary" gesperrt={laeuft !== null} onClick={() => void suche()}>
              {laeuft === "suche" ? "Wird gesucht …" : `Nach ${eintrag.kuerzel} suchen`}
            </Knopf>
          </div>
          {treffer && <Trefferliste treffer={treffer} waehle={uebernimm} />}
        </>
      )}
      <Auswahl
        id="z-papier"
        label="Wertpapier"
        leer="Nicht zuordnen"
        werte={[
          ...papiere.map((p) => [p.id, `${papiername(p)} (${p.isin})`] as const),
          [NEU, "Neues Wertpapier anlegen"] as const,
        ]}
        wert={wahl}
        setWert={setWahl}
      />
      {wahl === NEU && <WertpapierFelder wert={neu} setWert={setNeu} />}
      {fehler && <Meldung art="danger">{fehler}</Meldung>}
      <Absenden laeuft={laeuft !== null}>Zuordnung speichern</Absenden>
      <div>
        <Knopf onClick={abbrechen}>Abbrechen</Knopf>
      </div>
    </form>
  );
}

/** Alle Kürzel der Datei; offen ist immer höchstens eines. */
export function Auszugskuerzel({
  kuerzel,
  vorlage,
  papiere,
  kannSuchen,
  geaendert,
  weiter,
  laeuft,
}: {
  kuerzel: Kuerzel[];
  vorlage: Schemas["Auszugsvorlage"];
  papiere: Wertpapier[];
  kannSuchen: boolean;
  geaendert: (kuerzel: string, wertpapierId: string | null) => Promise<void>;
  weiter: () => void;
  laeuft: boolean;
}) {
  const [offen, setOffen] = useState<string | null>(null);
  const fehlend = kuerzel.filter((k) => k.wertpapier_id === null);
  const zeilen = fehlend.reduce((summe, k) => summe + k.zeilen, 0);
  return (
    <section aria-labelledby="z-titel" className="kern-stack">
      <h2 className="kern-heading-medium" id="z-titel">
        Welches Wertpapier ist gemeint?
      </h2>
      <p className="kern-body">
        Der Auszug nennt nur Börsenkürzel. Sag dem Programm einmal je Kürzel, welches Wertpapier es
        ist; beim nächsten Auszug weiß es das noch.
      </p>
      <ul className="fm-eintraege">
        {kuerzel.map((k) => {
          const papier = papiere.find((p) => p.id === k.wertpapier_id);
          return (
            <li key={k.kuerzel} className="kern-stack">
              <div className="fm-stapel-eng">
                <h3 className="fm-fett fm-umbruch">{k.kuerzel}</h3>
                <p className="fm-klein fm-leise fm-umbruch">
                  {[
                    zeilentext(k.zeilen),
                    papier ? `${papiername(papier)} (${papier.isin})` : "Noch nicht zugeordnet",
                  ].join(" · ")}
                </p>
              </div>
              {offen === k.kuerzel ? (
                <Zuordnung
                  eintrag={k}
                  vorlage={vorlage}
                  papiere={papiere}
                  kannSuchen={kannSuchen}
                  zugeordnet={async (id) => {
                    await geaendert(k.kuerzel, id);
                    setOffen(null);
                  }}
                  abbrechen={() => setOffen(null)}
                />
              ) : (
                <div>
                  <Knopf
                    art={papier ? "tertiary" : "secondary"}
                    onClick={() => setOffen(k.kuerzel)}
                  >
                    {papier ? `${k.kuerzel} anders zuordnen` : `${k.kuerzel} zuordnen`}
                  </Knopf>
                </div>
              )}
            </li>
          );
        })}
      </ul>
      {fehlend.length > 0 && (
        <p className="kern-body" role="status">
          {fehlend.length === 1 ? "Ein Kürzel ist" : `${fehlend.length} Kürzel sind`} noch offen. Du
          kannst trotzdem weitermachen; dann {zeilen === 1 ? "fehlt" : "fehlen"}{" "}
          {zeilentext(zeilen)}.
        </p>
      )}
      <div className="fm-aktionen">
        <button
          type="button"
          className="kern-btn kern-btn--primary"
          disabled={laeuft || offen !== null}
          onClick={weiter}
        >
          <span className="kern-label">Weiter zur Vorschau</span>
        </button>
      </div>
    </section>
  );
}
