// SPDX-License-Identifier: AGPL-3.0-or-later
// Ein Depot (Fachkonzept Kap. 5.7; E-71, E-82): Bestand, Ertrag und Ziele, Vorgänge, realisierte
// Gewinne und Ausschüttungen, Sparpläne und das Einlesen einer Datei. Gerechnet wird im Backend.
import { useCallback, useEffect, useState, type ReactNode } from "react";

import { api, fehlertext, type Schemas } from "../../kern/api/client";
import { formatiereDatum, heute } from "../../kern/datum";
import { Dialogknopf } from "../../kern/Dialogknopf";
import { Textfeld } from "../../kern/formular";
import { formatiereBetrag } from "../../kern/geld";
import { Meldung } from "../../kern/Meldung";
import { RHYTHMUS } from "../../kern/rhythmus";
import { Rueckfrage } from "../../kern/Rueckfrage";
import { Kursstatus } from "./abruf";
import { Bestand } from "./Bestand";
import { Einlesen } from "./Einlesen";
import { Ertrag } from "./Ertrag";
import { SparplanFormular } from "./formulare";
import { KopfDesDepots, type Reiter } from "./Kopf";
import { angaben, Postenliste, type Papiere, type Seite } from "./seite";
import {
  gewinntext,
  papiername,
  stuecktext,
  VORGANGSART,
  type Auswertung,
  type Depotdaten,
} from "./texte";
import { Vorgaenge } from "./Vorgaenge";

/** Reiter, die zu einem Tag rechnen; die ersten beiden brauchen die Auswertung. */
const AUSGEWERTET: readonly Reiter[] = ["bestand", "ertrag"];
const MIT_STICHTAG: readonly Reiter[] = [...AUSGEWERTET, "ergebnis"];

// --- Gewinne und Ausschüttungen -----------------------------------------------------------------

function Tabelle({
  titel,
  kopf,
  children,
}: {
  titel: string;
  kopf: string[];
  children: ReactNode;
}) {
  return (
    <div className="kern-table-responsive" role="region" aria-label={titel} tabIndex={0}>
      <table className="kern-table">
        <caption className="kern-sr-only">{titel}</caption>
        <thead className="kern-table__head">
          <tr className="kern-table__row">
            {kopf.map((k) => (
              <th key={k} scope="col" className="kern-table__header">
                {k}
              </th>
            ))}
          </tr>
        </thead>
        <tbody className="kern-table__body">{children}</tbody>
      </table>
    </div>
  );
}

function Ausschuettungen({
  titel,
  zeilen,
  zeitraum,
}: {
  titel: string;
  zeilen: Schemas["AusschuettungenAusgabe"][];
  zeitraum: (beginn: string) => string;
}) {
  return (
    <Tabelle
      titel={titel}
      kopf={[titel.replace("Ausschüttungen je ", ""), "Betrag", "Gebühr", "Steuer", "Angekommen"]}
    >
      {zeilen.map((a) => (
        <tr key={a.beginn} className="kern-table__row">
          <th scope="row" className="kern-table__header">
            {zeitraum(a.beginn)}
          </th>
          {[a.betrag, a.gebuehr, a.steuer, a.netto].map((wert, stelle) => (
            <td key={stelle} className="kern-table__cell">
              {formatiereBetrag(wert)}
            </td>
          ))}
        </tr>
      ))}
    </Tabelle>
  );
}

function Ergebnis({ daten, papiere }: Seite) {
  return (
    <>
      <section aria-labelledby="e-abgaenge" className="kern-stack">
        <h2 className="kern-heading-medium" id="e-abgaenge">
          Verkäufe und Ausbuchungen
        </h2>
        <p className="kern-body">
          Die zuerst gekauften Stücke gelten als zuerst verkauft. Das ist ein Rechenverfahren, keine
          Aussage zur Steuer.
        </p>
        {daten.abgaenge.length === 0 ? (
          <p className="kern-body">Noch nichts verkauft.</p>
        ) : (
          <ul className="fm-eintraege">
            {daten.abgaenge.map((a) => {
              const papier = papiere.get(a.wertpapier_id);
              return (
                <li key={a.vorgang_id} className="fm-stapel-eng">
                  <div className="fm-neben fm-zwischen">
                    <span className="fm-fett fm-umbruch">
                      {VORGANGSART[a.art]} {papiername(papier)}
                    </span>
                    <span className="fm-fett fm-betrag">
                      {a.gewinn !== null
                        ? gewinntext(a.gewinn)
                        : a.art === "verkauf" && "Gewinn unbekannt"}
                    </span>
                  </div>
                  <p className="fm-klein fm-leise fm-umbruch">
                    {angaben([
                      formatiereDatum(a.tag),
                      stuecktext(a.stueck, papier?.art),
                      a.erloes !== null && `Erlös nach Gebühr ${formatiereBetrag(a.erloes)}`,
                      a.einstand === null
                        ? "Einstand unbekannt"
                        : `Einstand ${formatiereBetrag(a.einstand)}`,
                    ])}
                  </p>
                  <details className="fm-aufklapper">
                    <summary>Rechenweg</summary>
                    <Postenliste posten={a.verbrauch} art={papier?.art} />
                  </details>
                </li>
              );
            })}
          </ul>
        )}
      </section>
      <section aria-labelledby="e-ausschuettungen" className="kern-stack">
        <h2 className="kern-heading-medium" id="e-ausschuettungen">
          Ausschüttungen
        </h2>
        {daten.ausschuettungen.length === 0 ? (
          <p className="kern-body">Noch keine Ausschüttung.</p>
        ) : (
          <>
            <Ausschuettungen
              titel="Ausschüttungen je Jahr"
              zeilen={daten.ausschuettungen_je_jahr}
              zeitraum={(beginn) => beginn.slice(0, 4)}
            />
            <Ausschuettungen
              titel="Ausschüttungen je Monat"
              zeilen={daten.ausschuettungen}
              zeitraum={(beginn) => `${beginn.slice(5, 7)}/${beginn.slice(0, 4)}`}
            />
          </>
        )}
      </section>
    </>
  );
}

// --- Sparpläne ----------------------------------------------------------------------------------

function Sparplaene({ daten, papiere, mitSchluss, tue }: Seite) {
  const alle = [...papiere.values()];
  return (
    <section aria-label="Sparpläne" className="kern-stack">
      <p className="kern-body">
        {daten.sparplaene.length === 0
          ? "Noch kein Sparplan. Seine Raten zählen in der Vorschau der Liquidität mit; Käufe entstehen daraus nicht."
          : "Die Raten zählen in der Vorschau der Liquidität mit. Käufe entstehen daraus nicht; erfasse sie nach der Abrechnung."}
      </p>
      {alle.length === 0 ? (
        <p className="kern-body">
          Lege zuerst ein{" "}
          <a className="kern-link" href="#/depot/wertpapiere">
            Wertpapier
          </a>{" "}
          an.
        </p>
      ) : (
        <div className="fm-aktionsleiste">
          <Dialogknopf text="Sparplan anlegen" haupt>
            {(schliessen) => (
              <SparplanFormular
                depotId={daten.id}
                plan={null}
                papiere={alle}
                fertig={mitSchluss(schliessen)}
              />
            )}
          </Dialogknopf>
        </div>
      )}
      <ul className="fm-eintraege">
        {daten.sparplaene.map((s) => (
          <li key={s.id} className="fm-stapel-eng">
            <div className="fm-neben fm-zwischen">
              <span className="fm-fett fm-umbruch">{papiername(papiere.get(s.wertpapier_id))}</span>
              <span className="fm-fett fm-betrag">{formatiereBetrag(s.betrag)}</span>
            </div>
            <p className="fm-klein fm-leise">
              {RHYTHMUS[s.rhythmus]} ab {formatiereDatum(s.beginn)}
              {s.ende && ` bis ${formatiereDatum(s.ende)}`}
            </p>
            <div className="fm-aktionen">
              <Dialogknopf text="Sparplan ändern" klein>
                {(schliessen) => (
                  <SparplanFormular
                    depotId={daten.id}
                    plan={s}
                    papiere={alle}
                    fertig={mitSchluss(schliessen)}
                  />
                )}
              </Dialogknopf>
              <Rueckfrage
                text="Sparplan löschen"
                frage="Seine Raten zählen danach nicht mehr in der Vorschau. Käufe bleiben."
                ja="Ja, löschen"
                tue={() =>
                  tue(
                    api.DELETE("/api/depot/sparplaene/{sparplan_id}", {
                      params: { path: { sparplan_id: s.id } },
                    }),
                  )
                }
              />
            </div>
          </li>
        ))}
      </ul>
    </section>
  );
}

export function Depot({ id, reiter }: { id: string; reiter: Reiter }) {
  const [stichtag, setStichtag] = useState(heute());
  const [daten, setDaten] = useState<Depotdaten | null>(null);
  const [auswertung, setAuswertung] = useState<Auswertung | null>(null);
  const [papiere, setPapiere] = useState<Papiere>(new Map());
  const [fehler, setFehler] = useState<string | null>(null);
  const ausgewertet = AUSGEWERTET.includes(reiter);

  const lade = useCallback(async () => {
    const params = { path: { depot_id: id }, query: { stichtag } };
    const [depot, liste, werte] = await Promise.all([
      api.GET("/api/depot/depots/{depot_id}", { params }),
      api.GET("/api/depot/wertpapiere", { params: { query: { stichtag } } }),
      ausgewertet ? api.GET("/api/depot/depots/{depot_id}/auswertung", { params }) : null,
    ]);
    if (depot.data && liste.data && (werte === null || werte.data)) {
      setPapiere(new Map(liste.data.map((p) => [p.id, p])));
      setDaten(depot.data);
      setAuswertung(werte?.data ?? null);
      setFehler(null);
    } else {
      setFehler(fehlertext(depot.error ?? liste.error ?? werte?.error));
    }
  }, [id, stichtag, ausgewertet]);
  useEffect(() => void lade(), [lade]);

  const seite = daten && {
    daten,
    papiere,
    mitSchluss: (schliessen: () => void) => () => {
      schliessen();
      void lade();
    },
    tue: async (anfrage: Promise<{ error?: unknown }>) => {
      const { error } = await anfrage;
      await lade();
      if (error) setFehler(fehlertext(error));
    },
  };
  return (
    <article className="kern-stack fm-reiterinhalt">
      {daten && <KopfDesDepots depot={daten} aktiv={reiter} />}
      {fehler && <Meldung art="danger">{fehler}</Meldung>}
      {!seite || (ausgewertet && !auswertung) ? (
        !fehler && <p className="kern-body">Lädt …</p>
      ) : (
        <>
          {MIT_STICHTAG.includes(reiter) && (
            <Textfeld
              id="d-stichtag"
              label="Stand am"
              type="date"
              wert={stichtag}
              setWert={(tag) => tag && setStichtag(tag)}
            />
          )}
          {reiter === "bestand" && <Kursstatus geaendert={() => void lade()} />}
          {reiter === "bestand" && auswertung && <Bestand auswertung={auswertung} seite={seite} />}
          {reiter === "ertrag" && auswertung && <Ertrag auswertung={auswertung} seite={seite} />}
          {reiter === "vorgaenge" && <Vorgaenge {...seite} />}
          {reiter === "ergebnis" && <Ergebnis {...seite} />}
          {reiter === "sparplaene" && <Sparplaene {...seite} />}
          {reiter === "einlesen" && <Einlesen depotId={id} uebernommen={() => void lade()} />}
        </>
      )}
    </article>
  );
}
