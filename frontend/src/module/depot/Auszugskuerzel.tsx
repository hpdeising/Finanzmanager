// SPDX-License-Identifier: AGPL-3.0-or-later
// Börsenkürzel eines Auszugs einem Wertpapier zuordnen (Fachkonzept Kap. 5.7, E-74, E-81).
// Geraten wird nichts: Auch einen Treffer der Kursquelle übernimmt erst die Person, und sie
// bestätigt ihn.
import { useState, type FormEvent } from "react";

import { api, fehlertext, type Schemas } from "../../kern/api/client";
import { formatiereDatum } from "../../kern/datum";
import type { Dateiinhalt } from "../../kern/datei";
import { Dialogknopf } from "../../kern/Dialogknopf";
import { Absenden, Auswahl, Haken, Knopf } from "../../kern/formular";
import { formatiereBetrag } from "../../kern/geld";
import { Meldung } from "../../kern/Meldung";
import { Wechselkurshinweis } from "../../kern/Wechselkurshinweis";
import type { Kursabrufstand } from "./abruf";
import { LEERES_PAPIER, WertpapierFelder, WertpapierFormular } from "./formulare";
import {
  abgerufeneKurse,
  papiername,
  reihenfolge,
  trefferhinweis,
  umrechnungstext,
  vergleichswarnung,
  waehrungstext,
  WECHSELKURSE_EINTRAGEN,
  ZU_WECHSELKURSEN,
  type Wertpapier,
  type Wertpapierart,
} from "./texte";

export type Kuerzel = Schemas["AuszugskuerzelAusgabe"];
type Treffer = Schemas["KurstrefferAusgabe"];
/** Was aus „Auch für den Kursabruf verwenden“ geworden ist. */
interface Abrufhinweis {
  art: "success" | "warning";
  text: string;
  /** Wo es weitergeht: Beschriftung und Adresse. */
  verweis?: readonly [string, string];
  /** Die Quelle nennt eine andere ISIN; vielleicht ist die im Programm falsch. */
  andereIsin?: boolean;
}

const ZUM_KURSABRUF = ["Zum Kursabruf", "#/depot/kursabruf"] as const;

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
          : `Dasselbe Kürzel kann an mehreren Börsen für Verschiedenes stehen. ${reihenfolge(treffer)}. Vergleiche Name und ISIN mit der App deiner Bank.`}
      </p>
      <ul className="fm-eintraege">
        {treffer.map((t) => (
          <li key={t.kennung} className="fm-stapel-eng">
            <span className="fm-fett fm-umbruch">{t.name ?? t.kennung}</span>
            <p className="fm-klein fm-leise fm-umbruch">
              {[
                t.isin ?? "ohne ISIN",
                t.boersenplatz && `Börsenplatz ${t.boersenplatz}`,
                t.waehrung && waehrungstext(t.waehrung),
                t.kennung,
              ]
                .filter(Boolean)
                .join(" · ")}
            </p>
            {trefferhinweis(t) && <p className="kern-body">{trefferhinweis(t)}</p>}
            <div>
              <Knopf onClick={() => waehle(t)}>{`${t.kennung} übernehmen`}</Knopf>
            </div>
          </li>
        ))}
      </ul>
    </section>
  );
}

/** Kurs testen wie auf der Seite „Kursabruf“ und die Kennung nur danach speichern. Beim Vergleich
 * zählen die Käufe und Verkäufe aus dem Auszug mit. */
async function richteAbrufEin(
  wertpapierId: string,
  treffer: Treffer,
  auszug: Schemas["AuszugMitKuerzel"],
): Promise<Abrufhinweis> {
  const { kennung } = treffer;
  const gescheitert = (grund: string, mehr: Partial<Abrufhinweis> = {}): Abrufhinweis => ({
    art: "warning",
    text: `Das Kürzel ist zugeordnet. Für den Kursabruf ist nichts gespeichert: ${grund}`,
    ...mehr,
  });
  const { data: probe, error } = await api.POST("/api/depot/kursabruf/test", {
    body: { wertpapier_id: wertpapierId, kennung, auszug },
  });
  if (!probe) return gescheitert(fehlertext(error));
  if (probe.andere_isin) {
    return gescheitert("Die Quelle nennt zu dieser Kennung eine andere ISIN.", {
      andereIsin: true,
    });
  }
  if (probe.ohne_wechselkurs) {
    return gescheitert(probe.ohne_wechselkurs, {
      verweis: [WECHSELKURSE_EINTRAGEN, ZU_WECHSELKURSEN],
    });
  }
  if (probe.kurs === null || probe.tag === null) {
    return gescheitert("Du hast den Wechselkursen noch nicht zugestimmt.");
  }
  const vergleich = vergleichswarnung(probe);
  if (vergleich) {
    return gescheitert(`${vergleich} Stimmt das Papier, ordne es unter „Kursabruf“ zu.`, {
      verweis: ZUM_KURSABRUF,
    });
  }
  const { waehrung, name, boersenplatz } = probe;
  const gespeichert = await api.PUT("/api/depot/kursabruf/kennungen/{wertpapier_id}", {
    params: { path: { wertpapier_id: wertpapierId } },
    body: { kennung, waehrung, name, boersenplatz },
  });
  if (gespeichert.error) return gescheitert(fehlertext(gespeichert.error));
  const { abgerufen } = gespeichert.data;
  if (abgerufen) {
    // Ob diese Kurse bleiben, entscheidet die Person auf der Seite „Kursabruf“ (E-81).
    return gescheitert(
      `Zur bisherigen Zuordnung ${abgerufen.kurse === 1 ? "gehört" : "gehören"} ${abgerufeneKurse(abgerufen)}. Ändere die Kennung unter „Kursabruf“; dort entscheidest du, ob sie bleiben.`,
      { verweis: ZUM_KURSABRUF },
    );
  }
  return {
    art: "success",
    text: `Der Kursabruf nutzt jetzt ${kennung}. Letzter Kurs: ${formatiereBetrag(probe.kurs)} vom ${formatiereDatum(probe.tag)}${
      probe.umrechnung ? ` · ${umrechnungstext(probe.umrechnung)}` : ""
    }.`,
  };
}

function Zuordnung({
  eintrag,
  vorlage,
  datei,
  papiere,
  kursabruf,
  zugestimmt,
  zustimmen,
  zugeordnet,
  abbrechen,
}: {
  eintrag: Kuerzel;
  vorlage: Schemas["Auszugsvorlage"];
  datei: Dateiinhalt;
  papiere: Wertpapier[];
  kursabruf: Kursabrufstand | null;
  zugestimmt: boolean;
  zustimmen: () => void;
  zugeordnet: (wertpapierId: string | null, abruf: Abrufhinweis | null) => Promise<void>;
  abbrechen: () => void;
}) {
  const [wahl, setWahl] = useState(eintrag.wertpapier_id ?? "");
  const [neu, setNeu] = useState(LEERES_PAPIER);
  const [treffer, setTreffer] = useState<Treffer[] | null>(null);
  const [uebernommen, setUebernommen] = useState<Treffer | null>(null);
  const [fuerAbruf, setFuerAbruf] = useState(false);
  const [fehler, setFehler] = useState<string | null>(null);
  const [laeuft, setLaeuft] = useState<"suche" | "speichern" | null>(null);

  // Anbieten nur, solange der Treffer zum gewählten Wertpapier passt.
  const ziel = wahl === NEU ? neu : papiere.find((p) => p.id === wahl);
  const passend =
    uebernommen !== null &&
    ziel !== undefined &&
    ziel.art !== "anleihe" &&
    (uebernommen.isin === null || uebernommen.isin === ziel.isin.trim().toUpperCase())
      ? uebernommen
      : null;
  const waehrung = passend?.waehrung?.toUpperCase();
  const fragtNachEzb = fuerAbruf && passend !== null && waehrung !== "EUR" && !zugestimmt;

  async function suche() {
    setLaeuft("suche");
    const { data, error } = await api.POST("/api/depot/kursabruf/suche", {
      body: { begriff: eintrag.kuerzel, auszug_waehrungen: eintrag.waehrungen },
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
    setUebernommen(t);
    setFuerAbruf(false);
  }

  async function speichere(ereignis: FormEvent) {
    ereignis.preventDefault();
    if (fragtNachEzb) {
      setFehler("Stimme zuerst den Wechselkursen zu oder nimm den Haken heraus.");
      return;
    }
    setLaeuft("speichern");
    const { data, error } = await api.PUT("/api/depot/auszuege/kuerzel", {
      body: {
        vorlage,
        kuerzel: eintrag.kuerzel,
        ...(wahl === NEU ? { neu } : { wertpapier_id: wahl || null }),
      },
    });
    if (data) {
      const id = data.wertpapier_id;
      const abruf =
        id !== null && passend && waehrung && fuerAbruf
          ? await richteAbrufEin(id, passend, { ...datei, vorlage, kuerzel: eintrag.kuerzel })
          : null;
      await zugeordnet(id, abruf);
      return; // Das Formular ist zu.
    }
    setLaeuft(null);
    setFehler(fehlertext(error));
  }

  return (
    <form
      className="kern-stack"
      onSubmit={(e) => void speichere(e)}
      aria-label={`${eintrag.kuerzel} zuordnen`}
    >
      {kursabruf?.kann_suchen && (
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
      {passend && waehrung && (
        <div className="fm-stapel-eng">
          <Haken
            id="z-abruf"
            label="Auch für den Kursabruf verwenden"
            wert={fuerAbruf}
            setWert={setFuerAbruf}
          />
          <p className="fm-klein fm-leise">
            Das Programm testet dabei den Kurs von {passend.kennung}; das zählt als Abfrage. Eine
            bisherige Kennung des Wertpapiers wird ersetzt, solange es noch keine abgerufenen Kurse
            gibt.
            {waehrung !== "EUR" &&
              ` Die Kurse stehen in ${waehrungstext(waehrung)}; das Programm rechnet sie in Euro um.`}
          </p>
          {fragtNachEzb && kursabruf && (
            <Wechselkurshinweis
              adresse={kursabruf.ezb_adresse}
              zugestimmt={() => {
                zustimmen();
                setFehler(null);
              }}
            />
          )}
        </div>
      )}
      {passend && !waehrung && (
        <p className="fm-klein fm-leise">
          Für den Kursabruf passt {passend.kennung} nicht: Die Quelle nennt dazu keine Währung.
        </p>
      )}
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
  datei,
  papiere,
  kursabruf,
  geaendert,
  weiter,
  laeuft,
}: {
  kuerzel: Kuerzel[];
  vorlage: Schemas["Auszugsvorlage"];
  /** Geht beim Testen einer Kennung mit; nur an den eigenen Server. */
  datei: Dateiinhalt;
  papiere: Wertpapier[];
  kursabruf: Kursabrufstand | null;
  geaendert: (kuerzel: string, wertpapierId: string | null) => Promise<void>;
  weiter: () => void;
  laeuft: boolean;
}) {
  const [offen, setOffen] = useState<string | null>(null);
  const [zugestimmt, setZugestimmt] = useState(kursabruf?.ezb_zugestimmt ?? false);
  const [abrufe, setAbrufe] = useState<Record<string, Abrufhinweis | null>>({});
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
          const abruf = abrufe[k.kuerzel];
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
              {abruf && (
                <Meldung art={abruf.art}>
                  {abruf.text}
                  {abruf.verweis && (
                    <>
                      {" "}
                      <a className="kern-link" href={abruf.verweis[1]}>
                        {abruf.verweis[0]}
                      </a>
                    </>
                  )}
                </Meldung>
              )}
              {abruf?.andereIsin && papier && (
                <div>
                  <Dialogknopf text="Wertpapier ändern">
                    {(schliessen) => (
                      <WertpapierFormular
                        papier={papier}
                        fertig={() => {
                          schliessen();
                          setAbrufe((alt) => ({
                            ...alt,
                            [k.kuerzel]: { art: "success", text: "Das Wertpapier ist geändert." },
                          }));
                          void geaendert(k.kuerzel, papier.id);
                        }}
                      />
                    )}
                  </Dialogknopf>
                </div>
              )}
              {offen === k.kuerzel ? (
                <Zuordnung
                  eintrag={k}
                  vorlage={vorlage}
                  datei={datei}
                  papiere={papiere}
                  kursabruf={kursabruf}
                  zugestimmt={zugestimmt}
                  zustimmen={() => setZugestimmt(true)}
                  zugeordnet={async (id, neu) => {
                    await geaendert(k.kuerzel, id);
                    setAbrufe((alt) => ({ ...alt, [k.kuerzel]: neu }));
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
