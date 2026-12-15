// SPDX-License-Identifier: AGPL-3.0-or-later
// Personen, die eine Wiederherstellung zurückgebracht hat (Fachkonzept 11.1, E-56): Holt eine
// Sicherung eine inzwischen entfernte Person zurück, öffnet ihr Passwort wieder den
// Finanzmanager. Das Banner über allen Seiten fordert den Verwalter auf, sie auf der Seite
// „Haushalt“ erneut zu entfernen oder ausdrücklich zu behalten (Wortlaut entschieden am
// 15.12.2026). Es zeigt sich nur dem Verwalter, denn nur er erfährt es vom Server, und lässt
// sich nicht schließen; es verschwindet erst, wenn die Person erneut entfernt ist oder der
// Verwalter sie behält (Entscheidung vom 15.12.2026). Dafür fragt es die Personen
// beim Seitenwechsel und jede Minute neu ab; nach dem Behalten setzt die App es neu auf.
import { useEffect, useState } from "react";

import { api, type Schemas } from "./api/client";
import { Meldung } from "./Meldung";

type Person = Schemas["BenutzerAusgabe"];

/** Abstand zwischen zwei Abfragen, in Millisekunden. */
export const ABSTAND = 60_000;

/** Die Personen als Aufzählung: „a“, „a und b“, „a, b und c“. */
export function aufzaehlung(namen: string[]): string {
  if (namen.length < 2) {
    return namen.join("");
  }
  return `${namen.slice(0, -1).join(", ")} und ${namen[namen.length - 1]}`;
}

export function ZurueckgekehrtWarnung({ abstand = ABSTAND }: { abstand?: number }) {
  const [personen, setPersonen] = useState<Person[]>([]);

  useEffect(() => {
    let aktiv = true;
    function frage() {
      void api.GET("/api/benutzer").then(({ data }) => {
        if (aktiv) {
          setPersonen(data ?? []);
        }
      });
    }
    frage();
    const zeitgeber = setInterval(frage, abstand);
    window.addEventListener("hashchange", frage);
    return () => {
      aktiv = false;
      clearInterval(zeitgeber);
      window.removeEventListener("hashchange", frage);
    };
  }, [abstand]);

  const verwalter = personen.some((p) => p.ich && p.verwalter);
  const zurueck = personen.filter((p) => p.zurueckgekehrt).map((p) => p.anmeldename);
  if (!verwalter || zurueck.length === 0) {
    return null;
  }
  const eine = zurueck.length === 1;
  return (
    <section aria-label="Zurückgekehrte Personen" className="fm-zurueckgekehrt">
      <Meldung art="warning">
        Die Wiederherstellung hat {aufzaehlung(zurueck)} zurückgebracht, obwohl{" "}
        {eine ? "die Person" : "sie"} schon entfernt {eine ? "war" : "waren"}.{" "}
        {eine ? "Ihr Passwort öffnet" : "Ihre Passwörter öffnen"} wieder den Finanzmanager. Bitte
        entferne sie auf der Seite{" "}
        <a className="kern-link" href="#/haushalt">
          Haushalt
        </a>{" "}
        erneut oder behalte sie dort ausdrücklich.
      </Meldung>
    </section>
  );
}
