// SPDX-License-Identifier: AGPL-3.0-or-later
// Ertrag und Ziele eines Depots (Fachkonzept Kap. 5.7, E-82): Ausschüttungen im Monatsschnitt, je
// Monat und je Wertpapier, dazu ein eigenes Ziel und eine eigene Grenze. Die Seite nennt, was ist,
// und rät zu nichts. Gerechnet wird im Backend.
import { useState, type FormEvent, type ReactNode } from "react";

import { api, type Schemas } from "../../kern/api/client";
import { formatiereDatum } from "../../kern/datum";
import { Dialogknopf } from "../../kern/Dialogknopf";
import { Absenden, Auswahl, Knopf, Textfeld } from "../../kern/formular";
import {
  betragAusEingabe,
  betragZurEingabe,
  formatiereBetrag,
  formatiereZahl,
  zahlAusEingabe,
  zahlZurEingabe,
} from "../../kern/geld";
import { Meldung } from "../../kern/Meldung";
import { useSenden } from "../../kern/senden";
import { Saeulen } from "./Saeulen";
import type { Seite } from "./seite";
import { Kopfzelle, sortiere, Sortierwahl, useSortierung, type Spalte } from "./sortieren";
import {
  gewinnbetrag,
  gewinnfarbe,
  GRUNDLAGE,
  GRUNDLAGE_IM_SATZ,
  papiername,
  prozenttext,
  type Auswertung,
  type Auswertungszeile,
  type Grundlage,
} from "./texte";

const STRICH = "–";
/** So viele Wertpapiere zeigt „Hängt zu viel an einem Papier?“, die größten zuerst. */
const GROESSTE = 7;

interface Angaben {
  auswertung: Auswertung;
  seite: Seite;
  grundlage: Grundlage;
}

// --- Ziel und Grenze festlegen --------------------------------------------------------------------

/** Ein Feld mit „Speichern“ und, wenn es schon einen Wert gibt, „Entfernen“. */
function Wertformular({
  children,
  vorhanden,
  entfernen,
  speichere,
  stand: { fehler, laeuft },
}: {
  children: ReactNode;
  vorhanden: boolean;
  entfernen: string;
  /** Mit null wird der Wert entfernt. */
  speichere: (entfernt: boolean) => void;
  stand: { fehler: string | null; laeuft: boolean };
}) {
  return (
    <form
      className="kern-stack"
      onSubmit={(e: FormEvent) => {
        e.preventDefault();
        speichere(false);
      }}
    >
      {fehler && <Meldung art="danger">{fehler}</Meldung>}
      {children}
      <div className="fm-aktionsleiste">
        <Absenden laeuft={laeuft}>Speichern</Absenden>
        {vorhanden && (
          <Knopf gesperrt={laeuft} onClick={() => speichere(true)}>
            {entfernen}
          </Knopf>
        )}
      </div>
    </form>
  );
}

function ZielFormular({
  depotId,
  ziel,
  fertig,
}: {
  depotId: string;
  ziel: string | null;
  fertig: () => void;
}) {
  const [eingabe, setEingabe] = useState(ziel ? betragZurEingabe(ziel) : "");
  const stand = useSenden(fertig);
  return (
    <Wertformular
      vorhanden={ziel !== null}
      entfernen="Ziel entfernen"
      stand={stand}
      speichere={(entfernt) => {
        const betrag = entfernt ? null : betragAusEingabe(eingabe);
        if (betrag === null && !entfernt) {
          stand.setFehler("Der Betrag ist ungültig, etwa 50,00.");
          return;
        }
        void stand.sende(
          api.PUT("/api/depot/depots/{depot_id}/ziel", {
            params: { path: { depot_id: depotId } },
            body: { betrag },
          }),
        );
      }}
    >
      <Textfeld
        id="z-betrag"
        label="Ausschüttungen im Monat in Euro"
        hinweis="Nur du siehst dein Ziel."
        betrag
        wert={eingabe}
        setWert={setEingabe}
      />
    </Wertformular>
  );
}

function GrenzeFormular({
  depotId,
  grenze,
  fertig,
}: {
  depotId: string;
  grenze: string | null;
  fertig: () => void;
}) {
  const [eingabe, setEingabe] = useState(grenze ? zahlZurEingabe(grenze) : "");
  const stand = useSenden(fertig);
  return (
    <Wertformular
      vorhanden={grenze !== null}
      entfernen="Grenze entfernen"
      stand={stand}
      speichere={(entfernt) => {
        const prozent = entfernt ? null : zahlAusEingabe(eingabe.replace("%", ""));
        if (prozent === null && !entfernt) {
          stand.setFehler("Die Grenze ist ungültig, etwa 25 oder 12,5.");
          return;
        }
        void stand.sende(
          api.PUT("/api/depot/depots/{depot_id}/grenze", {
            params: { path: { depot_id: depotId } },
            body: { prozent },
          }),
        );
      }}
    >
      <Textfeld
        id="z-grenze"
        label="Grenze in Prozent"
        hinweis="Anteil eines Wertpapiers am Kurswert des Depots. Nur du siehst deine Grenze."
        betrag
        wert={eingabe}
        setWert={setEingabe}
      />
    </Wertformular>
  );
}

// --- Monatsschnitt und Ziel -----------------------------------------------------------------------

function Ziel({ auswertung, seite, grundlage }: Angaben) {
  const { im_monat, im_monat_vorjahr, erster_vorgang, beginn, stichtag, ziel } = auswertung;
  const stand = grundlage === "angekommen" ? auswertung.ziel_angekommen : auswertung.ziel_davor;
  const satz = GRUNDLAGE_IM_SATZ[grundlage];
  const zielform = (text: string, haupt: boolean) => (
    <Dialogknopf text={text} titel="Dein Ziel" haupt={haupt}>
      {(schliessen) => (
        <ZielFormular
          depotId={seite.daten.id}
          ziel={ziel}
          fertig={seite.mitSchluss(schliessen)}
        />
      )}
    </Dialogknopf>
  );
  return (
    <section aria-labelledby="e-schnitt" className="fm-zielkarte fm-dicht">
      <div className="kern-stack">
        <h2 className="kern-heading-medium" id="e-schnitt">
          Dein Depot zahlt im Schnitt
        </h2>
        <p className="fm-kennzahl">
          {formatiereBetrag(im_monat[grundlage])}{" "}
          <span className="fm-kennzahl__einheit">im Monat</span>
        </p>
        {ziel !== null && stand && (
          <>
            <span className="fm-zielbalken" aria-hidden="true">
              <span style={{ width: `${Math.min(100, stand.erreicht)}%` }} />
            </span>
            <p className="fm-fett">
              {formatiereZahl(String(stand.erreicht))}&nbsp;% deines Ziels von{" "}
              {formatiereBetrag(ziel)}
            </p>
          </>
        )}
        <p className="fm-klein fm-leise">
          Ausschüttungen vom {formatiereDatum(beginn)} bis {formatiereDatum(stichtag)}, geteilt
          durch 12, {satz}.
          {im_monat_vorjahr &&
            ` ${Number(stichtag.slice(0, 4)) - 1} waren es ${formatiereBetrag(im_monat_vorjahr[grundlage])} im Monat.`}
          {erster_vorgang !== null &&
            erster_vorgang > beginn &&
            ` Das Depot beginnt erst am ${formatiereDatum(erster_vorgang)}.`}
        </p>
      </div>
      <div className="kern-stack">
        {ziel === null || !stand ? (
          <>
            <p className="kern-body">
              Wie viel soll im Monat ankommen? Das legst du selbst fest, wenn du willst.
            </p>
            <div>{zielform("Ziel festlegen", false)}</div>
          </>
        ) : (
          <>
            <p className="fm-fett">Dein Ziel: {formatiereBetrag(ziel)} im Monat</p>
            {stand.erreicht >= 100 && <p className="kern-body">Dieses Ziel ist erreicht.</p>}
            {stand.ueberschlag !== null && stand.ertrag && (
              <p className="kern-body">
                Überschlag: Beim heutigen Ertrag von {prozenttext(stand.ertrag)} im Jahr gehört dazu
                ein Kurswert von rund {formatiereZahl(stand.ueberschlag)}&nbsp;€. Gerechnet {satz}{" "}
                und ohne Kursänderung.
              </p>
            )}
            <div>{zielform("Ziel ändern", false)}</div>
          </>
        )}
      </div>
    </section>
  );
}

// --- Wann kommt Geld? -----------------------------------------------------------------------------

function Monate({ auswertung: { jahre, stichtag }, grundlage }: Angaben) {
  const [gewaehlt, setGewaehlt] = useState("");
  const jahr = jahre.find((j) => String(j.jahr) === gewaehlt) ?? jahre[0];
  return (
    <section aria-labelledby="e-monate" className="kern-stack fm-dicht">
      <h2 className="kern-heading-medium" id="e-monate">
        Wann kommt Geld?
      </h2>
      {!jahr ? (
        <p className="kern-body">Noch keine Ausschüttung.</p>
      ) : (
        <>
          {jahre.length > 1 && (
            <Auswahl
              id="e-jahr"
              label="Jahr"
              werte={jahre.map((j) => [String(j.jahr), String(j.jahr)] as const)}
              wert={String(jahr.jahr)}
              setWert={setGewaehlt}
            />
          )}
          <Saeulen
            jahr={jahr}
            vorjahr={jahre.find((j) => j.jahr === jahr.jahr - 1)}
            grundlage={grundlage}
            stichtag={stichtag}
          />
        </>
      )}
    </section>
  );
}

// --- Hängt zu viel an einem Papier? ---------------------------------------------------------------

function grenzsatz(anzahl: number, grenze: string): string {
  const ende = `über deiner Grenze von ${formatiereZahl(grenze)}\u00a0%.`;
  if (anzahl === 0) return `Kein Papier liegt ${ende}`;
  return anzahl === 1 ? `Ein Papier liegt ${ende}` : `${anzahl} Papiere liegen ${ende}`;
}

function Anteile({ auswertung, seite }: Angaben) {
  const { grenze, ueber_grenze } = auswertung;
  const alle = sortiere(
    auswertung.zeilen.filter((z) => z.anteil !== null),
    { name: "anteil", titel: "Anteil", wert: (z) => z.anteil?.genau ?? null },
    true,
    (z) => papiername(seite.papiere.get(z.wertpapier_id)),
  );
  // Bis zum nächsten vollen Zehner, damit Grenze und größter Anteil auf der Achse liegen.
  const hoechster = Math.max(Number(grenze ?? 0), Number(alle[0]?.anteil?.genau ?? 0));
  const achse = Math.min(100, Math.max(10, Math.ceil(hoechster / 10) * 10));
  const lage = (prozent: string) => `${(Number(prozent) / achse) * 100}%`;
  return (
    <section aria-labelledby="e-anteile" className="kern-stack fm-dicht">
      <h2 className="kern-heading-medium" id="e-anteile">
        Hängt zu viel an einem Papier?
      </h2>
      {alle.length === 0 ? (
        <p className="kern-body">
          Ohne Bestand mit Kurs gibt es keine Anteile.
          {grenze !== null && ` Deine Grenze: ${formatiereZahl(grenze)}\u00a0%.`}
        </p>
      ) : (
        <>
          {grenze !== null && <p className="fm-fett">{grenzsatz(ueber_grenze, grenze)}</p>}
          <ul className="fm-anteilsliste">
            {alle.slice(0, GROESSTE).map((z) => (
              <li key={z.wertpapier_id}>
                <span className="fm-kurz-1">
                  {papiername(seite.papiere.get(z.wertpapier_id))}
                </span>
                <span className="fm-anteilsliste__bahn" aria-hidden="true">
                  <span
                    className={z.ueber_grenze ? "fm-ueber-grenze" : ""}
                    style={{ width: lage(z.anteil!.genau) }}
                  />
                  {grenze !== null && (
                    <span className="fm-anteilsliste__grenze" style={{ left: lage(grenze) }} />
                  )}
                </span>
                <span className="fm-betrag">{prozenttext(z.anteil!)}</span>
              </li>
            ))}
          </ul>
          <p className="fm-klein fm-leise">
            {grenze !== null && "Gestrichelt: deine Grenze. "}
            Die Balken reichen bis {achse}&nbsp;%.
            {alle.length > GROESSTE && ` Gezeigt sind die ${GROESSTE} größten Anteile.`}
          </p>
        </>
      )}
      <div>
        <Dialogknopf
          text={grenze === null ? "Grenze festlegen" : "Grenze ändern"}
          titel="Deine Grenze"
        >
          {(schliessen) => (
            <GrenzeFormular
              depotId={seite.daten.id}
              grenze={grenze}
              fertig={seite.mitSchluss(schliessen)}
            />
          )}
        </Dialogknopf>
      </div>
    </section>
  );
}

// --- Welches Papier zahlt was? --------------------------------------------------------------------

interface Ertragszeile {
  a: Auswertungszeile;
  name: string;
  kurswert: string | null;
}

const spalten = (grundlage: Grundlage): readonly Spalte<Ertragszeile>[] => [
  { name: "name", titel: "Wertpapier", wert: (z) => z.name, text: true },
  { name: "aus", titel: "Ausschüttungen", wert: (z) => z.a.ausschuettungen[grundlage] },
  {
    name: "auf_kurswert",
    titel: "Ertrag auf den Kurswert",
    wert: (z) => z.a.ertrag_kurswert?.[grundlage].genau ?? null,
  },
  {
    name: "auf_einstand",
    titel: "Ertrag auf den Einstand",
    wert: (z) => z.a.ertrag_einstand?.[grundlage].genau ?? null,
  },
  { name: "kurswert", titel: "Kurswert", wert: (z) => z.kurswert },
  { name: "zusammen", titel: "Zusammen", wert: (z) => z.a.zusammen?.[grundlage] ?? null },
];

type Satz = Schemas["ErtragssatzAusgabe"] | null;

function JeWertpapier({ auswertung, seite, grundlage }: Angaben) {
  const { nicht_mehr, ausschuettungen, summe } = auswertung;
  const alleSpalten = spalten(grundlage);
  const sortierung = useSortierung(alleSpalten, "aus");
  const kurswerte = new Map(seite.daten.positionen.map((p) => [p.wertpapier_id, p.kurswert]));
  const zeilen = sortiere(
    auswertung.zeilen.map(
      (a): Ertragszeile => ({
        a,
        name: papiername(seite.papiere.get(a.wertpapier_id)),
        kurswert: kurswerte.get(a.wertpapier_id) ?? null,
      }),
    ),
    sortierung.spalte,
    sortierung.absteigend,
    (z) => z.name,
  );
  const verkauft = nicht_mehr.anzahl > 0 ? nicht_mehr.ausschuettungen[grundlage] : null;
  const groesster = Math.max(
    0,
    Number(verkauft ?? 0),
    ...zeilen.map((z) => Number(z.a.ausschuettungen[grundlage])),
  );
  const satz = (wert: Satz) => (wert ? prozenttext(wert[grundlage]) : STRICH);
  const betrag = (wert: string) => (
    <span className="fm-anteil">
      <span className="fm-anteil__bahn" aria-hidden="true">
        <span
          style={{ width: `${groesster > 0 ? (Math.max(0, Number(wert)) / groesster) * 100 : 0}%` }}
        />
      </span>
      <span>{formatiereBetrag(wert)}</span>
    </span>
  );
  return (
    <section aria-labelledby="e-papiere" className="kern-stack fm-dicht">
      <h2 className="kern-heading-medium" id="e-papiere">
        Welches Papier zahlt was?
      </h2>
      {zeilen.length === 0 && verkauft === null ? (
        <p className="kern-body">Kein Bestand an diesem Tag.</p>
      ) : (
        <>
          <p className="fm-klein fm-leise">
            Ausschüttungen und Erträge: 12 Monate, {GRUNDLAGE_IM_SATZ[grundlage]}. Zusammen: nicht
            realisierter Gewinn plus alle Ausschüttungen bis zum Stichtag, ohne Gewinne aus
            Verkäufen.
          </p>
          <div className="fm-auswertung fm-auswertung--ertrag">
            <Sortierwahl id="e-sortieren" spalten={alleSpalten} sortierung={sortierung} />
            <table className="kern-table">
              <caption className="kern-sr-only">Ertrag je Wertpapier</caption>
              <thead className="kern-table__head">
                <tr className="kern-table__row">
                  {alleSpalten.map((s) => (
                    <Kopfzelle key={s.name} spalte={s} sortierung={sortierung} />
                  ))}
                </tr>
              </thead>
              <tbody className="kern-table__body">
                {zeilen.map(({ a, name, kurswert }) => (
                  <tr key={a.wertpapier_id} className="kern-table__row">
                    <th scope="row" className="kern-table__header fm-umbruch">
                      {name}
                    </th>
                    <td className="kern-table__cell" data-feld="anteil" data-spalte="Ausschüttungen">
                      {betrag(a.ausschuettungen[grundlage])}
                    </td>
                    <td className="kern-table__cell" data-spalte="Ertrag auf den Kurswert">
                      {satz(a.ertrag_kurswert)}
                    </td>
                    <td className="kern-table__cell" data-spalte="Ertrag auf den Einstand">
                      {satz(a.ertrag_einstand)}
                    </td>
                    <td className="kern-table__cell" data-feld="kurswert">
                      {kurswert === null ? STRICH : formatiereBetrag(kurswert)}
                    </td>
                    <td
                      className={`kern-table__cell fm-fett ${gewinnfarbe(a.zusammen?.[grundlage]) ?? ""}`}
                      data-spalte="Zusammen"
                    >
                      {a.zusammen ? gewinnbetrag(a.zusammen[grundlage]) : STRICH}
                    </td>
                  </tr>
                ))}
                {verkauft !== null && (
                  <tr className="kern-table__row">
                    <th scope="row" className="kern-table__header fm-normal">
                      Nicht mehr im Bestand (
                      {nicht_mehr.anzahl === 1
                        ? "1 Wertpapier"
                        : `${nicht_mehr.anzahl} Wertpapiere`}
                      )
                    </th>
                    <td className="kern-table__cell" data-feld="anteil" data-spalte="Ausschüttungen">
                      {betrag(verkauft)}
                    </td>
                    {[0, 1, 2, 3].map((n) => (
                      <td key={n} className="kern-table__cell fm-nur-breit">
                        {STRICH}
                      </td>
                    ))}
                  </tr>
                )}
              </tbody>
              <tfoot>
                <tr className="kern-table__row">
                  <th scope="row" className="kern-table__header">
                    Summe
                  </th>
                  <td className="kern-table__cell" data-feld="anteil" data-spalte="Ausschüttungen">
                    {formatiereBetrag(ausschuettungen[grundlage])}
                  </td>
                  <td className="kern-table__cell fm-nur-breit" />
                  <td className="kern-table__cell fm-nur-breit" />
                  <td className="kern-table__cell" data-feld="kurswert">
                    {summe.kurswert === null ? STRICH : formatiereBetrag(summe.kurswert)}
                  </td>
                  <td className="kern-table__cell fm-nur-breit" />
                </tr>
              </tfoot>
            </table>
          </div>
        </>
      )}
    </section>
  );
}

export function Ertrag({ auswertung, seite }: { auswertung: Auswertung; seite: Seite }) {
  const [grundlage, setGrundlage] = useState<Grundlage>("angekommen");
  const angaben = { auswertung, seite, grundlage };
  return (
    <>
      <div className="fm-neben">
        <div className="fm-neben fm-neben--eng" role="group" aria-label="Ausschüttungen zeigen">
          {(Object.keys(GRUNDLAGE) as Grundlage[]).map((wert) => (
            <button
              key={wert}
              type="button"
              className="fm-filter"
              aria-pressed={wert === grundlage}
              onClick={() => setGrundlage(wert)}
            >
              {GRUNDLAGE[wert]}
            </button>
          ))}
        </div>
        <p className="fm-klein fm-leise" role="status">
          {grundlage === "angekommen"
            ? "Alle Ausschüttungen auf dieser Seite sind das, was angekommen ist: nach Gebühr und Steuer."
            : "Alle Ausschüttungen auf dieser Seite sind der Betrag vor Gebühr und Steuer."}
        </p>
      </div>
      <Ziel {...angaben} />
      <div className="fm-zweispaltig">
        <Monate {...angaben} />
        <Anteile {...angaben} />
      </div>
      <JeWertpapier {...angaben} />
    </>
  );
}
