// SPDX-License-Identifier: AGPL-3.0-or-later
// Chronik einer Akte (Fachkonzept Kap. 4.5; E-57, E-62): alle Ereignisse nach Datum und Uhrzeit,
// filterbar nach Richtung, mit Suche in den Texten des Schriftverkehrs. Filter und Suchbegriffe
// gehen im Rumpf einer POST-Anfrage an den Server, nie in die Adresse; der Server entschlüsselt
// die Texte nur im Speicher. Die Uhrzeit gilt so, wie sie eingegeben wurde, ohne Zeitzone.
// Schriftverkehr wirkt auf nichts, was das Programm berechnet. Wer damit ein Anerkenntnis oder
// eine Verfahrenshandlung meint, erfasst das zusätzlich; die Seite bietet es nach dem Speichern
// an. Anders als eine Zahlung lässt sich Schriftverkehr ändern und löschen, mit der Stufe
// „lesen“ und an einer als irrtümlich angelegt geschlossenen Akte nur ansehen (E-46, E-54).
import { useCallback, useEffect, useRef, useState, type FormEvent } from "react";

import { api, fehlertext, type Schemas } from "../../kern/api/client";
import { formatiereDatum } from "../../kern/datum";
import { formatiereBetrag } from "../../kern/geld";
import { Meldung } from "../../kern/Meldung";
import { NICHT_LESBAR } from "./Aktentexte";
import {
  eingabe,
  entwurfAus,
  Formular,
  istGefiltert,
  Korrektur,
  leererEntwurf,
  OHNE_FILTER,
  Suche,
  zeitpunkt,
  type Abfrage,
  type Eintrag,
  type Entwurf,
} from "./Schriftverkehr";
import { EREIGNISTYP, SCHRIFTRICHTUNG } from "./texte";

type Bearbeitung = { id: string | null; entwurf: Entwurf; nichtLesbar: boolean };
/** Ereignisse, die ein Schriftverkehr zusätzlich sein kann (E-57). */
type Zusatz = "anerkenntnis" | "letzte_verfahrenshandlung";

function beschreibung(e: Eintrag): string {
  return [
    EREIGNISTYP[e.typ] + (e.richtung ? `, ${SCHRIFTRICHTUNG[e.richtung]}` : ""),
    e.art,
    e.betrag ? formatiereBetrag(e.betrag) : null,
  ]
    .filter(Boolean)
    .join(" · ");
}

export function Chronik({ akteId }: { akteId: string }) {
  const [akte, setAkte] = useState<Schemas["AkteDetail"] | null>(null);
  const [eintraege, setEintraege] = useState<Eintrag[] | null>(null);
  const [abfrage, setAbfrage] = useState<Abfrage>(OHNE_FILTER);
  const [fehler, setFehler] = useState<string | null>(null);
  const [bearbeitung, setBearbeitung] = useState<Bearbeitung>({
    id: null,
    entwurf: leererEntwurf(),
    nichtLesbar: false,
  });
  const [angebot, setAngebot] = useState<{ datum: string; uhrzeit: string | null } | null>(null);
  const [erfasst, setErfasst] = useState<string | null>(null);
  const [loeschen, setLoeschen] = useState<string | null>(null);
  const erstesFeld = useRef<HTMLInputElement>(null);

  useEffect(() => {
    void api
      .GET("/api/verbindlichkeiten/akten/{akte_id}", { params: { path: { akte_id: akteId } } })
      .then(({ data, error }) => {
        if (error) {
          setFehler(fehlertext(error));
        } else {
          setAkte(data);
        }
      });
  }, [akteId]);

  const lade = useCallback(() => {
    void api
      .POST("/api/verbindlichkeiten/akten/{akte_id}/chronik", {
        params: { path: { akte_id: akteId } },
        body: abfrage,
      })
      .then(({ data, error }) => {
        if (error) {
          setFehler(fehlertext(error));
        } else {
          setFehler(null);
          setEintraege(data);
        }
      });
  }, [akteId, abfrage]);
  useEffect(lade, [lade]);

  function aendere(e: Eintrag) {
    setAngebot(null);
    setErfasst(null);
    setBearbeitung({ id: e.id, entwurf: entwurfAus(e), nichtLesbar: e.nicht_lesbar });
    erstesFeld.current?.focus();
  }

  function brichAb() {
    setBearbeitung({ id: null, entwurf: leererEntwurf(), nichtLesbar: false });
  }

  async function speichere(ereignis: FormEvent) {
    ereignis.preventDefault();
    const { id, entwurf } = bearbeitung;
    const body = eingabe(entwurf);
    const { error } =
      id === null
        ? await api.POST("/api/verbindlichkeiten/akten/{akte_id}/schriftverkehr", {
            params: { path: { akte_id: akteId } },
            body,
          })
        : await api.PUT("/api/verbindlichkeiten/akten/{akte_id}/schriftverkehr/{ereignis_id}", {
            params: { path: { akte_id: akteId, ereignis_id: id } },
            body,
          });
    if (error) {
      setFehler(fehlertext(error));
      return;
    }
    setFehler(null);
    setErfasst(null);
    setAngebot(id === null ? { datum: body.datum, uhrzeit: body.uhrzeit } : null);
    brichAb();
    lade();
  }

  async function erfasseZusatz(typ: Zusatz) {
    if (angebot === null) return;
    const { error } = await api.POST("/api/verbindlichkeiten/akten/{akte_id}/ereignisse", {
      params: { path: { akte_id: akteId } },
      body: { typ, datum: angebot.datum, uhrzeit: angebot.uhrzeit },
    });
    if (error) {
      setFehler(fehlertext(error));
      return;
    }
    setFehler(null);
    setAngebot(null);
    setErfasst(`${EREIGNISTYP[typ]} vom ${formatiereDatum(angebot.datum)} erfasst.`);
    lade();
  }

  async function loesche(ereignisId: string) {
    const { error } = await api.DELETE(
      "/api/verbindlichkeiten/akten/{akte_id}/ereignisse/{ereignis_id}",
      { params: { path: { akte_id: akteId, ereignis_id: ereignisId } } },
    );
    setLoeschen(null);
    if (error) {
      setFehler(fehlertext(error));
      return;
    }
    if (bearbeitung.id === ereignisId) brichAb();
    lade();
  }

  const bearbeitbar = akte !== null && akte.stufe !== "lesen" && !akte.irrtuemlich.geschlossen;
  const gefiltert = istGefiltert(abfrage);

  return (
    <article className="kern-stack">
      <hgroup className="kern-hgroup">
        {/* Vorschlag für den Wortlaut, den Henry entscheidet (M9b): Überschrift und Kopf. */}
        <h1 className="kern-heading-large">Chronik</h1>
        {akte && (
          <p className="kern-subline">
            {akte.glaeubiger_name} · Aktenzeichen{" "}
            {akte.aktenzeichen.find((z) => z.stelle === "glaeubiger")?.aktenzeichen ?? "–"}
          </p>
        )}
      </hgroup>
      <p className="kern-body">
        <a className="kern-link" href={`#/akten/${akteId}`}>
          Zurück zur Akte
        </a>
      </p>
      {fehler && <Meldung art="danger">{fehler}</Meldung>}

      <section aria-labelledby="chronik-eintraege" className="kern-stack">
        <h2 className="kern-heading-medium" id="chronik-eintraege">
          Einträge
        </h2>
        <Suche
          abfrage={abfrage}
          onAbfrage={setAbfrage}
          legende="Nur Schriftverkehr dieser Richtung"
          ohneAuswahl="Ohne Auswahl erscheinen alle Ereignisse."
        />

        {eintraege === null ? (
          !fehler && <p className="kern-body">Lädt …</p>
        ) : eintraege.length === 0 ? (
          <p className="kern-body">
            {gefiltert ? "Keine Einträge zu dieser Auswahl." : "Noch keine Einträge."}
          </p>
        ) : (
          <div className="kern-table-responsive">
            <table className="kern-table">
              <thead className="kern-table__header">
                <tr>
                  <th scope="col">Datum</th>
                  <th scope="col">Ereignis</th>
                  {bearbeitbar && (
                    <th scope="col" className="kern-table__header--action">
                      Korrektur
                    </th>
                  )}
                </tr>
              </thead>
              <tbody className="kern-table__body">
                {eintraege.map((e) => (
                  <tr key={e.id}>
                    <td className="kern-table__cell">{zeitpunkt(e.datum, e.uhrzeit)}</td>
                    <td className="kern-table__cell">
                      {beschreibung(e)}
                      {e.storniert ? " (storniert)" : ""}
                      {e.typ === "schriftverkehr" && (
                        <span className="fm-zeile fm-mehrzeilig">
                          {e.nicht_lesbar ? <em>{NICHT_LESBAR}</em> : e.text}
                        </span>
                      )}
                    </td>
                    {bearbeitbar && (
                      <td className="kern-table__cell kern-table__cell--action">
                        {e.typ === "schriftverkehr" && (
                          <Korrektur
                            rueckfrage={loeschen === e.id}
                            onAendern={() => aendere(e)}
                            onLoeschen={() => void loesche(e.id)}
                            onRueckfrage={(offen) => setLoeschen(offen ? e.id : null)}
                          />
                        )}
                      </td>
                    )}
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </section>

      {bearbeitbar && (
        <section aria-labelledby="schriftverkehr-formular" className="kern-stack">
          <h2 className="kern-heading-medium" id="schriftverkehr-formular">
            {bearbeitung.id === null ? "Schriftverkehr erfassen" : "Schriftverkehr ändern"}
          </h2>
          {angebot && (
            <Meldung art="success">
              {/* Vorschlag für den Wortlaut, den Henry entscheidet (M9b): Angebot nach dem
                  Speichern (E-57). */}
              Gespeichert. Schriftverkehr wirkt auf keine Berechnung, keine Frist und keine
              Verjährung. War er zugleich ein Anerkenntnis oder die letzte Verfahrenshandlung,
              gehört das als eigenes Ereignis zur Akte:
              <span className="fm-aktionen">
                <button
                  type="button"
                  className="kern-btn kern-btn--secondary kern-btn--small"
                  onClick={() => void erfasseZusatz("anerkenntnis")}
                >
                  <span className="kern-label">Als Anerkenntnis erfassen</span>
                </button>
                <button
                  type="button"
                  className="kern-btn kern-btn--secondary kern-btn--small"
                  onClick={() => void erfasseZusatz("letzte_verfahrenshandlung")}
                >
                  <span className="kern-label">Als letzte Verfahrenshandlung erfassen</span>
                </button>
              </span>
            </Meldung>
          )}
          {erfasst && <Meldung art="success">{erfasst}</Meldung>}
          {bearbeitung.nichtLesbar && (
            <Meldung art="warning">
              {/* Vorschlag für den Wortlaut, den Henry entscheidet (M9b). */}
              Der bisherige Text lässt sich nicht öffnen; sein Feld ist leer. Speichern ersetzt ihn
              durch das, was im Feld steht.
            </Meldung>
          )}
          <Formular
            entwurf={bearbeitung.entwurf}
            onEntwurf={(entwurf) => setBearbeitung({ ...bearbeitung, entwurf })}
            onSpeichern={(e) => void speichere(e)}
            onAbbrechen={bearbeitung.id === null ? undefined : brichAb}
            erstesFeld={erstesFeld}
          />
        </section>
      )}
    </article>
  );
}
