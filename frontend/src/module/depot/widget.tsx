// SPDX-License-Identifier: AGPL-3.0-or-later
// Widget „Vermögen in deinen Depots“ der Übersicht (Fachkonzept Kap. 5.7, 10, E-83): Kurswert
// aller eigenen Depots über die Zeit, im Vergleich zum Einstand. Gerechnet wird im Backend.
// Zuerst kommen die Namen der Depots; damit steht der Platz fest. Danach hält das Widget nichts
// mehr auf, und beim Eintreffen der Zahlen verschiebt sich nichts. Der Import dieser Datei
// registriert das Widget beim Kern.
import { useEffect, useState, type ReactNode } from "react";

import { api, fehlertext, type Schemas } from "../../kern/api/client";
import { WidgetLaedt, WidgetSatz } from "../../kern/dashboard/bausteine";
import { registriereWidget } from "../../kern/dashboard/register";
import { formatiereDatum } from "../../kern/datum";
import { formatiereBetrag } from "../../kern/geld";
import { Meldung } from "../../kern/Meldung";
import { gewinnbetrag, gewinnfarbe, gewinnprozent, NICHT_LESBAR } from "./texte";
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

function Kopf({ verlauf, punkt }: { verlauf: Verlauf | null; punkt: Punkt | null }) {
  const werte: Werte | undefined = punkt ?? verlauf?.summe;
  return (
    <div className="fm-depotverlauf__kopf">
      <p className="fm-leise">
        Kurswert {punkt === null ? "heute" : `am ${formatiereDatum(punkt.tag)}`}
      </p>
      <p className="fm-kennzahl">
        {werte === undefined
          ? PLATZ
          : werte.kurswert === null
            ? punkt === null
              ? "Kein Kurs"
              : FEHLT
            : formatiereBetrag(werte.kurswert)}
      </p>
      <p>{werte === undefined ? "Lädt …" : <Gewinn werte={werte} />}</p>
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
function Hinweise({ verlauf, linie }: { verlauf: Verlauf; linie: Linie }) {
  const { luecken, ohne_kurs: ohneKurs, ohne_einstand: ohneEinstand, nachladbar } = linie;
  const saetze: [string, ReactNode][] = [];
  if (luecken > 0) {
    saetze.push([
      "luecken",
      `Für ${papiere(luecken)} fehlen Kurse. An diesen Stellen ist die Linie unterbrochen.`,
    ]);
  }
  if (ohneKurs > 0) {
    saetze.push([
      "ohne",
      `${papiere(ohneKurs)} ${ohneKurs === 1 ? "hat" : "haben"} in diesem Zeitraum keinen Kurs und ${ohneKurs === 1 ? "fehlt" : "fehlen"} in beiden Linien.`,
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
  if (verlauf.ohne_kurs > 0) {
    saetze.push([
      "heute",
      `Im Kurswert heute ${verlauf.ohne_kurs === 1 ? "fehlt" : "fehlen"} ${papiere(verlauf.ohne_kurs)}, weil ${verlauf.ohne_kurs === 1 ? "es keinen Kurs hat" : "sie keinen Kurs haben"}.`,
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

export function Depotverlauf() {
  const [depots, setDepots] = useState<Schemas["DepotnameAusgabe"][] | null>(null);
  const [verlauf, setVerlauf] = useState<Verlauf | null>(null);
  const [fehler, setFehler] = useState<string | null>(null);
  const [zeitraum, setZeitraum] = useState<Zeitraum>("jahr");
  const [gewaehlt, setGewaehlt] = useState<number | null>(null);
  useEffect(() => {
    void api.GET("/api/depot/dashboard/depots").then(({ data, error }) => {
      if (error || !data) setFehler(fehlertext(error));
      else setDepots(data);
    });
    void api.GET("/api/depot/dashboard/verlauf").then(({ data, error }) => {
      if (error || !data) setFehler(fehlertext(error));
      else setVerlauf(data);
    });
  }, []);
  if (depots === null) {
    return fehler ? <Meldung art="danger">{fehler}</Meldung> : <WidgetLaedt />;
  }
  if (verlauf?.linien.length === 0) return <WidgetSatz>Noch kein Vorgang erfasst.</WidgetSatz>;
  const linie = verlauf?.linien.find((l) => l.zeitraum === zeitraum);
  const letzter = (linie?.punkte.length ?? 0) - 1;
  // Der letzte Punkt ist heute; dann gelten im Kopf die Zahlen aus den Depots.
  const punkt = gewaehlt === null || gewaehlt === letzter ? null : (linie?.punkte[gewaehlt] ?? null);
  const kurswert = new Map(verlauf?.je_depot.map((d) => [d.id, d.kurswert]));
  return (
    <div className="fm-depotverlauf">
      <div className="fm-depotverlauf__oben">
        <Kopf verlauf={verlauf} punkt={punkt} />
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
            <Verlaufsbild
              punkte={linie.punkte}
              abNull={zeitraum === "gesamt"}
              gewaehlt={gewaehlt}
              waehle={setGewaehlt}
              text={punkttext(linie.punkte[gewaehlt ?? letzter]!)}
            />
            <Hinweise verlauf={verlauf} linie={linie} />
          </>
        )}
      </div>
      {depots.length > 0 && (
        <ul className="fm-depotverlauf__depots" aria-label="Kurswert heute je Depot">
          {depots.map((d) => {
            const wert = kurswert.get(d.id);
            return (
              <li key={d.id}>
                <a className="kern-link fm-umbruch" href={`#/depot/${d.id}`}>
                  {d.name ?? NICHT_LESBAR}
                </a>
                <span className="fm-zahl">
                  {wert === undefined ? PLATZ : wert === null ? "Kein Kurs" : formatiereBetrag(wert)}
                </span>
              </li>
            );
          })}
        </ul>
      )}
      <Tabelle linie={linie} />
    </div>
  );
}

registriereWidget("depot.verlauf", Depotverlauf);
