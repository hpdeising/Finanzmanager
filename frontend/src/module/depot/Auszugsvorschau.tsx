// SPDX-License-Identifier: AGPL-3.0-or-later
// Vorschau eines Auszugs mit Vorlage (Fachkonzept Kap. 5.7, E-74): Zusammenfassung, Bestand je
// Wertpapier nach dem Import, dann die Zeilen. Den Bestand rechnet der Server, auch wenn sich die
// Auswahl ändert. Gezeigt werden Pakete von Zeilen, damit auch 5.000 bedienbar bleiben.
import { useEffect, useMemo, useRef, useState } from "react";

import { api, fehlertext, type Schemas } from "../../kern/api/client";
import type { Dateiinhalt } from "../../kern/datei";
import { formatiereDatum, formatiereZeitpunkt } from "../../kern/datum";
import { Haken, Knopf } from "../../kern/formular";
import { formatiereBetrag, formatiereZahl } from "../../kern/geld";
import { Meldung } from "../../kern/Meldung";
import { zeilentext } from "./Auszugskuerzel";
import { papiername, stuecktext, VORGANGSART, type Wertpapier } from "./texte";

type Vorschau = Schemas["AuszugVorschau"];
type Zeile = Schemas["AuszugszeileAusgabe"];
type Stand = Schemas["Auszugsstand"];

const PAKET = 50;
const RUHE_MS = 400;
const STAND: Record<Stand, string> = {
  neu: "Neu",
  moegliche_dublette: "Gibt es vielleicht schon",
  vorhanden: "Schon übernommen",
  ohne_wertpapier: "Ohne Wertpapier",
};
const STAENDE = Object.keys(STAND) as Stand[];

function Zahl({ name, wert, dazu }: { name: string; wert: number; dazu?: string | false }) {
  return (
    <div className="kern-description-list-item">
      <dt className="kern-description-list-item__key">{name}</dt>
      <dd className="kern-description-list-item__value">
        {wert}
        {dazu && <span className="fm-leise"> ({dazu})</span>}
      </dd>
    </div>
  );
}

function Zusammenfassung({ vorschau }: { vorschau: Vorschau }) {
  const je = (stand: Stand) => vorschau.zeilen.filter((z) => z.stand === stand).length;
  const ohne = je("ohne_wertpapier");
  const { ein_auszahlungen: geld, unbekannt } = vorschau;
  const vielleicht = je("moegliche_dublette");
  return (
    <dl className="kern-description-list">
      <Zahl name="Neu" wert={je("neu")} />
      {vielleicht > 0 && (
        <Zahl name="Gibt es vielleicht schon" wert={vielleicht} dazu="anders erfasst" />
      )}
      <Zahl name="Schon vorhanden" wert={je("vorhanden")} />
      <Zahl
        name="Nicht übernommen"
        wert={geld + ohne}
        dazu={[
          geld > 0 && `${geld} Ein- und Auszahlungen`,
          ohne > 0 && `${ohne} ohne Wertpapier`,
        ]
          .filter(Boolean)
          .join(", ")}
      />
      <Zahl name="Unbekannt" wert={unbekannt.reduce((summe, u) => summe + u.anzahl, 0)} />
      <Zahl name="Mit Fehler" wert={vorschau.fehler.length} />
    </dl>
  );
}

function Hinweise({ vorschau, zuordnen }: { vorschau: Vorschau; zuordnen: () => void }) {
  const offen = vorschau.kuerzel.filter((k) => k.wertpapier_id === null);
  return (
    <>
      {vorschau.unbekannt.length > 0 && (
        <Meldung art="warning">
          Das kennt das Programm noch nicht:{" "}
          {vorschau.unbekannt.map((u) => `${u.art} (${zeilentext(u.anzahl)})`).join(", ")}. Erfasse
          diese Vorgänge von Hand, sonst fehlen sie im Depot.
        </Meldung>
      )}
      {offen.length > 0 && (
        <Meldung art="warning">
          Diese Zeilen fehlen, weil ihr Kürzel kein Wertpapier hat:{" "}
          {offen.map((k) => `${k.kuerzel} (${zeilentext(k.zeilen)})`).join(", ")}.
        </Meldung>
      )}
      <div>
        <Knopf onClick={zuordnen}>Zuordnung der Kürzel ändern</Knopf>
      </div>
      {vorschau.fehler.length > 0 && (
        <details className="fm-aufklapper">
          <summary>
            {vorschau.fehler.length === 1
              ? "Eine Zeile mit Fehler"
              : `${vorschau.fehler.length} Zeilen mit Fehler`}
          </summary>
          <ul>
            {vorschau.fehler.slice(0, 2 * PAKET).map((f) => (
              <li key={f.nummer}>
                Zeile {f.nummer}: {f.fehler}
              </li>
            ))}
            {vorschau.fehler.length > 2 * PAKET && <li>Und weitere.</li>}
          </ul>
        </details>
      )}
      {vorschau.zeilen.some((z) => z.art === "ausschuettung") && (
        <p className="kern-body">
          Bei Ausschüttungen steht der gutgeschriebene Betrag. Ob Steuer abgezogen wurde, sagt der
          Auszug nicht; das Programm berechnet keine.
        </p>
      )}
    </>
  );
}

function Bestand({
  bestand,
  papiere,
  rechnet,
}: {
  bestand: Vorschau["bestand"];
  papiere: Map<string, Wertpapier>;
  rechnet: boolean;
}) {
  return (
    <section aria-labelledby="a-bestand" className="kern-stack" aria-busy={rechnet}>
      <h3 className="kern-heading-small" id="a-bestand">
        Bestand nach dem Import
      </h3>
      <p className="kern-body" role="status">
        {rechnet
          ? "Wird neu berechnet …"
          : "Vergleiche ihn mit der App deiner Bank. Er folgt der Auswahl unten."}
      </p>
      {bestand.length === 0 ? (
        <p className="kern-body">Kein Wertpapier.</p>
      ) : (
        <ul className="fm-eintraege">
          {bestand.map((b) => {
            const papier = papiere.get(b.wertpapier_id);
            return (
              <li key={b.wertpapier_id} className="fm-stapel-eng">
                <div className="fm-neben fm-zwischen">
                  <span className="fm-fett fm-umbruch">{papiername(papier)}</span>
                  <span className="fm-fett fm-betrag">
                    {b.nachher === null ? "Geht nicht auf" : stuecktext(b.nachher, papier?.art)}
                  </span>
                </div>
                <p className="fm-klein fm-leise">Bisher {stuecktext(b.vorher, papier?.art)}</p>
                {b.nachher === null && (
                  <p className="kern-body">
                    Am {formatiereDatum(b.ueberschritten_am)} ginge mehr hinaus, als im Depot ist.
                    Vielleicht fehlt ein früherer Kauf.
                  </p>
                )}
              </li>
            );
          })}
        </ul>
      )}
    </section>
  );
}

function Vorschauzeile({
  z,
  papier,
  gewaehlt,
  waehle,
  mitGebuehr,
  setMitGebuehr,
}: {
  z: Zeile;
  papier: Wertpapier | undefined;
  gewaehlt: boolean;
  waehle: (an: boolean) => void;
  mitGebuehr: boolean;
  setMitGebuehr: (an: boolean) => void;
}) {
  const was = `${VORGANGSART[z.art]} ${z.wertpapier_id ? papiername(papier) : z.kuerzel}`;
  const betrag = mitGebuehr ? z.betrag : z.gesamt;
  return (
    <li className="fm-stapel-eng">
      {z.wertpapier_id ? (
        <Haken
          id={`a-zeile-${z.nummer}`}
          label={`${was}, Zeile ${z.nummer}`}
          wert={gewaehlt}
          setWert={waehle}
        />
      ) : (
        <p className="fm-fett fm-umbruch">
          {was}, Zeile {z.nummer}
        </p>
      )}
      <p className="fm-klein fm-leise fm-umbruch">
        {[
          formatiereZeitpunkt(z.zeitpunkt),
          z.stueck && stuecktext(z.stueck, papier?.art),
          `Betrag ${formatiereBetrag(betrag)}`,
          z.umrechnungskurs &&
            `umgerechnet aus ${z.fremdwaehrung} zum Kurs ${formatiereZahl(z.umrechnungskurs)}`,
        ]
          .filter(Boolean)
          .join(" · ")}
      </p>
      {z.gebuehr !== null && z.wertpapier_id && (
        <Haken
          id={`a-gebuehr-${z.nummer}`}
          label={`Gebühr ${formatiereBetrag(z.gebuehr)}, aus der Differenz berechnet`}
          wert={mitGebuehr}
          setWert={setMitGebuehr}
        />
      )}
      {z.abweichung && (
        <p className="fm-klein">
          Stück mal Preis passt nicht zum Gesamtbetrag. Übernommen wird der Gesamtbetrag.
        </p>
      )}
      {z.stand !== "neu" && (
        <p>
          <span className="fm-etikett">{STAND[z.stand]}</span>
        </p>
      )}
    </li>
  );
}

const mit = (menge: Set<number>, nummer: number, an: boolean) => {
  const neu = new Set(menge);
  if (an) neu.add(nummer);
  else neu.delete(nummer);
  return neu;
};

export function Auszugsvorschau({
  depotId,
  vorlage,
  datei,
  vorschau,
  papiere,
  zuordnen,
  abbrechen,
  neuLesen,
  fertig,
}: {
  depotId: string;
  vorlage: Schemas["Auszugsvorlage"];
  datei: Dateiinhalt;
  vorschau: Vorschau;
  papiere: Wertpapier[];
  zuordnen: () => void;
  abbrechen: () => void;
  neuLesen: () => void;
  fertig: (anzahl: number) => void;
}) {
  const neue = useMemo(
    () => new Set(vorschau.zeilen.filter((z) => z.stand === "neu").map((z) => z.nummer)),
    [vorschau],
  );
  const [wahl, setWahl] = useState(neue);
  const [ohneGebuehr, setOhneGebuehr] = useState<Set<number>>(new Set());
  const [bestand, setBestand] = useState(vorschau.bestand);
  const [rechnet, setRechnet] = useState(false);
  const [filter, setFilter] = useState<Stand | "alle">("alle");
  const [sichtbar, setSichtbar] = useState(PAKET);
  const [fehler, setFehler] = useState<string | null>(null);
  const [laeuft, setLaeuft] = useState(false);
  const jePapier = useMemo(() => new Map(papiere.map((p) => [p.id, p])), [papiere]);
  const gerechnetFuer = useRef(neue);
  const pfad = { params: { path: { depot_id: depotId } } };

  useEffect(() => {
    if (wahl === gerechnetFuer.current) return;
    setRechnet(true);
    let aktuell = true;
    const warte = setTimeout(() => {
      void api
        .POST("/api/depot/depots/{depot_id}/auszug/bestand", {
          params: { path: { depot_id: depotId } },
          body: { ...datei, vorlage, zeilen: [...wahl].map((nummer) => ({ nummer })) },
        })
        .then(({ data, error }) => {
          if (!aktuell) return;
          gerechnetFuer.current = wahl;
          setRechnet(false);
          if (data) setBestand(data);
          else setFehler(fehlertext(error));
        });
    }, RUHE_MS);
    return () => {
      aktuell = false;
      clearTimeout(warte);
    };
  }, [wahl, depotId, datei, vorlage]);

  // Die neuesten zuerst, wie überall im Depot.
  const zeilen = useMemo(
    () => vorschau.zeilen.filter((z) => filter === "alle" || z.stand === filter).reverse(),
    [vorschau, filter],
  );
  const rest = zeilen.length - sichtbar;
  const mitGebuehren = vorschau.zeilen.filter((z) => z.gebuehr !== null && z.wertpapier_id);

  async function uebernehmen() {
    setLaeuft(true);
    const { data, error } = await api.POST("/api/depot/depots/{depot_id}/auszug", {
      ...pfad,
      body: {
        ...datei,
        vorlage,
        zeilen: vorschau.zeilen
          .filter((z) => wahl.has(z.nummer))
          .map((z) => ({
            nummer: z.nummer,
            ohne_gebuehr: ohneGebuehr.has(z.nummer),
            nochmal: z.stand === "vorhanden",
          })),
      },
    });
    setLaeuft(false);
    if (data) fertig(data.anzahl);
    else setFehler(fehlertext(error));
  }

  return (
    <section aria-labelledby="a-vorschau" className="kern-stack">
      <h2 className="kern-heading-medium" id="a-vorschau">
        Was im Auszug steht
      </h2>
      <Zusammenfassung vorschau={vorschau} />
      <Hinweise vorschau={vorschau} zuordnen={zuordnen} />
      <Bestand bestand={bestand} papiere={jePapier} rechnet={rechnet} />
      <section aria-labelledby="a-zeilen" className="kern-stack">
        <h3 className="kern-heading-small" id="a-zeilen">
          Zeilen
        </h3>
        <p className="kern-body">
          Übernommen wird, was angehakt ist, alles zusammen oder gar nichts.
        </p>
        <div className="fm-neben fm-neben--eng" role="group" aria-label="Zeilen filtern">
          {(["alle", ...STAENDE] as const).map((s) => {
            const zahl =
              s === "alle"
                ? vorschau.zeilen.length
                : vorschau.zeilen.filter((z) => z.stand === s).length;
            return (
              (s === "alle" || zahl > 0) && (
                <button
                  key={s}
                  type="button"
                  className="fm-filter"
                  aria-pressed={filter === s}
                  onClick={() => {
                    setFilter(s);
                    setSichtbar(PAKET);
                  }}
                >
                  {s === "alle" ? "Alle" : STAND[s]} <span className="fm-leise">{zahl}</span>
                </button>
              )
            );
          })}
        </div>
        <div className="fm-aktionen">
          <Knopf gesperrt={neue.size === 0} onClick={() => setWahl(neue)}>
            Alle neuen anhaken
          </Knopf>
          <Knopf gesperrt={wahl.size === 0} onClick={() => setWahl(new Set())}>
            Keine anhaken
          </Knopf>
        </div>
        {mitGebuehren.length > 0 && (
          <>
            <p className="kern-body">
              Der Auszug hat keine Spalte für Gebühren. Weicht der Gesamtbetrag deutlich von Stück
              mal Preis ab, vermutet das Programm eine.
            </p>
            <Haken
              id="a-gebuehren"
              label={`Vermutete Gebühren übernehmen (${zeilentext(mitGebuehren.length)})`}
              wert={mitGebuehren.some((z) => !ohneGebuehr.has(z.nummer))}
              setWert={(an) =>
                setOhneGebuehr(new Set(an ? [] : mitGebuehren.map((z) => z.nummer)))
              }
            />
          </>
        )}
        <ul className="fm-eintraege">
          {zeilen.slice(0, sichtbar).map((z) => (
            <Vorschauzeile
              key={z.nummer}
              z={z}
              papier={z.wertpapier_id ? jePapier.get(z.wertpapier_id) : undefined}
              gewaehlt={wahl.has(z.nummer)}
              waehle={(an) => setWahl(mit(wahl, z.nummer, an))}
              mitGebuehr={!ohneGebuehr.has(z.nummer)}
              setMitGebuehr={(an) => setOhneGebuehr(mit(ohneGebuehr, z.nummer, !an))}
            />
          ))}
        </ul>
        {rest > 0 && (
          <div>
            <Knopf art="secondary" onClick={() => setSichtbar(sichtbar + PAKET)}>
              {`${Math.min(rest, PAKET)} weitere von ${rest} anzeigen`}
            </Knopf>
          </div>
        )}
      </section>
      {fehler && (
        <>
          <Meldung art="danger">{fehler}</Meldung>
          <div>
            <Knopf onClick={neuLesen}>Vorschau neu laden</Knopf>
          </div>
        </>
      )}
      <div className="fm-aktionsleiste">
        <button
          type="button"
          className="kern-btn kern-btn--primary"
          disabled={laeuft || wahl.size === 0}
          onClick={() => void uebernehmen()}
        >
          <span className="kern-label">
            {laeuft
              ? "Wird übernommen …"
              : wahl.size === 1
                ? "1 Vorgang übernehmen"
                : `${wahl.size} Vorgänge übernehmen`}
          </span>
        </button>
        <Knopf gesperrt={laeuft} onClick={abbrechen}>
          Andere Datei
        </Knopf>
      </div>
    </section>
  );
}
