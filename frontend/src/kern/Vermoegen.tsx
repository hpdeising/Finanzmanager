// SPDX-License-Identifier: AGPL-3.0-or-later
// Widget „Vermögen und Schulden“ (Fachkonzept Kap. 10, E-72): eine Zeile je Modul, in normaler
// Schriftgröße, ohne Summe, ohne große Kennzahl und ohne Warnfarbe. Der Kern kennt die Module
// nicht; Name, Betrag und Hinweis kommen vom Server. Der Import dieser Datei registriert das
// Widget beim Kern.
import { useEffect, useState } from "react";

import { api, fehlertext, type Schemas } from "./api/client";
import { Tabellentitel, WidgetLaedt, WidgetSatz } from "./dashboard/bausteine";
import { registriereWidget } from "./dashboard/register";
import { formatiereDatum } from "./datum";
import { formatiereBetrag } from "./geld";
import { Meldung } from "./Meldung";

export function VermoegenWidget() {
  const [daten, setDaten] = useState<Schemas["VermoegenAusgabe"] | null>(null);
  const [fehler, setFehler] = useState<string | null>(null);
  useEffect(() => {
    void api.GET("/api/vermoegen").then(({ data, error }) => {
      if (error || !data) {
        setFehler(fehlertext(error));
      } else {
        setDaten(data);
      }
    });
  }, []);
  if (fehler) return <Meldung art="danger">{fehler}</Meldung>;
  if (daten === null) return <WidgetLaedt />;
  if (daten.zeilen.length === 0) {
    return <WidgetSatz>Noch nichts erfasst. Lege zuerst ein Konto oder eine Akte an.</WidgetSatz>;
  }
  return (
    <div className="kern-table-responsive">
      <table className="kern-table">
        <Tabellentitel erklaerung={`Stand ${formatiereDatum(daten.stichtag)}, Schulden mit Minus`} />
        <tbody className="kern-table__body">
          {daten.zeilen.map((zeile) => (
            <tr key={zeile.kennung}>
              <th scope="row" className="kern-table__cell">
                {zeile.name}
                {zeile.hinweis && <div className="fm-nebenangabe">{zeile.hinweis}</div>}
              </th>
              <td className="kern-table__cell kern-table__cell--numeric">
                {formatiereBetrag(zeile.betrag)}
              </td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}

registriereWidget("kern.vermoegen", VermoegenWidget);
