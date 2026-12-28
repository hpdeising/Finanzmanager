// SPDX-License-Identifier: AGPL-3.0-or-later
// Ausschüttungen je Monat als Säulen, das gewählte Jahr neben dem davor (Fachkonzept Kap. 5.7, 10;
// E-82). Dieselben Zahlen stehen als Tabelle darunter, deshalb ist die Zeichnung für
// Vorleseprogramme verborgen. Zahlen entstehen hier nur für die Höhe der Säulen.
import type { Schemas } from "../../kern/api/client";
import { formatiereBetrag, formatiereZahl, istNull } from "../../kern/geld";
import type { Grundlage } from "./texte";

type Jahr = Schemas["ErtragsjahrAusgabe"];

const MONATE = [
  "Januar",
  "Februar",
  "März",
  "April",
  "Mai",
  "Juni",
  "Juli",
  "August",
  "September",
  "Oktober",
  "November",
  "Dezember",
];

/** Volle Euro über der Säule; ein kleiner Betrag soll nicht wie keiner aussehen. */
function ueberDerSaeule(genau: string, rund: string): string {
  if (istNull(genau)) return "0";
  return istNull(rund) ? "< 1" : formatiereZahl(rund);
}

export function Saeulen({
  jahr,
  vorjahr,
  grundlage,
  stichtag,
}: {
  jahr: Jahr;
  vorjahr: Jahr | undefined;
  grundlage: Grundlage;
  stichtag: string;
}) {
  const werte = [jahr, vorjahr].flatMap((j) => j?.monate.map((m) => Number(m[grundlage])) ?? []);
  const groesster = Math.max(...werte);
  const hoehe = (betrag: string | undefined) =>
    `${groesster > 0 ? (Math.max(0, Number(betrag ?? 0)) / groesster) * 100 : 0}%`;
  /** Ein Monat nach dem Stichtag ist noch nicht null, sondern offen. */
  const offen = (monat: number) =>
    `${jahr.jahr}-${String(monat + 1).padStart(2, "0")}` > stichtag.slice(0, 7);
  return (
    <>
      <div className="fm-legendenzeile">
        {vorjahr && (
          <span>
            <span className="fm-saeulen__farbe fm-saeulen__farbe--vorjahr" />
            {vorjahr.jahr}: {formatiereBetrag(vorjahr.summe[grundlage])}
          </span>
        )}
        <span>
          <span className="fm-saeulen__farbe" />
          {jahr.jahr}: {formatiereBetrag(jahr.summe[grundlage])}
        </span>
      </div>
      <div className="fm-saeulen" aria-hidden="true">
        {MONATE.map((name, i) => (
          <div key={name} className="fm-saeulen__monat">
            <span className="fm-saeulen__zahl">
              {!offen(i) &&
                ueberDerSaeule(jahr.monate[i]![grundlage], jahr.monate_rund[i]![grundlage])}
            </span>
            <span className="fm-saeulen__paar">
              {vorjahr && (
                <span
                  className="fm-saeulen__saeule fm-saeulen__saeule--vorjahr"
                  style={{ height: hoehe(vorjahr.monate[i]?.[grundlage]) }}
                />
              )}
              <span
                className="fm-saeulen__saeule"
                style={{ height: hoehe(jahr.monate[i]?.[grundlage]) }}
              />
            </span>
            <span className="fm-saeulen__name">{name.slice(0, 3)}</span>
          </div>
        ))}
      </div>
      <p className="fm-klein fm-leise">
        Zahlen über den Säulen: {jahr.jahr} in vollen Euro. Genau steht es in der Tabelle.
      </p>
      <details className="fm-aufklapper">
        <summary>Als Tabelle</summary>
        <table className="kern-table kern-table--small">
          <caption className="kern-sr-only">Ausschüttungen je Monat</caption>
          <thead className="kern-table__head">
            <tr className="kern-table__row">
              <th scope="col" className="kern-table__header">
                Monat
              </th>
              {vorjahr && (
                <th scope="col" className="kern-table__header kern-table__header--numeric">
                  {vorjahr.jahr}
                </th>
              )}
              <th scope="col" className="kern-table__header kern-table__header--numeric">
                {jahr.jahr}
              </th>
            </tr>
          </thead>
          <tbody className="kern-table__body">
            {MONATE.map((name, i) => (
              <tr key={name} className="kern-table__row">
                <th scope="row" className="kern-table__header">
                  {name}
                </th>
                {vorjahr && (
                  <td className="kern-table__cell kern-table__cell--numeric">
                    {formatiereBetrag(vorjahr.monate[i]![grundlage])}
                  </td>
                )}
                <td className="kern-table__cell kern-table__cell--numeric">
                  {offen(i) ? "–" : formatiereBetrag(jahr.monate[i]![grundlage])}
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      </details>
    </>
  );
}
