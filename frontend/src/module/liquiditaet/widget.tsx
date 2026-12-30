// SPDX-License-Identifier: AGPL-3.0-or-later
// Dashboard-Widget „Liquidität“ (Fachkonzept Kap. 10, E-61, E-69): der jüngste eigene Stand ohne
// Auswertung und ohne Notiz, darunter der niedrigste Stand der eigenen Vorschau. Der Import dieser Datei registriert die
// Komponente beim Kern.
import { useEffect, useState } from "react";

import { api, fehlertext, type Schemas } from "../../kern/api/client";
import { Tabellentitel, WidgetLaedt, WidgetSatz } from "../../kern/dashboard/bausteine";
import { registriereWidget } from "../../kern/dashboard/register";
import { formatiereDatum } from "../../kern/datum";
import { Meldung } from "../../kern/Meldung";
import { STARTBESTAND_UNKLAR } from "./texte";
import { betrag, quote } from "./werte";

export function JuengsterStand() {
  const [daten, setDaten] = useState<Schemas["StandWidget"] | null>(null);
  const [fehler, setFehler] = useState<string | null>(null);
  useEffect(() => {
    void api.GET("/api/liquiditaet/dashboard/stand").then(({ data, error }) => {
      if (error || !data) {
        setFehler(fehlertext(error));
      } else {
        setDaten(data);
      }
    });
  }, []);
  if (fehler) return <Meldung art="danger">{fehler}</Meldung>;
  if (daten === null) return <WidgetLaedt />;
  return (
    <>
      <Stand stand={daten.stand} />
      {daten.niedrigster && (
        <WidgetSatz>
          Niedrigster Stand der{" "}
          <a className="kern-link" href="#/liquiditaet">
            Vorschau
          </a>
          : {betrag(daten.niedrigster.betrag)} am {formatiereDatum(daten.niedrigster.tag)}
          {daten.startbestand_unklar && ` (${STARTBESTAND_UNKLAR})`}
        </WidgetSatz>
      )}
    </>
  );
}

function Stand({ stand }: { stand: Schemas["StandWidget"]["stand"] }) {
  if (stand === null) {
    return (
      <WidgetSatz>
        Noch kein eigener Stand.{" "}
        <a className="kern-link" href="#/liquiditaet/staende">
          Stand erfassen
        </a>
      </WidgetSatz>
    );
  }
  return (
    <>
      <div className="kern-table-responsive">
        <table className="kern-table">
          <Tabellentitel
            erklaerung={`Dein jüngster Stand, Stichtag ${formatiereDatum(stand.stichtag)}`}
          />
          <tbody className="kern-table__body">
            <tr>
              <th scope="row" className="kern-table__cell">Pfändbares Einkommen je Monat</th>
              <td className="kern-table__cell kern-table__cell--numeric">
                {betrag(stand.pfaendbares_einkommen)}
              </td>
            </tr>
            <tr>
              <th scope="row" className="kern-table__cell">Einmalsumme</th>
              <td className="kern-table__cell kern-table__cell--numeric">
                {betrag(stand.einmalsumme)}
              </td>
            </tr>
            <tr>
              <th scope="row" className="kern-table__cell">Quote Insolvenzplan</th>
              <td className="kern-table__cell kern-table__cell--numeric">
                {quote(stand.quote_insolvenzplan)}
              </td>
            </tr>
          </tbody>
        </table>
      </div>
      <a className="kern-link" href="#/liquiditaet/staende">
        Alle Stände
      </a>
    </>
  );
}

registriereWidget("liquiditaet.stand", JuengsterStand);
