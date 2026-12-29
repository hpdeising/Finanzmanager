// SPDX-License-Identifier: AGPL-3.0-or-later
// Liste der eigenen Depots mit ihrem Kurswert (Fachkonzept E-71), darüber der Verlauf aller
// zusammen (E-83). Ein Depot sieht nur, wer es anlegt.
import { ChartLine } from "lucide-react";
import { useCallback, useEffect, useState } from "react";

import { api, fehlertext } from "../../kern/api/client";
import { formatiereDatum } from "../../kern/datum";
import { Dialogknopf } from "../../kern/Dialogknopf";
import { formatiereBetrag } from "../../kern/geld";
import { Meldung } from "../../kern/Meldung";
import { Kursstatus } from "./abruf";
import { Depotverlauf } from "./Depotverlauf";
import { DepotFormular } from "./formulare";
import { Depotkopf } from "./Kopf";
import { NICHT_LESBAR, type DepotKurz } from "./texte";

function Zeile({ d }: { d: DepotKurz }) {
  const wert =
    d.wertpapiere === 0
      ? "Kein Bestand"
      : d.ohne_kurs === d.wertpapiere
        ? "Kein Kurs"
        : formatiereBetrag(d.kurswert);
  return (
    <li className="fm-stapel-eng">
      <div className="fm-neben fm-zwischen">
        <a className="kern-link fm-fett fm-umbruch" href={`#/depot/${d.id}`}>
          {d.name ?? NICHT_LESBAR}
        </a>
        <span className="fm-fett fm-betrag">{wert}</span>
      </div>
      <p className="fm-klein fm-leise fm-umbruch">
        {[
          d.bank,
          d.wertpapiere > 0 &&
            (d.wertpapiere === 1 ? "1 Wertpapier" : `${d.wertpapiere} Wertpapiere`),
          d.ohne_kurs > 0 && d.ohne_kurs < d.wertpapiere && `${d.ohne_kurs} davon ohne Kurs`,
          d.geschlossen_am && `Geschlossen am ${formatiereDatum(d.geschlossen_am)}`,
        ]
          .filter(Boolean)
          .join(" · ")}
      </p>
    </li>
  );
}

export function Depots() {
  const [liste, setListe] = useState<DepotKurz[] | null>(null);
  const [fehler, setFehler] = useState<string | null>(null);
  const [statusSteht, setStatusSteht] = useState(false);
  const lade = useCallback(() => {
    void api.GET("/api/depot/depots").then(({ data, error }) => {
      if (data) {
        setListe(data);
        setFehler(null);
      } else {
        setFehler(fehlertext(error));
      }
    });
  }, []);
  useEffect(lade, [lade]);
  return (
    <article className="kern-stack fm-reiterinhalt">
      <Depotkopf aktiv="#/depot" />
      {fehler && <Meldung art="danger">{fehler}</Meldung>}
      <Kursstatus geaendert={lade} bereit={() => setStatusSteht(true)} />
      {liste === null || !statusSteht ? (
        !fehler && <p className="kern-body">Lädt …</p>
      ) : (
        <>
          {/* Erst nach der Liste: Der Server beantwortet die Anfragen einer Sitzung nacheinander,
              und die Liste soll nicht auf die Rechnung warten. Jede neue Liste lädt ihn neu. */}
          {liste.some((d) => d.hat_vorgang) && <Depotverlauf stand={liste} />}
          <p className="kern-body">
            {liste.length === 0
              ? "Noch kein Depot. Lege zuerst eines an und erfasse dann Käufe oder lies sie aus einer CSV- oder Excel-Datei ein."
              : "Deine Depots mit dem Wert zum jeweils letzten Kurs. Nur du siehst sie."}
          </p>
          <div className="fm-aktionsleiste">
            <Dialogknopf text="Depot anlegen" Symbol={ChartLine} haupt>
              {(schliessen) => (
                <DepotFormular
                  depot={null}
                  fertig={() => {
                    schliessen();
                    lade();
                  }}
                />
              )}
            </Dialogknopf>
          </div>
          {liste.length > 0 && (
            <section aria-label="Depots">
              <ul className="fm-eintraege">
                {liste.map((d) => (
                  <Zeile key={d.id} d={d} />
                ))}
              </ul>
            </section>
          )}
        </>
      )}
    </article>
  );
}
