// SPDX-License-Identifier: AGPL-3.0-or-later
// „Vermögen in deinen Depots“ auf der Seite „Depot“ (Fachkonzept Kap. 5.7, E-83): Kurswert aller
// eigenen Depots über die Zeit, im Vergleich zum Einstand. Gerechnet wird im Backend. Der Platz
// steht fest, bevor die Zahlen da sind; darunter verschiebt sich nichts.
import { useEffect, useRef, useState, type ReactNode } from "react";

import { api, fehlertext, type Schemas } from "../../kern/api/client";
import { formatiereDatum } from "../../kern/datum";
import { formatiereBetrag } from "../../kern/geld";
import { Meldung } from "../../kern/Meldung";
import { Fehlende, ganz, luecke } from "./Fehlende";
import { gewinnbetrag, gewinnfarbe, gewinnprozent } from "./texte";
import { Verlaufsbild, type Punkt } from "./Verlaufsbild";

type Verlauf = Schemas["DepotverlaufAusgabe"];
type Linie = Schemas["VerlaufslinieAusgabe"];
type Zeitraum = Linie["zeitraum"];
type Werte = Schemas["VerlaufswerteAusgabe"];

const ZEITRAEUME: [Zeitraum, string][] = [
  ["halbjahr", "6 Monate"],
  ["jahr", "1 Jahr"],
  ["gesamt", "Gesamt"],
];
const STRICH = "–";
const FEHLT = "Kurs fehlt";
/** Hält den Platz einer Zeile, deren Inhalt noch kommt. */
const PLATZ = "\u00a0";

const papiere = (anzahl: number) => (anzahl === 1 ? "1 Wertpapier" : `${anzahl} Wertpapiere`);
const betrag = (text: string | null) => (text === null ? STRICH : formatiereBetrag(text));

/** "+100,00 € (+10,0 %) nicht realisierter Gewinn" */
function Gewinn({ werte: { gewinn, gewinn_prozent: prozent, kurswert } }: { werte: Werte }) {
  if (kurswert === null) return <>{PLATZ}</>;
  if (gewinn === null) return <>Einstand unbekannt</>;
  return (
    <>
      <span className={`fm-fett ${gewinnfarbe(gewinn) ?? ""}`}>
        {gewinnbetrag(gewinn)}
        {prozent && ` (${gewinnprozent(prozent)})`}
      </span>{" "}
      nicht realisierter {gewinn.startsWith("-") ? "Verlust" : "Gewinn"}
    </>
  );
}

function Kopf({
  verlauf,
  punkt,
  laedt,
}: {
  verlauf: Verlauf | null;
  punkt: Punkt | null;
  laedt: boolean;
}) {
  const werte: Werte | undefined = punkt ?? verlauf?.summe;
  return (
    <div className="fm-depotverlauf__kopf">
      <p className="fm-leise">
        Kurswert {punkt === null ? "heute" : `am ${formatiereDatum(punkt.tag)}`}
      </p>
      <p className="fm-kennzahl">
        {werte === undefined
          ? laedt
            ? PLATZ
            : STRICH
          : werte.kurswert === null
            ? punkt === null
              ? "Kein Kurs"
              : FEHLT
            : formatiereBetrag(werte.kurswert)}
      </p>
      <p>{werte ? <Gewinn werte={werte} /> : laedt ? "Lädt …" : PLATZ}</p>
      <ul className="fm-depotverlauf__legende">
        <li>
          <span className="fm-depotverlauf__muster" />
          Kurswert: <span className="fm-zahl">{werte ? betrag(werte.kurswert) : STRICH}</span>
        </li>
        <li>
          <span className="fm-depotverlauf__muster fm-depotverlauf__muster--einstand" />
          Einstand: <span className="fm-zahl">{werte ? betrag(werte.einstand) : STRICH}</span>
        </li>
      </ul>
    </div>
  );
}

/** Was im Verlauf oder im Kurswert heute fehlt oder anders zählt. */
function Hinweise({
  verlauf,
  linie,
  ...umschalten
}: {
  verlauf: Verlauf;
  linie: Linie;
  vorher: () => void;
  nachher: (offen: boolean) => void;
}) {
  const { luecken, ohne_kurs: ohneKurs, ohne_einstand: ohneEinstand, nachladbar } = linie;
  const saetze: [string, ReactNode][] = [];
  if (luecken.length > 0) {
    saetze.push([
      "luecken",
      <Fehlende
        satz={`Für ${papiere(luecken.length)} fehlen Kurse. An diesen Stellen ist die Linie unterbrochen.`}
        eintraege={luecken.map(luecke)}
        {...umschalten}
      />,
    ]);
  }
  if (ohneKurs.length > 0) {
    const eines = ohneKurs.length === 1;
    saetze.push([
      "ohne",
      <Fehlende
        satz={`${papiere(ohneKurs.length)} ${eines ? "hat" : "haben"} in diesem Zeitraum keinen Kurs und ${eines ? "fehlt" : "fehlen"} in beiden Linien.`}
        eintraege={ohneKurs.map(ganz)}
        {...umschalten}
      />,
    ]);
  }
  if (nachladbar) {
    saetze.push([
      "nachladen",
      <>
        Unter{" "}
        <a className="kern-link" href="#/depot/kursabruf">
          Kursabruf
        </a>{" "}
        kannst du ältere Kurse nachladen.
      </>,
    ]);
  }
  if (verlauf.ohne_kurs.length > 0) {
    const eines = verlauf.ohne_kurs.length === 1;
    saetze.push([
      "heute",
      <Fehlende
        satz={`Im Kurswert heute ${eines ? "fehlt" : "fehlen"} ${papiere(verlauf.ohne_kurs.length)}, weil ${eines ? "es keinen Kurs hat" : "sie keinen Kurs haben"}.`}
        eintraege={verlauf.ohne_kurs.map((papier) => ({ papier }))}
        {...umschalten}
      />,
    ]);
  }
  if (verlauf.alter_kurs > 0) {
    saetze.push([
      "alt",
      `Im Kurswert heute steckt für ${papiere(verlauf.alter_kurs)} ein Kurs, der älter als 31 Tage ist. Im Verlauf zählt er nicht.`,
    ]);
  }
  if (ohneEinstand > 0) {
    saetze.push([
      "einstand",
      `Für ${papiere(ohneEinstand)} ist der Einstand nicht vollständig bekannt. Der Kurswert zählt mit, im Gewinn fehlen diese Stücke.`,
    ]);
  } else {
    saetze.unshift(["abstand", "Der Abstand der Linien ist dein nicht realisierter Gewinn oder Verlust."]);
  }
  return (
    <ul className="fm-depotverlauf__hinweise fm-klein fm-leise">
      {saetze.map(([schluessel, satz]) => (
        <li key={schluessel}>{satz}</li>
      ))}
    </ul>
  );
}

const SPALTEN = ["Tag", "Kurswert", "Einstand", "Unterschied"] as const;

/** Dieselben Zahlen wie im Diagramm, der jüngste Tag zuerst. */
function Tabelle({ linie }: { linie: Linie | undefined }) {
  return (
    <details className="fm-aufklapper">
      <summary>Als Tabelle</summary>
      <table className="kern-table kern-table--small">
        <caption className="kern-sr-only">Kurswert und Einstand aller Depots</caption>
        <thead className="kern-table__head">
          <tr className="kern-table__row">
            {SPALTEN.map((spalte, i) => (
              <th
                key={spalte}
                scope="col"
                className={`kern-table__header${i > 0 ? " kern-table__header--numeric" : ""}`}
              >
                {spalte}
              </th>
            ))}
          </tr>
        </thead>
        <tbody className="kern-table__body">
          {[...(linie?.punkte ?? [])].reverse().map((p) => (
            <tr key={p.tag} className="kern-table__row">
              <th scope="row" className="kern-table__header">
                {formatiereDatum(p.tag)}
              </th>
              {[
                p.kurswert === null ? FEHLT : formatiereBetrag(p.kurswert),
                betrag(p.einstand),
                p.gewinn === null ? STRICH : gewinnbetrag(p.gewinn),
              ].map((wert, i) => (
                <td
                  key={SPALTEN[i + 1]}
                  data-spalte={SPALTEN[i + 1]}
                  className="kern-table__cell kern-table__cell--numeric"
                >
                  {wert}
                </td>
              ))}
            </tr>
          ))}
        </tbody>
      </table>
    </details>
  );
}

const punkttext = (p: Punkt) =>
  p.kurswert === null
    ? `${formatiereDatum(p.tag)}: ${FEHLT}`
    : `${formatiereDatum(p.tag)}: Kurswert ${formatiereBetrag(p.kurswert)}, ${
        p.einstand === null || p.gewinn === null
          ? "Einstand unbekannt"
          : `Einstand ${formatiereBetrag(p.einstand)}, Unterschied ${gewinnbetrag(p.gewinn)}`
      }`;

/** Ändert sich `stand`, lädt der Verlauf neu; bis die neuen Zahlen da sind, bleiben die alten. */
export function Depotverlauf({ stand }: { stand: unknown }) {
  const [verlauf, setVerlauf] = useState<Verlauf | null>(null);
  const [fehler, setFehler] = useState<string | null>(null);
  const [zeitraum, setZeitraum] = useState<Zeitraum>("jahr");
  const [gewaehlt, setGewaehlt] = useState<number | null>(null);
  // Klappt ein Hinweis auf, wächst die Karte. Das Diagramm behält seine Höhe.
  const diagramm = useRef<HTMLDivElement>(null);
  const [hoehe, setHoehe] = useState<number | null>(null);
  useEffect(() => {
    let aktuell = true;
    void api
      .GET("/api/depot/verlauf")
      .catch(() => ({ data: undefined, error: undefined }))
      .then(({ data, error }) => {
        if (!aktuell) return;
        setVerlauf(data ?? null);
        setFehler(data ? null : fehlertext(error));
        setGewaehlt(null);
      });
    return () => {
      aktuell = false;
    };
  }, [stand]);
  // Der letzte geltende Vorgang ist seit der Liste der Depots weggefallen.
  if (verlauf?.linien.length === 0) return null;
  const linie = verlauf?.linien.find((l) => l.zeitraum === zeitraum);
  const letzter = (linie?.punkte.length ?? 0) - 1;
  // Der letzte Punkt ist heute; dann gelten im Kopf die Zahlen aus den Depots.
  const punkt = gewaehlt === null || gewaehlt === letzter ? null : (linie?.punkte[gewaehlt] ?? null);
  return (
    <section className="fm-depotverlauf" aria-labelledby="depotverlauf">
      <h2 className="kern-heading-medium" id="depotverlauf">
        Vermögen in deinen Depots
      </h2>
      <div className="fm-depotverlauf__oben">
        <Kopf verlauf={verlauf} punkt={punkt} laedt={fehler === null} />
        <div className="fm-depotverlauf__wahl" role="group" aria-label="Zeitraum">
          {ZEITRAEUME.map(([wert, name]) => (
            <button
              key={wert}
              type="button"
              className="fm-filter"
              aria-pressed={zeitraum === wert}
              onClick={() => {
                setZeitraum(wert);
                setGewaehlt(null);
                setHoehe(null);
              }}
            >
              {name}
            </button>
          ))}
        </div>
      </div>
      <div className="fm-depotverlauf__bild">
        {fehler && <Meldung art="danger">{fehler}</Meldung>}
        {verlauf && linie && (
          <>
            <div
              ref={diagramm}
              className="fm-depotverlauf__diagramm"
              style={hoehe === null ? undefined : { minHeight: hoehe }}
            >
              <Verlaufsbild
                punkte={linie.punkte}
                abNull={zeitraum === "gesamt"}
                gewaehlt={gewaehlt}
                waehle={setGewaehlt}
                text={punkttext(linie.punkte[gewaehlt ?? letzter]!)}
              />
            </div>
            <Hinweise
              key={zeitraum}
              verlauf={verlauf}
              linie={linie}
              vorher={() => setHoehe((h) => h ?? diagramm.current!.offsetHeight)}
              nachher={(offen) => {
                const nochOffen = diagramm.current?.parentElement?.querySelector("details[open]");
                if (!offen && !nochOffen) setHoehe(null);
              }}
            />
          </>
        )}
      </div>
      <Tabelle linie={linie} />
    </section>
  );
}
