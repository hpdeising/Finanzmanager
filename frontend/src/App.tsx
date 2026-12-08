// SPDX-License-Identifier: AGPL-3.0-or-later
// Seitenwahl über den Hash der Adresse: #/ ist die Übersicht (Dashboard), #/akten die
// Aktenliste, #/akten/<id> eine Akte, #/akten/<id>/schreiben ihre Schreiben, #/importe der Import, #/importe/<id> ein Importlauf,
// #/lizenzen die Lizenzen (auch vor der Einrichtung erreichbar). Hier, nicht im Kern, setzt sich ein Importlauf (Kern) mit der
// Zuordnung des Moduls zusammen; der Kern kennt kein Modul.
import { useCallback, useEffect, useState } from "react";

import { api } from "./kern/api/client";
import { Dashboard } from "./kern/dashboard/Dashboard";
import { Einrichtung } from "./kern/Einrichtung";
import { Importe } from "./kern/import/Importe";
import { Lauf } from "./kern/import/Lauf";
import { Lizenzen } from "./kern/Lizenzen";
import { Rahmen } from "./kern/Rahmen";
import { Akte } from "./module/verbindlichkeiten/Akte";
import { Aktenliste } from "./module/verbindlichkeiten/Aktenliste";
import { Schreiben } from "./module/verbindlichkeiten/Schreiben";
import { Zuordnung } from "./module/verbindlichkeiten/Zuordnung";
// Registriert die Dashboard-Widgets des Moduls beim Kern.
import "./module/verbindlichkeiten/widgets";

function useHash(): string {
  const [hash, setHash] = useState(window.location.hash);
  useEffect(() => {
    const neu = () => setHash(window.location.hash);
    window.addEventListener("hashchange", neu);
    return () => window.removeEventListener("hashchange", neu);
  }, []);
  return hash;
}

export function App() {
  const hash = useHash();
  const [eingerichtet, setEingerichtet] = useState<boolean | null>(null);

  const pruefe = useCallback(() => {
    void api.GET("/api/haushalt").then(({ response }) => setEingerichtet(response.ok));
  }, []);
  useEffect(pruefe, [pruefe]);

  const akte = /^#\/akten\/([0-9a-f-]{36})$/.exec(hash);
  const schreiben = /^#\/akten\/([0-9a-f-]{36})\/schreiben$/.exec(hash);
  const lauf = /^#\/importe\/([0-9a-f-]{36})$/.exec(hash);
  let seite = <Dashboard />;
  if (hash === "#/lizenzen") {
    seite = <Lizenzen />;
  } else if (eingerichtet === null) {
    seite = <p className="kern-body">Lädt …</p>;
  } else if (!eingerichtet) {
    seite = <Einrichtung fertig={pruefe} />;
  } else if (hash === "#/akten") {
    seite = <Aktenliste />;
  } else if (akte?.[1]) {
    seite = <Akte id={akte[1]} />;
  } else if (schreiben?.[1]) {
    seite = <Schreiben akteId={schreiben[1]} />;
  } else if (hash === "#/importe") {
    seite = <Importe />;
  } else if (lauf?.[1]) {
    const laufId = lauf[1];
    seite = (
      <Lauf
        id={laufId}
        zuordnung={(offen, neuLaden) => (
          <Zuordnung laufId={laufId} zeilen={offen} gebucht={neuLaden} />
        )}
      />
    );
  }
  return <Rahmen>{seite}</Rahmen>;
}
