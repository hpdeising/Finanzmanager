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
import { RICHTUNG, OHNE_NAMEN, type Posten, type Postenvorschlag } from "./texte";

function zeitraum(p: Posten): string {
  if (p.rhythmus === "einmalig") return `einmalig am ${formatiereDatum(p.beginn)}`;
  const ende = p.ende ? ` bis ${formatiereDatum(p.ende)}` : "";
  return `${RHYTHMUS[p.rhythmus]} ab ${formatiereDatum(p.beginn)}${ende}`;
}

function Gruppe({
  id,
  titel,
  posten,
  geaendert,
}: {
  id: string;
  titel: string;
  posten: Posten[];
  geaendert: () => void;
}) {
  if (posten.length === 0) return null;
  return (
    <section aria-labelledby={id}>
      <h2 className="kern-heading-medium" id={id}>
        {titel}
      </h2>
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

function Vorschlaege({
  vorschlaege,
  uebernommen,
}: {
  vorschlaege: Postenvorschlag[];
  uebernommen: () => void;
}) {
  if (vorschlaege.length === 0) return null;
  return (
    <section aria-labelledby="p-vorschlaege" className="kern-stack">
      <h2 className="kern-heading-medium" id="p-vorschlaege">
        Aus deinen Umsätzen
      </h2>
      <p className="kern-body">
        Das wiederholt sich auf deinen Konten und fehlt hier noch. In die Vorschau kommt nur, was du
        übernimmst.
      </p>
      <ul className="fm-eintraege">
        {vorschlaege.map((v) => (
          <li key={`${v.bezeichnung} ${v.richtung} ${v.betrag}`} className="fm-stapel-eng">
            <div className="fm-umsatz">
              <h3 className="fm-eintragstitel fm-fett">{v.bezeichnung}</h3>
              <span className="fm-betrag fm-fett">{formatiereBetrag(v.betrag)}</span>
            </div>
            <p className="fm-klein fm-leise">
              {RICHTUNG[v.richtung]}, {RHYTHMUS[v.rhythmus]}, zuletzt am {formatiereDatum(v.beginn)}
              {v.schwankt && ". Der Betrag schwankt, hier steht der letzte."}
            </p>
            <Dialogknopf text="Übernehmen" titel="Posten anlegen" klein>
              {(schliessen) => (
                <PostenFormular
                  vorlage={{
                    bezeichnung: v.bezeichnung,
                    richtung: v.richtung,
                    betrag: v.betrag,
                    rhythmus: v.rhythmus,
                    beginn: v.beginn,
                  }}
                  fertig={() => {
                    schliessen();
                    uebernommen();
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
  const [vorschlaege, setVorschlaege] = useState<Postenvorschlag[]>([]);
  const [fehler, setFehler] = useState<string | null>(null);
  const lade = useCallback(() => {
    void api.GET("/api/liquiditaet/posten").then(({ data, error }) => {
      setFehler(data ? null : fehlertext(error));
      if (data) setPosten(data);
    });
    // Ohne Vorschläge bleibt die Seite brauchbar; ein Fehler dabei braucht keine eigene Meldung.
    void api.GET("/api/liquiditaet/posten/vorschlaege").then(({ data }) => {
      setVorschlaege(data ?? []);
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
            id="p-einnahmen"
            titel="Einnahmen"
            posten={posten.filter((p) => p.richtung === "einnahme")}
            geaendert={lade}
          />
          <Gruppe
            id="p-ausgaben"
            titel="Ausgaben"
            posten={posten.filter((p) => p.richtung === "ausgabe")}
            geaendert={lade}
          />
        </>
      )}
      <Vorschlaege vorschlaege={vorschlaege} uebernommen={lade} />
    </article>
  );
}
