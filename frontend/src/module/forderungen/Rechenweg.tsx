// SPDX-License-Identifier: AGPL-3.0-or-later
// Rechenweg einer eigenen Forderung: Zinsen je Zeitraum, Anrechnung der Zahlungen und Verjährung
// mit dem frühesten Ende der zulässigen Annahmen (Fachkonzept Kap. 5.2, 5.5, E-70).
import type { ReactNode } from "react";

import { formatiereDatum } from "../../kern/datum";
import { formatiereBetrag } from "../../kern/geld";
import { Meldung } from "../../kern/Meldung";
import { ERLEDIGUNG, FEHLT, prozent, type Forderung } from "./texte";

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
    <div className="kern-table-responsive" tabIndex={0} role="group" aria-label={titel}>
      <table className="kern-table">
        <caption className="kern-sr-only">{titel}</caption>
        <thead className="kern-table__header">
          <tr>
            {kopf.map((k) => (
              <th key={k} scope="col">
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

function Zelle({ children }: { children: ReactNode }) {
  return <td className="kern-table__cell">{children}</td>;
}

export function Rechenweg({ daten }: { daten: Forderung }) {
  const b = daten.berechnung;
  const tag = daten.stichtag;
  return (
    <>
      <section aria-labelledby="r-zinsen" className="kern-stack">
        <h2 className="kern-heading-medium" id="r-zinsen">
          Zinsen bis {formatiereDatum(tag)}
        </h2>
        {!b || b.abschnitte.length === 0 ? (
          <p className="kern-body">
            Keine Zinsen. Sie entstehen erst, wenn du an einem Teil eine Zinsregel einträgst.
          </p>
        ) : (
          <Tabelle
            titel="Zinsen je Zeitraum"
            kopf={["Teil", "Zeitraum", "Tage", "Satz", "Auf", "Zinsen"]}
          >
            {b.abschnitte.map((a) => (
              <tr key={`${a.bestandteil}-${a.von}`}>
                <Zelle>{a.bestandteil}</Zelle>
                <Zelle>
                  {formatiereDatum(a.von)} bis {formatiereDatum(a.bis)}
                </Zelle>
                <Zelle>
                  {a.tage} von {a.tagesbasis}
                </Zelle>
                <Zelle>{prozent(a.satz)}</Zelle>
                <Zelle>{formatiereBetrag(a.basis)}</Zelle>
                <Zelle>{formatiereBetrag(a.zins)}</Zelle>
              </tr>
            ))}
          </Tabelle>
        )}
      </section>

      <section aria-labelledby="r-anrechnung" className="kern-stack">
        <h2 className="kern-heading-medium" id="r-anrechnung">
          Worauf Zahlungen angerechnet sind
        </h2>
        {!b || b.anrechnungen.length === 0 ? (
          <p className="kern-body">Bis zu diesem Tag gibt es keine Zahlung und keinen Verzicht.</p>
        ) : (
          <Tabelle titel="Anrechnung" kopf={["Tag", "Was", "Auf", "Betrag", "Danach offen"]}>
            {b.anrechnungen.map((z, i) => (
              <tr key={i}>
                <Zelle>{formatiereDatum(z.datum)}</Zelle>
                <Zelle>{z.verzicht ? "Verzicht" : "Zahlung"}</Zelle>
                <Zelle>
                  {z.bestandteil === null
                    ? "Zu viel gezahlt"
                    : z.gruppe === "zinsen"
                      ? `Zinsen auf ${z.bestandteil}`
                      : z.bestandteil}
                </Zelle>
                <Zelle>{formatiereBetrag(z.betrag)}</Zelle>
                <Zelle>{z.offen_danach === null ? "–" : formatiereBetrag(z.offen_danach)}</Zelle>
              </tr>
            ))}
          </Tabelle>
        )}
      </section>

      <section aria-labelledby="r-verjaehrung" className="kern-stack">
        <h2 className="kern-heading-medium" id="r-verjaehrung">
          Verjährung
        </h2>
        <Meldung art="info">{daten.verjaehrung_hinweis}</Meldung>
        <p className="kern-body">
          Ist etwas ungeklärt, zeigt das Programm das frühere Ende und sagt, warum.
        </p>
        {!daten.verjaehrung || daten.verjaehrung.length === 0 ? (
          <p className="kern-body">Dazu ist nichts berechnet.</p>
        ) : (
          <ul className="fm-eintraege">
            {daten.verjaehrung.map((v) => (
              <li key={v.gegenstand} className="fm-stapel-eng">
                <div className="fm-neben fm-zwischen">
                  <span className="fm-fett fm-umbruch">{v.gegenstand}</span>
                  {v.erledigung && <span className="fm-fett">{ERLEDIGUNG[v.erledigung]}</span>}
                  {v.ende && (
                    <span className="fm-fett">
                      {v.ende < tag ? "Abgelaufen am" : "Läuft ab am"} {formatiereDatum(v.ende)}
                    </span>
                  )}
                </div>
                {!v.erledigung && (
                  <p className="fm-klein fm-leise fm-umbruch">
                    {[
                      v.norm,
                      v.beginn && `Beginn ${formatiereDatum(v.beginn)}`,
                      v.neubeginn && `Neu begonnen am ${formatiereDatum(v.neubeginn)}`,
                      v.hemmungstage > 0 && `${v.hemmungstage} Tage gehemmt`,
                    ]
                      .filter(Boolean)
                      .join(" · ")}
                  </p>
                )}
                {v.ende && v.ende >= tag && v.warnen_ab && v.warnen_ab <= tag && (
                  <p>
                    <span className="fm-etikett fm-etikett--frist">Endet bald</span>
                  </p>
                )}
                {v.fehlt && <p className="kern-body">{FEHLT[v.fehlt] ?? "Nicht berechnet."}</p>}
                {[...v.gruende, ...v.hinweise].map((text) => (
                  <p key={text} className="kern-body fm-klein">
                    {text}
                  </p>
                ))}
              </li>
            ))}
          </ul>
        )}
      </section>
    </>
  );
}
