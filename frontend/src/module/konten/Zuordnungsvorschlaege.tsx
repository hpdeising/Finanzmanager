// SPDX-License-Identifier: AGPL-3.0-or-later
// Umsätze mit einem eindeutigen Vorschlag: Zahlung auf eine Akte oder Umbuchung (Fachkonzept E-72).
import { useCallback, useEffect, useState } from "react";

import { api, fehlertext, type Schemas } from "../../kern/api/client";
import { formatiereDatum } from "../../kern/datum";
import { formatiereBetrag } from "../../kern/geld";
import { Meldung } from "../../kern/Meldung";
import { Kontenkopf } from "./Kontenkopf";
import { kontoname, umsatztitel } from "./texte";
import { useKonten } from "./useKonten";
import { Vorschlagsliste } from "./Zuordnung";

export function Zuordnungsvorschlaege() {
  const { konten } = useKonten();
  const [offene, setOffene] = useState<Schemas["OffenerVorschlag"][] | null>(null);
  const [fehler, setFehler] = useState<string | null>(null);
  const lade = useCallback(() => {
    void api.GET("/api/konten/vorschlaege").then(({ data, error }) => {
      if (data) setOffene(data);
      else setFehler(fehlertext(error));
    });
  }, []);
  useEffect(lade, [lade]);
  return (
    <article className="kern-stack fm-reiterinhalt">
      <Kontenkopf aktiv="#/konten/zuordnen" />
      {fehler && <Meldung art="danger">{fehler}</Meldung>}
      <p className="kern-body">
        Hier stehen Umsätze, die zu einer Zahlung auf eine Akte oder zu einem anderen eigenen Konto
        passen. Nichts wird ohne dich übernommen. Alles andere ordnest du an den{" "}
        <a className="kern-link" href="#/konten/umsaetze">
          Umsätzen
        </a>{" "}
        zu.
      </p>
      {offene === null ? (
        !fehler && <p className="kern-body">Lädt …</p>
      ) : offene.length === 0 ? (
        <p className="kern-body" role="status">
          Gerade gibt es keine Vorschläge.
        </p>
      ) : (
        <section aria-labelledby="vorschlaege">
          <h2 className="kern-heading-medium" id="vorschlaege">
            {offene.length === 1 ? "1 Vorschlag" : `${offene.length} Vorschläge`}
          </h2>
          <ul className="fm-eintraege">
            {offene.map(({ umsatz: u, zahlungen, umbuchungen }) => (
              <li className="fm-stapel-eng" key={u.id}>
                <div className="fm-umsatz">
                  <div className="fm-stapel-eng">
                    <h3 className="fm-fett fm-kurz-1 fm-eintragstitel">{umsatztitel(u)}</h3>
                    <p className="fm-klein fm-leise fm-umbruch">
                      {formatiereDatum(u.buchungstag)} ·{" "}
                      {kontoname(konten?.find((k) => k.id === u.bankkonto_id))}
                      {u.verwendungszweck && ` · ${u.verwendungszweck}`}
                    </p>
                  </div>
                  <p className="fm-betrag fm-fett">{formatiereBetrag(u.betrag)}</p>
                </div>
                <Vorschlagsliste
                  umsatz={u}
                  konten={konten ?? []}
                  zahlungen={zahlungen}
                  umbuchungen={umbuchungen}
                  fertig={lade}
                />
              </li>
            ))}
          </ul>
        </section>
      )}
    </article>
  );
}
