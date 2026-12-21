// SPDX-License-Identifier: AGPL-3.0-or-later
// Dashboard (Fachkonzept Kap. 10): zeigt die beim Kern angemeldeten Widgets in ihrer
// Reihenfolge. Jedes Widget fragt seine Daten selbst ab und zeigt sie als Tabelle.
import { useEffect, useState } from "react";

import { api, fehlertext, type Schemas } from "../api/client";
import { Meldung } from "../Meldung";
import { widgetKomponente } from "./register";

export function Dashboard() {
  const [widgets, setWidgets] = useState<Schemas["WidgetAusgabe"][] | null>(null);
  const [fehler, setFehler] = useState<string | null>(null);

  useEffect(() => {
    void api.GET("/api/dashboard").then(({ data, error }) => {
      if (error) {
        setFehler(fehlertext(error));
      } else {
        setWidgets(data);
      }
    });
  }, []);

  return (
    <section className="kern-stack">
      <h1 className="kern-heading-large">Übersicht</h1>
      {fehler && <Meldung art="danger">{fehler}</Meldung>}
      {widgets === null && !fehler && <p className="kern-body">Lädt …</p>}
      <div className="fm-widgets">
        {widgets?.map((widget) => {
          const Komponente = widgetKomponente(widget.kennung);
          const id = `widget-${widget.kennung.replace(".", "-")}`;
          return (
            // Ob ein Widget breit ist, meldet das Modul an; der Rahmen kennt kein Modul.
            <section
              key={widget.kennung}
              className={widget.breit ? "kern-stack fm-widget fm-breit" : "kern-stack fm-widget"}
              aria-labelledby={id}
            >
              <h2 className="kern-heading-medium" id={id}>
                {widget.titel}
              </h2>
              {Komponente ? (
                <Komponente titel={widget.titel} pfad={widget.pfad} />
              ) : (
                <p className="kern-body">Für dieses Widget fehlt die Anzeige.</p>
              )}
            </section>
          );
        })}
      </div>
    </section>
  );
}
