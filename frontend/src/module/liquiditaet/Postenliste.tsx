// SPDX-License-Identifier: AGPL-3.0-or-later
// Regelmäßige Einnahmen und Ausgaben (Fachkonzept E-69). Nur wer sie anlegt, sieht sie.
import { Plus } from "lucide-react";
import { useCallback, useEffect, useState } from "react";

import { api, fehlertext } from "../../kern/api/client";
import { formatiereDatum } from "../../kern/datum";
import { Dialogknopf } from "../../kern/Dialogknopf";
import { formatiereBetrag } from "../../kern/geld";
import { Meldung } from "../../kern/Meldung";
import { RHYTHMUS } from "../../kern/rhythmus";
import { Liquiditaetskopf } from "./Liquiditaetskopf";
import { PostenFormular } from "./PostenFormular";
import { OHNE_NAMEN, type Posten } from "./texte";

function zeitraum(p: Posten): string {
  if (p.rhythmus === "einmalig") return `einmalig am ${formatiereDatum(p.beginn)}`;
  const ende = p.ende ? ` bis ${formatiereDatum(p.ende)}` : "";
  return `${RHYTHMUS[p.rhythmus]} ab ${formatiereDatum(p.beginn)}${ende}`;
}

function Gruppe({
  titel,
  posten,
  geaendert,
}: {
  titel: string;
  posten: Posten[];
  geaendert: () => void;
}) {
  if (posten.length === 0) return null;
  return (
    <section aria-label={titel}>
      <h2 className="kern-heading-medium">{titel}</h2>
      <ul className="fm-eintraege">
        {posten.map((p) => (
          <li key={p.id} className="fm-stapel-eng">
            <div className="fm-umsatz">
              <h3 className="fm-eintragstitel fm-fett">{p.bezeichnung ?? OHNE_NAMEN}</h3>
              <span className="fm-betrag fm-fett">{formatiereBetrag(p.betrag)}</span>
            </div>
            <p className="fm-klein fm-leise">{zeitraum(p)}</p>
            <Dialogknopf text="Ändern" titel={p.bezeichnung ?? OHNE_NAMEN} klein>
              {(schliessen) => (
                <PostenFormular
                  posten={p}
                  fertig={() => {
                    schliessen();
                    geaendert();
                  }}
                />
              )}
            </Dialogknopf>
          </li>
        ))}
      </ul>
    </section>
  );
}

export function Postenliste() {
  const [posten, setPosten] = useState<Posten[] | null>(null);
  const [fehler, setFehler] = useState<string | null>(null);
  const lade = useCallback(() => {
    void api.GET("/api/liquiditaet/posten").then(({ data, error }) => {
      setFehler(data ? null : fehlertext(error));
      if (data) setPosten(data);
    });
  }, []);
  useEffect(lade, [lade]);
  return (
    <article className="kern-stack fm-reiterinhalt">
      <Liquiditaetskopf aktiv="#/liquiditaet/posten" />
      <div className="fm-aktionen">
        <Dialogknopf text="Posten anlegen" Symbol={Plus} haupt>
          {(schliessen) => (
            <PostenFormular
              fertig={() => {
                schliessen();
                lade();
              }}
            />
          )}
        </Dialogknopf>
      </div>
      {fehler && <Meldung art="danger">{fehler}</Meldung>}
      {posten === null ? (
        !fehler && <p className="kern-body">Lädt …</p>
      ) : posten.length === 0 ? (
        <p className="kern-body">
          Trage zuerst ein, was regelmäßig kommt und geht, etwa Lohn, Miete und Versicherungen.
          Raten und Vergleiche deiner Akten kommen von selbst dazu.
        </p>
      ) : (
        <>
          <Gruppe
            titel="Einnahmen"
            posten={posten.filter((p) => p.richtung === "einnahme")}
            geaendert={lade}
          />
          <Gruppe
            titel="Ausgaben"
            posten={posten.filter((p) => p.richtung === "ausgabe")}
            geaendert={lade}
          />
        </>
      )}
    </article>
  );
}
