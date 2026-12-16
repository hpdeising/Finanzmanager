// SPDX-License-Identifier: AGPL-3.0-or-later
// Liste der Akten des Haushalts mit Status und Restschuld zum heutigen Tag. Als irrtümlich
// angelegt geschlossene Akten zeigt sie nur mit dem Filter (E-46); normal geschlossene immer.
// Ruhende Akten stehen am Ende; die Reihenfolge kommt von der Schnittstelle (E-57).
import { useCallback, useEffect, useState } from "react";

import { api, fehlertext, type Schemas } from "../../kern/api/client";
import { formatiereBetrag } from "../../kern/geld";
import { Meldung } from "../../kern/Meldung";
import { NeueAkte } from "./NeueAkte";
import { STATUS } from "./texte";

export function Aktenliste() {
  const [akten, setAkten] = useState<Schemas["AktenZeile"][] | null>(null);
  const [fehler, setFehler] = useState<string | null>(null);
  const [auchIrrtuemliche, setAuchIrrtuemliche] = useState(false);

  const lade = useCallback(() => {
    void api
      .GET("/api/verbindlichkeiten/akten", {
        params: { query: auchIrrtuemliche ? { auch_irrtuemliche: true } : {} },
      })
      .then(({ data, error }) => {
        if (error) {
          setFehler(fehlertext(error));
        } else {
          setAkten(data);
        }
      });
  }, [auchIrrtuemliche]);
  useEffect(lade, [lade]);

  return (
    <section className="kern-stack">
      <h1 className="kern-heading-large">Akten</h1>
      {fehler && <Meldung art="danger">{fehler}</Meldung>}
      {akten === null && !fehler && <p className="kern-body">Lädt …</p>}
      {akten !== null && (
        <div className="kern-form-check">
          <input
            id="auch-irrtuemliche"
            type="checkbox"
            className="kern-form-check__checkbox"
            checked={auchIrrtuemliche}
            onChange={(e) => setAuchIrrtuemliche(e.target.checked)}
          />
          <label className="kern-label" htmlFor="auch-irrtuemliche">
            auch irrtümlich angelegte
          </label>
        </div>
      )}
      {akten !== null && akten.length === 0 && (
        <p className="kern-body">Noch keine Akte. Lege unten die erste an.</p>
      )}
      {akten !== null && akten.length > 0 && (
        <div className="kern-table-responsive">
          <table className="kern-table">
            <caption className="kern-title">Akten mit Status und Restschuld zum heutigen Tag</caption>
            <thead className="kern-table__header">
              <tr>
                <th scope="col">Gläubiger</th>
                <th scope="col">Aktenzeichen</th>
                <th scope="col">Status</th>
                <th scope="col" className="kern-table__header--numeric">
                  Restschuld
                </th>
              </tr>
            </thead>
            <tbody className="kern-table__body">
              {akten.map((akte) => (
                <tr key={akte.id}>
                  <td className="kern-table__cell">
                    <a className="kern-link" href={`#/akten/${akte.id}`}>
                      {akte.glaeubiger_name}
                    </a>
                  </td>
                  <td className="kern-table__cell">{akte.aktenzeichen_glaeubiger ?? "–"}</td>
                  <td className="kern-table__cell">
                    {akte.status ? STATUS[akte.status] : "nicht berechenbar"}
                    {akte.irrtuemlich && (
                      <>
                        {" "}
                        <span className="kern-badge kern-badge--info">
                          <span className="kern-label">irrtümlich angelegt</span>
                        </span>
                      </>
                    )}
                    {akte.ruhend && (
                      <>
                        {" "}
                        <span className="kern-badge kern-badge--info">
                          {/* Vorschlag für den Wortlaut, den Henry entscheidet (M9b). */}
                          <span className="kern-label">ruht</span>
                        </span>
                      </>
                    )}
                  </td>
                  <td className="kern-table__cell kern-table__cell--numeric">
                    {akte.restschuld ? formatiereBetrag(akte.restschuld) : "–"}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
      <NeueAkte angelegt={(id) => (window.location.hash = `#/akten/${id}`)} />
    </section>
  );
}
