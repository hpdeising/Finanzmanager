// SPDX-License-Identifier: AGPL-3.0-or-later
// Die eigenen Wertpapiere mit ihrem letzten Kurs und allen erfassten Kursen (Fachkonzept E-71).
// Kurse kommen von Hand, aus einer CSV- oder Excel-Datei oder aus dem Kursabruf (E-73). Mit
// ``ziel`` springt die Seite zu einem Wertpapier, etwa aus dem Verlauf der Depots (E-83).
import { useCallback, useEffect, useState } from "react";

import { api, fehlertext, type Schemas } from "../../kern/api/client";
import { formatiereDatum } from "../../kern/datum";
import { Dialogknopf } from "../../kern/Dialogknopf";
import { Meldung } from "../../kern/Meldung";
import { Rueckfrage } from "../../kern/Rueckfrage";
import { KursFormular, WertpapierFormular } from "./formulare";
import { Depotkopf } from "./Kopf";
import {
  abgerufeneKurse,
  ANZAHL_GEAENDERT,
  KURSHERKUNFT,
  geltendeUmrechnung,
  KANN_ABWEICHEN,
  kurshinweise,
  kurstext,
  papiername,
  WERTPAPIERART,
  type Wertpapier,
} from "./texte";

function Kursliste({ papier, geaendert }: { papier: Wertpapier; geaendert: () => void }) {
  const [kurse, setKurse] = useState<Schemas["KursAusgabe"][] | null>(null);
  const [abgerufen, setAbgerufen] = useState<Schemas["AbgerufeneKurseAusgabe"] | null>(null);
  const [entfernt, setEntfernt] = useState<boolean | null>(null);
  const [fehler, setFehler] = useState<string | null>(null);
  const lade = useCallback(async () => {
    const params = { path: { wertpapier_id: papier.id } };
    const [liste, stand] = await Promise.all([
      api.GET("/api/depot/wertpapiere/{wertpapier_id}/kurse", { params }),
      api.GET("/api/depot/wertpapiere/{wertpapier_id}/abgerufene-kurse", { params }),
    ]);
    if (liste.data) setKurse(liste.data);
    if (stand.data) setAbgerufen(stand.data);
    const error = liste.error ?? stand.error;
    if (error) setFehler(fehlertext(error));
  }, [papier.id]);
  useEffect(() => void lade(), [lade]);
  return (
    <>
      {fehler && <Meldung art="danger">{fehler}</Meldung>}
      {entfernt !== null && (
        <Meldung art={entfernt ? "success" : "warning"}>
          {entfernt ? "Die abgerufenen Kurse sind entfernt." : ANZAHL_GEAENDERT}
        </Meldung>
      )}
      {abgerufen !== null && abgerufen.kurse > 0 && (
        <Rueckfrage
          text="Abgerufene Kurse entfernen"
          frage={`Danach ${abgerufen.kurse === 1 ? "ist" : "sind"} ${abgerufeneKurse(abgerufen)} weg. Kurse von Hand und aus Dateien bleiben, ebenso die Kennung für den Kursabruf. Der nächste Abruf beginnt wie beim ersten Mal.`}
          ja="Ja, entfernen"
          tue={async () => {
            const { data, error } = await api.POST(
              "/api/depot/wertpapiere/{wertpapier_id}/abgerufene-kurse/entfernen",
              {
                params: { path: { wertpapier_id: papier.id } },
                body: { kurse: abgerufen.kurse },
              },
            );
            setFehler(error ? fehlertext(error) : null);
            setEntfernt(data?.entfernt ?? null);
            await lade();
            geaendert();
          }}
        />
      )}
      {kurse?.length === 0 && <p className="kern-body">Noch kein Kurs.</p>}
      {kurse?.some((k) => k.umrechnung !== null) && (
        <p className="fm-klein fm-leise">{KANN_ABWEICHEN}</p>
      )}
      <ul className="fm-eintraege">
        {kurse?.map((k) => (
          <li key={k.id} className="fm-stapel-eng">
            <div className="fm-neben fm-zwischen">
              <span>
                {formatiereDatum(k.tag)}
                {k.herkunft && (
                  <span className="fm-klein fm-leise"> · {KURSHERKUNFT[k.herkunft]}</span>
                )}
              </span>
              <span className="fm-fett fm-betrag">{kurstext(k.kurs, papier.art)}</span>
            </div>
            {geltendeUmrechnung(k) && (
              <p className="fm-klein fm-leise fm-umbruch">{geltendeUmrechnung(k)}</p>
            )}
            {kurshinweise(k).map((h) => (
              <p key={h} className="kern-body">
                {h}
              </p>
            ))}
            <div className="fm-aktionen">
              <Rueckfrage
                text="Kurs löschen"
                frage={
                  k.abweichend === null
                    ? `Der Kurs vom ${formatiereDatum(k.tag)} ist danach weg.`
                    : `Für den ${formatiereDatum(k.tag)} gilt danach der Kurs der Quelle.`
                }
                ja="Ja, löschen"
                tue={async () => {
                  const { error } = await api.DELETE("/api/depot/kurse/{kurs_id}", {
                    params: { path: { kurs_id: k.id } },
                  });
                  if (error) setFehler(fehlertext(error));
                  await lade();
                  geaendert();
                }}
              />
            </div>
          </li>
        ))}
      </ul>
    </>
  );
}

export function Wertpapiere({ ziel }: { ziel?: string | undefined }) {
  const [liste, setListe] = useState<Wertpapier[] | null>(null);
  const [fehler, setFehler] = useState<string | null>(null);
  const lade = useCallback(async () => {
    const { data, error } = await api.GET("/api/depot/wertpapiere");
    if (data) {
      setListe(data);
      setFehler(null);
    } else {
      setFehler(fehlertext(error));
    }
  }, []);
  useEffect(() => void lade(), [lade]);
  const geladen = liste !== null;
  useEffect(() => {
    const element = geladen && ziel ? document.getElementById(`wertpapier-${ziel}`) : null;
    element?.scrollIntoView?.({ block: "start" });
    element?.focus({ preventScroll: true });
  }, [geladen, ziel]);
  const mitSchluss = (schliessen: () => void) => () => {
    schliessen();
    void lade();
  };
  return (
    <article className="kern-stack fm-reiterinhalt">
      <Depotkopf aktiv="#/depot/wertpapiere" />
      {fehler && <Meldung art="danger">{fehler}</Meldung>}
      {liste === null ? (
        !fehler && <p className="kern-body">Lädt …</p>
      ) : (
        <>
          <p className="kern-body">
            {liste.length === 0
              ? "Noch kein Wertpapier. Du kannst es hier anlegen oder gleich mit dem ersten Kauf."
              : "Trage Kurse von Hand ein, lies sie aus einer CSV- oder Excel-Datei ein oder schalte unter „Kursabruf“ den Abruf bei einer Quelle deiner Wahl ein."}
          </p>
          <div className="fm-aktionsleiste">
            <Dialogknopf text="Wertpapier anlegen" haupt>
              {(schliessen) => <WertpapierFormular papier={null} fertig={mitSchluss(schliessen)} />}
            </Dialogknopf>
          </div>
          {liste.length > 0 && (
            <section aria-label="Wertpapiere">
              {liste.some((p) => p.kurs && geltendeUmrechnung(p.kurs)) && (
                <p className="fm-klein fm-leise">{KANN_ABWEICHEN}</p>
              )}
              <ul className="fm-eintraege">
                {liste.map((p) => (
                  <li
                    key={p.id}
                    id={`wertpapier-${p.id}`}
                    tabIndex={p.id === ziel ? -1 : undefined}
                    className="fm-stapel-eng"
                  >
                    <div className="fm-neben fm-zwischen">
                      <span className="fm-fett fm-umbruch">{papiername(p)}</span>
                      <span className="fm-fett fm-betrag">
                        {p.kurs ? kurstext(p.kurs.kurs, p.art) : "Kein Kurs"}
                      </span>
                    </div>
                    <p className="fm-klein fm-leise fm-umbruch">
                      {[
                        WERTPAPIERART[p.art],
                        p.isin,
                        p.kurs && `Kurs vom ${formatiereDatum(p.kurs.tag)}`,
                        p.kurs?.herkunft && KURSHERKUNFT[p.kurs.herkunft],
                        p.kurs && geltendeUmrechnung(p.kurs),
                      ]
                        .filter(Boolean)
                        .join(" · ")}
                    </p>
                    {p.kurs &&
                      kurshinweise(p.kurs).map((h) => (
                        <p key={h} className="kern-body">
                          {h}
                        </p>
                      ))}
                    <div className="fm-aktionen">
                      <Dialogknopf text="Kurs eintragen" titel={`Kurs: ${papiername(p)}`} klein>
                        {(schliessen) => (
                          <KursFormular papier={p} fertig={mitSchluss(schliessen)} />
                        )}
                      </Dialogknopf>
                      <Dialogknopf text="Alle Kurse" titel={`Kurse: ${papiername(p)}`} klein>
                        {() => <Kursliste papier={p} geaendert={() => void lade()} />}
                      </Dialogknopf>
                      <Dialogknopf text="Wertpapier ändern" klein>
                        {(schliessen) => (
                          <WertpapierFormular papier={p} fertig={mitSchluss(schliessen)} />
                        )}
                      </Dialogknopf>
                      <Rueckfrage
                        text="Wertpapier löschen"
                        frage="Das geht nur ohne Vorgänge und Sparpläne. Auch seine Kurse sind danach weg."
                        ja="Ja, löschen"
                        tue={async () => {
                          const { error } = await api.DELETE(
                            "/api/depot/wertpapiere/{wertpapier_id}",
                            { params: { path: { wertpapier_id: p.id } } },
                          );
                          await lade();
                          if (error) setFehler(fehlertext(error));
                        }}
                      />
                    </div>
                  </li>
                ))}
              </ul>
            </section>
          )}
        </>
      )}
    </article>
  );
}
