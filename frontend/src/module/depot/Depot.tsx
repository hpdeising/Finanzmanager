// SPDX-License-Identifier: AGPL-3.0-or-later
// Ein Depot (Fachkonzept Kap. 5.7, E-71): Bestand mit Kurswert, Vorgänge, realisierte Gewinne und
// Ausschüttungen, Sparpläne und das Einlesen einer Datei. Gerechnet wird im Backend.
import { SlidersHorizontal } from "lucide-react";
import { useCallback, useEffect, useState, type ReactNode } from "react";

import { api, fehlertext, type Schemas } from "../../kern/api/client";
import { formatiereDatum, heute } from "../../kern/datum";
import { Dialogknopf } from "../../kern/Dialogknopf";
import { Auswahl, Knopf, Textfeld } from "../../kern/formular";
import { formatiereBetrag, formatiereZahl, istNull } from "../../kern/geld";
import { Meldung } from "../../kern/Meldung";
import { RHYTHMUS } from "../../kern/rhythmus";
import { Rueckfrage } from "../../kern/Rueckfrage";
import { Kursstatus } from "./abruf";
import { Einlesen } from "./Einlesen";
import { DepotFormular, KursFormular, SparplanFormular } from "./formulare";
import { KopfDesDepots, type Reiter } from "./Kopf";
import {
  gewinntext,
  geltendeUmrechnung,
  KANN_ABWEICHEN,
  kurshinweise,
  kurstext,
  papiername,
  stuecktext,
  VORGANGSART,
  type Depotdaten,
  type Vorgang,
  type Vorgangsart,
  type Wertpapier,
} from "./texte";
import { VorgangFormular } from "./VorgangFormular";

type Papiere = Map<string, Wertpapier>;
type Position = Schemas["DepotpositionAusgabe"];
type Posten = Schemas["DepotpostenAusgabe"];

interface Seite {
  daten: Depotdaten;
  papiere: Papiere;
  /** Nach dem Speichern: Dialog schließen und neu laden. */
  mitSchluss: (schliessen: () => void) => () => void;
  tue: (anfrage: Promise<{ error?: unknown }>) => Promise<void>;
}

const angaben = (teile: (string | null | undefined | false)[]) => teile.filter(Boolean).join(" · ");

// --- Bestand ------------------------------------------------------------------------------------

function Postenliste({ posten, art }: { posten: Posten[]; art: Wertpapier["art"] | undefined }) {
  return (
    <ul>
      {posten.map((p) => (
        <li key={p.vorgang_id}>
          {formatiereDatum(p.angeschafft_am)}: {stuecktext(p.stueck, art)},{" "}
          {p.einstand === null ? "Einstand unbekannt" : `Einstand ${formatiereBetrag(p.einstand)}`}
        </li>
      ))}
    </ul>
  );
}

function Bestandszeile({ p, papiere, mitSchluss }: { p: Position } & Omit<Seite, "daten" | "tue">) {
  const papier = papiere.get(p.wertpapier_id);
  return (
    <li className="fm-stapel-eng">
      <div className="fm-neben fm-zwischen">
        <span className="fm-fett fm-umbruch">{papiername(papier)}</span>
        <span className="fm-fett fm-betrag">
          {p.kurswert === null ? "Kein Kurs" : formatiereBetrag(p.kurswert)}
        </span>
      </div>
      <p className="fm-klein fm-leise fm-umbruch">
        {angaben([
          stuecktext(p.stueck, papier?.art),
          papier?.kurs &&
            p.kurs_vor_teilung === null &&
            `Kurs ${kurstext(papier.kurs.kurs, papier.art)} vom ${formatiereDatum(papier.kurs.tag)}`,
          papier?.kurs && p.kurs_vor_teilung === null && geltendeUmrechnung(papier.kurs),
          p.einstand !== null && `Einstand ${formatiereBetrag(p.einstand)}`,
          p.gewinn !== null && gewinntext(p.gewinn),
          !istNull(p.stueck_ohne_einstand) &&
            `Einstand unbekannt für ${stuecktext(p.stueck_ohne_einstand, papier?.art)}`,
        ])}
      </p>
      {papier?.kurs &&
        p.kurs_vor_teilung === null &&
        kurshinweise(papier.kurs).map((h) => (
          <p key={h} className="kern-body">
            {h}
          </p>
        ))}
      {p.kurs_vor_teilung !== null && (
        <p className="kern-body">
          Der letzte Kurs ist von vor der Teilung am {formatiereDatum(p.kurs_vor_teilung)}. Trage
          einen neuen ein.
        </p>
      )}
      <details className="fm-aufklapper">
        <summary>Wann gekauft</summary>
        <Postenliste posten={p.posten} art={papier?.art} />
      </details>
      {papier && (
        <div className="fm-aktionen">
          <Dialogknopf text="Kurs eintragen" titel={`Kurs: ${papiername(papier)}`} klein>
            {(schliessen) => <KursFormular papier={papier} fertig={mitSchluss(schliessen)} />}
          </Dialogknopf>
        </div>
      )}
    </li>
  );
}

function Bestand(seite: Seite) {
  const { daten, papiere, mitSchluss } = seite;
  const umgerechnet = daten.positionen.some((p) => {
    const kurs = papiere.get(p.wertpapier_id)?.kurs;
    return p.kurs_vor_teilung === null && kurs && geltendeUmrechnung(kurs) !== null;
  });
  return (
    <>
      <section aria-labelledby="d-stand" className="kern-stack">
        <h2 className="kern-heading-medium" id="d-stand">
          Kurswert am {formatiereDatum(daten.stichtag)}
        </h2>
        <p className="fm-kennzahl">
          {daten.wertpapiere > 0 && daten.ohne_kurs === daten.wertpapiere
            ? "Kein Kurs"
            : formatiereBetrag(daten.kurswert)}
        </p>
        {daten.ohne_kurs > 0 && daten.ohne_kurs < daten.wertpapiere && (
          <p className="kern-body">
            {daten.ohne_kurs === 1 ? "Ein Wertpapier hat" : `${daten.ohne_kurs} Wertpapiere haben`}{" "}
            keinen Kurs und {daten.ohne_kurs === 1 ? "fehlt" : "fehlen"} in der Summe.
          </p>
        )}
        <p className="fm-klein fm-leise fm-umbruch">
          {angaben([
            daten.bank,
            daten.geschlossen_am && `Geschlossen am ${formatiereDatum(daten.geschlossen_am)}`,
          ])}
        </p>
        <div className="fm-aktionsleiste">
          <NeuerVorgang {...seite} />
          <Dialogknopf text="Depot ändern">
            {(schliessen) => <DepotFormular depot={daten} fertig={mitSchluss(schliessen)} />}
          </Dialogknopf>
        </div>
      </section>
      <section aria-labelledby="d-bestand" className="kern-stack">
        <h2 className="kern-heading-medium" id="d-bestand">
          Wertpapiere
        </h2>
        {daten.positionen.length === 0 ? (
          <p className="kern-body">
            Kein Bestand an diesem Tag. Erfasse zuerst einen Kauf oder eine Einbuchung.
          </p>
        ) : (
          <ul className="fm-eintraege">
            {daten.positionen.map((p) => (
              <Bestandszeile key={p.wertpapier_id} p={p} {...seite} />
            ))}
          </ul>
        )}
        {umgerechnet && <p className="fm-klein fm-leise">{KANN_ABWEICHEN}</p>}
      </section>
    </>
  );
}

// --- Vorgänge -----------------------------------------------------------------------------------

function NeuerVorgang({ daten, papiere, mitSchluss }: Seite) {
  if (daten.geschlossen_am) return null;
  return (
    <Dialogknopf text="Vorgang erfassen" haupt>
      {(schliessen) => (
        <VorgangFormular
          depotId={daten.id}
          vorgang={null}
          papiere={[...papiere.values()]}
          fertig={mitSchluss(schliessen)}
        />
      )}
    </Dialogknopf>
  );
}

function Vorgangszeile({ v, daten, papiere, mitSchluss, tue }: { v: Vorgang } & Seite) {
  const papier = v.wertpapier_id ? papiere.get(v.wertpapier_id) : undefined;
  return (
    <li className="fm-stapel-eng">
      <div className="fm-neben fm-zwischen">
        <span className="fm-fett fm-umbruch">
          {VORGANGSART[v.art]}
          {v.wertpapier_id && ` ${papiername(papier)}`}
        </span>
        {!istNull(v.geldfluss) && (
          <span className="fm-fett fm-betrag">{formatiereBetrag(v.geldfluss)}</span>
        )}
      </div>
      <p className="fm-klein fm-leise fm-umbruch">
        {angaben([
          formatiereDatum(v.tag),
          v.stueck && stuecktext(v.stueck, papier?.art),
          v.neu && v.alt && `${formatiereZahl(v.neu)} neue für ${formatiereZahl(v.alt)} alte`,
          v.betrag && `Betrag ${formatiereBetrag(v.betrag)}`,
          v.art !== "gebuehr" && !istNull(v.gebuehr) && `Gebühr ${formatiereBetrag(v.gebuehr)}`,
          v.art !== "steuer" && !istNull(v.steuer) && `Steuer ${formatiereBetrag(v.steuer)}`,
          v.einstand && `Einstand ${formatiereBetrag(v.einstand)}`,
          v.angeschafft_am && `Angeschafft am ${formatiereDatum(v.angeschafft_am)}`,
          v.fremdwaehrung &&
            `Abgerechnet in ${v.fremdwaehrung}${
              v.umrechnungskurs ? ` zum Kurs ${formatiereZahl(v.umrechnungskurs)}` : ""
            }`,
          v.nicht_lesbar && "Notiz nicht lesbar",
        ])}
      </p>
      {v.notiz && <p className="kern-body fm-umbruch">{v.notiz}</p>}
      {v.storniert ? (
        <p>
          <span className="fm-etikett">Storniert</span>
        </p>
      ) : (
        !daten.geschlossen_am && (
          <div className="fm-aktionen">
            <Dialogknopf text="Berichtigen" titel="Vorgang berichtigen" klein>
              {(schliessen) => (
                <VorgangFormular
                  depotId={daten.id}
                  vorgang={v}
                  papiere={[...papiere.values()]}
                  fertig={mitSchluss(schliessen)}
                />
              )}
            </Dialogknopf>
            <Rueckfrage
              text="Stornieren"
              frage="Der Vorgang gilt danach als nie geschehen. Das lässt sich nicht zurücknehmen."
              ja="Ja, stornieren"
              tue={() =>
                tue(
                  api.POST("/api/depot/vorgaenge/{vorgang_id}/storno", {
                    params: { path: { vorgang_id: v.id } },
                  }),
                )
              }
            />
          </div>
        )
      )}
    </li>
  );
}

const PAKET = 50;
/** Ab so vielen Vorgängen lohnen sich die Filter. */
const FILTER_AB = 10;
const STORNIERT = "storniert";
const KEIN_FILTER = { papier: "", art: "" as Vorgangsart | typeof STORNIERT | "", jahr: "" };
type Vorgangsfilter = typeof KEIN_FILTER;

const jahrVon = (v: Vorgang) => v.tag.slice(0, 4);
const passt = (v: Vorgang, { papier, art, jahr }: Vorgangsfilter) =>
  (papier === "" || v.wertpapier_id === papier) &&
  (art === "" || (art === STORNIERT ? v.storniert : v.art === art)) &&
  (jahr === "" || jahrVon(v) === jahr);

/** Zur Wahl steht nur, was vorkommt. */
function Vorgangsfilterfelder({
  vorgaenge,
  papiere,
  filter,
  setze,
}: {
  vorgaenge: Vorgang[];
  papiere: Papiere;
  filter: Vorgangsfilter;
  setze: (filter: Vorgangsfilter) => void;
}) {
  const [offen, setOffen] = useState(false);
  const aktive = Object.values(filter).filter((wert) => wert !== "").length;
  const arten = new Set(vorgaenge.map((v) => v.art));
  const ids = new Set(vorgaenge.map((v) => v.wertpapier_id));
  const jahre = [...new Set(vorgaenge.map(jahrVon))].sort().reverse();
  return (
    <div className="fm-suchleiste" role="group" aria-label="Vorgänge filtern">
      <button
        type="button"
        className="kern-btn kern-btn--secondary fm-suchleiste__knopf"
        aria-expanded={offen}
        aria-controls="v-felder"
        onClick={() => setOffen(!offen)}
      >
        <SlidersHorizontal aria-hidden="true" className="fm-symbol" />
        <span className="kern-label">{aktive > 0 ? `Filter (${aktive})` : "Filter"}</span>
      </button>
      <div id="v-felder" className="fm-formular fm-suchleiste__felder" data-offen={offen}>
        <Auswahl
          id="v-papier"
          label="Wertpapier"
          leer="Alle"
          werte={[...papiere.values()]
            .filter((p) => ids.has(p.id))
            .map((p) => [p.id, papiername(p)] as const)}
          wert={filter.papier}
          setWert={(papier) => setze({ ...filter, papier })}
        />
        <Auswahl<Vorgangsfilter["art"]>
          id="v-art"
          label="Art"
          leer="Alle"
          werte={[
            ...(Object.keys(VORGANGSART) as Vorgangsart[])
              .filter((a) => arten.has(a))
              .map((a) => [a, VORGANGSART[a]] as const),
            ...(vorgaenge.some((v) => v.storniert)
              ? [[STORNIERT, "Nur stornierte"] as const]
              : []),
          ]}
          wert={filter.art}
          setWert={(art) => setze({ ...filter, art })}
        />
        <Auswahl
          id="v-jahr"
          label="Jahr"
          leer="Alle"
          werte={jahre.map((j) => [j, j] as const)}
          wert={filter.jahr}
          setWert={(jahr) => setze({ ...filter, jahr })}
        />
      </div>
    </div>
  );
}

function Vorgaenge(seite: Seite) {
  const { daten, papiere } = seite;
  const [filter, setFilter] = useState(KEIN_FILTER);
  const [sichtbar, setSichtbar] = useState(PAKET);
  const liste = daten.vorgaenge.filter((v) => passt(v, filter));
  const rest = liste.length - sichtbar;
  const zahl = (n: number) => formatiereZahl(String(n));
  return (
    <section aria-label="Vorgänge" className="kern-stack">
      <p className="kern-body">
        {daten.vorgaenge.length === 0
          ? "Noch kein Vorgang. Erfasse zuerst einen Kauf oder eine Einbuchung."
          : "Der Betrag rechts ist das, was sich auf dem Bankkonto bewegt."}
      </p>
      <div className="fm-aktionsleiste">
        <NeuerVorgang {...seite} />
      </div>
      {daten.vorgaenge.length > 0 && (
        <>
          {daten.vorgaenge.length > FILTER_AB && (
            <>
              <Vorgangsfilterfelder
                vorgaenge={daten.vorgaenge}
                papiere={papiere}
                filter={filter}
                setze={(neu) => {
                  setFilter(neu);
                  setSichtbar(PAKET);
                }}
              />
              <p className="fm-klein fm-leise" role="status">
                {liste.length === 0
                  ? "Kein Vorgang passt zum Filter."
                  : `${zahl(liste.length)} von ${zahl(daten.vorgaenge.length)} Vorgängen, die neuesten zuerst`}
              </p>
            </>
          )}
          <ul className="fm-eintraege">
            {liste.slice(0, sichtbar).map((v) => (
              <Vorgangszeile key={v.id} v={v} {...seite} />
            ))}
          </ul>
          {rest > 0 && (
            <div>
              <Knopf art="secondary" onClick={() => setSichtbar(sichtbar + PAKET)}>
                {`${Math.min(rest, PAKET)} weitere von ${zahl(rest)} anzeigen`}
              </Knopf>
            </div>
          )}
        </>
      )}
    </section>
  );
}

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
  const [papiere, setPapiere] = useState<Papiere>(new Map());
  const [fehler, setFehler] = useState<string | null>(null);

  const lade = useCallback(async () => {
    const [depot, liste] = await Promise.all([
      api.GET("/api/depot/depots/{depot_id}", {
        params: { path: { depot_id: id }, query: { stichtag } },
      }),
      api.GET("/api/depot/wertpapiere", { params: { query: { stichtag } } }),
    ]);
    if (depot.data && liste.data) {
      setPapiere(new Map(liste.data.map((p) => [p.id, p])));
      setDaten(depot.data);
      setFehler(null);
    } else {
      setFehler(fehlertext(depot.error ?? liste.error));
    }
  }, [id, stichtag]);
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
      {!seite ? (
        !fehler && <p className="kern-body">Lädt …</p>
      ) : (
        <>
          {(reiter === "bestand" || reiter === "ergebnis") && (
            <Textfeld
              id="d-stichtag"
              label="Stand am"
              type="date"
              wert={stichtag}
              setWert={(tag) => tag && setStichtag(tag)}
            />
          )}
          {reiter === "bestand" && <Kursstatus geaendert={() => void lade()} />}
          {reiter === "bestand" && <Bestand {...seite} />}
          {reiter === "vorgaenge" && <Vorgaenge {...seite} />}
          {reiter === "ergebnis" && <Ergebnis {...seite} />}
          {reiter === "sparplaene" && <Sparplaene {...seite} />}
          {reiter === "einlesen" && <Einlesen depotId={id} uebernommen={() => void lade()} />}
        </>
      )}
    </article>
  );
}
