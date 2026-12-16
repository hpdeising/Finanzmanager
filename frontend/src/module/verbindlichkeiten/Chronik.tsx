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
import { formatiereDatum, heute } from "../../kern/datum";
import { formatiereBetrag } from "../../kern/geld";
import { Meldung } from "../../kern/Meldung";
import { NICHT_LESBAR } from "./Aktentexte";
import { EREIGNISTYP, SCHRIFTRICHTUNG } from "./texte";

type Eintrag = Schemas["ChronikEintrag"];
type Richtung = Schemas["Schriftrichtung"];
type Abfrage = { richtungen: Richtung[]; suche: string };
type Entwurf = { datum: string; uhrzeit: string; richtung: Richtung; art: string; text: string };
type Bearbeitung = { id: string | null; entwurf: Entwurf; nichtLesbar: boolean };
/** Ereignisse, die ein Schriftverkehr zusätzlich sein kann (E-57). */
type Zusatz = "anerkenntnis" | "letzte_verfahrenshandlung";

/** Grenzen in Zeichen wie im Backend (E-57, E-62). */
export const TEXT_LAENGE = 10000;
export const ART_LAENGE = 300;
export const SUCHE_LAENGE = 200;

const RICHTUNGEN = Object.keys(SCHRIFTRICHTUNG) as Richtung[];
const OHNE_FILTER: Abfrage = { richtungen: [], suche: "" };

function leererEntwurf(): Entwurf {
  return { datum: heute(), uhrzeit: "", richtung: "eingehend", art: "", text: "" };
}

function entwurfAus(e: Eintrag): Entwurf {
  return {
    datum: e.datum ?? heute(),
    uhrzeit: e.uhrzeit ?? "",
    richtung: e.richtung ?? "eingehend",
    art: e.art ?? "",
    text: e.text ?? "",
  };
}

/** Datum, mit Uhrzeit, wenn eine erfasst ist; ohne Zeitzone, wie eingegeben. */
export function zeitpunkt(datum: string | null, uhrzeit: string | null): string {
  return formatiereDatum(datum) + (uhrzeit ? `, ${uhrzeit} Uhr` : "");
}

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
  const [filter, setFilter] = useState<Abfrage>(OHNE_FILTER);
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

  function suche(ereignis: FormEvent) {
    ereignis.preventDefault();
    setAbfrage({ richtungen: filter.richtungen, suche: filter.suche.trim() });
  }

  function setzeZurueck() {
    setFilter(OHNE_FILTER);
    setAbfrage(OHNE_FILTER);
  }

  function waehleRichtung(richtung: Richtung, an: boolean) {
    const richtungen = an
      ? RICHTUNGEN.filter((r) => r === richtung || filter.richtungen.includes(r))
      : filter.richtungen.filter((r) => r !== richtung);
    setFilter({ ...filter, richtungen });
  }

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
    const body = {
      datum: entwurf.datum,
      uhrzeit: entwurf.uhrzeit || null,
      richtung: entwurf.richtung,
      art: entwurf.art.trim() || null,
      text: entwurf.text,
    };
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
  const gefiltert = abfrage.richtungen.length > 0 || abfrage.suche !== "";
  const { entwurf } = bearbeitung;
  const setze = (teil: Partial<Entwurf>) =>
    setBearbeitung({ ...bearbeitung, entwurf: { ...entwurf, ...teil } });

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
        <form
          role="search"
          aria-label="Chronik filtern"
          className="kern-stack"
          onSubmit={(e) => suche(e)}
        >
          <fieldset className="kern-fieldset">
            {/* Vorschlag für den Wortlaut, den Henry entscheidet (M9b): Filter und Suche. */}
            <legend className="kern-label">Nur Schriftverkehr dieser Richtung</legend>
            <div className="kern-hint" id="chronik-richtung-hinweis">
              Ohne Auswahl erscheinen alle Ereignisse.
            </div>
            <div className="kern-fieldset__body fm-aktionen">
              {RICHTUNGEN.map((r) => (
                <div className="kern-form-check" key={r}>
                  <input
                    id={`chronik-richtung-${r}`}
                    type="checkbox"
                    className="kern-form-check__checkbox"
                    checked={filter.richtungen.includes(r)}
                    onChange={(e) => waehleRichtung(r, e.target.checked)}
                    aria-describedby="chronik-richtung-hinweis"
                  />
                  <label className="kern-label" htmlFor={`chronik-richtung-${r}`}>
                    {SCHRIFTRICHTUNG[r]}
                  </label>
                </div>
              ))}
            </div>
          </fieldset>
          <div className="kern-form-input">
            <label className="kern-label" htmlFor="chronik-suche">
              Suche im Schriftverkehr <span className="kern-label__optional">(optional)</span>
            </label>
            <div className="kern-hint" id="chronik-suche-hinweis">
              Jedes Wort muss im Text oder in der Art stehen; Groß- und Kleinschreibung zählen
              nicht.
            </div>
            <input
              id="chronik-suche"
              type="search"
              className="kern-form-input__input"
              maxLength={SUCHE_LAENGE}
              aria-describedby="chronik-suche-hinweis"
              value={filter.suche}
              onChange={(e) => setFilter({ ...filter, suche: e.target.value })}
            />
          </div>
          <div className="fm-aktionen">
            <button type="submit" className="kern-btn kern-btn--secondary">
              <span className="kern-label">Anzeigen</span>
            </button>
            {gefiltert && (
              <button type="button" className="kern-btn kern-btn--tertiary" onClick={setzeZurueck}>
                <span className="kern-label">Alle zeigen</span>
              </button>
            )}
          </div>
        </form>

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
                        {e.typ === "schriftverkehr" &&
                          (loeschen === e.id ? (
                            <div className="fm-aktionen">
                              <button
                                type="button"
                                className="kern-btn kern-btn--secondary kern-btn--small"
                                onClick={() => void loesche(e.id)}
                              >
                                <span className="kern-label">Endgültig löschen</span>
                              </button>
                              <button
                                type="button"
                                className="kern-btn kern-btn--tertiary kern-btn--small"
                                onClick={() => setLoeschen(null)}
                              >
                                <span className="kern-label">Behalten</span>
                              </button>
                            </div>
                          ) : (
                            <div className="fm-aktionen">
                              <button
                                type="button"
                                className="kern-btn kern-btn--tertiary kern-btn--small"
                                onClick={() => aendere(e)}
                              >
                                <span className="kern-label">Ändern</span>
                              </button>
                              <button
                                type="button"
                                className="kern-btn kern-btn--tertiary kern-btn--small"
                                onClick={() => setLoeschen(e.id)}
                              >
                                <span className="kern-label">Löschen</span>
                              </button>
                            </div>
                          ))}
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
          <form className="kern-stack" onSubmit={(e) => void speichere(e)}>
            <div className="fm-formular">
              {/* Vorschlag für den Wortlaut, den Henry entscheidet (M9b): Beschriftungen. */}
              <div className="kern-form-input">
                <label className="kern-label" htmlFor="sv-datum">
                  Datum
                </label>
                <input
                  id="sv-datum"
                  ref={erstesFeld}
                  type="date"
                  className="kern-form-input__input"
                  required
                  value={entwurf.datum}
                  onChange={(e) => setze({ datum: e.target.value })}
                />
              </div>
              <div className="kern-form-input">
                <label className="kern-label" htmlFor="sv-uhrzeit">
                  Uhrzeit <span className="kern-label__optional">(optional)</span>
                </label>
                <input
                  id="sv-uhrzeit"
                  type="time"
                  className="kern-form-input__input"
                  value={entwurf.uhrzeit}
                  onChange={(e) => setze({ uhrzeit: e.target.value })}
                />
              </div>
              <div className="kern-form-input">
                <label className="kern-label" htmlFor="sv-richtung">
                  Richtung
                </label>
                <div className="kern-form-input__select-wrapper">
                  <select
                    id="sv-richtung"
                    className="kern-form-input__select"
                    value={entwurf.richtung}
                    onChange={(e) => setze({ richtung: e.target.value as Richtung })}
                  >
                    {RICHTUNGEN.map((r) => (
                      <option key={r} value={r}>
                        {SCHRIFTRICHTUNG[r]}
                      </option>
                    ))}
                  </select>
                </div>
              </div>
              <div className="kern-form-input">
                <label className="kern-label" htmlFor="sv-art">
                  Art <span className="kern-label__optional">(optional)</span>
                </label>
                <div className="kern-hint" id="sv-art-hinweis">
                  Etwa Brief, E-Mail, Telefonat oder Gespräch.
                </div>
                <input
                  id="sv-art"
                  className="kern-form-input__input"
                  maxLength={ART_LAENGE}
                  aria-describedby="sv-art-hinweis"
                  value={entwurf.art}
                  onChange={(e) => setze({ art: e.target.value })}
                />
              </div>
            </div>
            <div className="kern-form-input">
              <label className="kern-label" htmlFor="sv-text">
                Text
              </label>
              <div className="kern-hint" id="sv-text-hinweis">
                Inhalt oder Zusammenfassung, bis 10.000 Zeichen. Er wird verschlüsselt gespeichert.
              </div>
              <textarea
                id="sv-text"
                className="kern-form-input__input"
                rows={8}
                required
                maxLength={TEXT_LAENGE}
                aria-describedby="sv-text-hinweis"
                value={entwurf.text}
                onChange={(e) => setze({ text: e.target.value })}
              />
            </div>
            <div className="fm-aktionen">
              <button type="submit" className="kern-btn kern-btn--primary">
                <span className="kern-label">Speichern</span>
              </button>
              {bearbeitung.id !== null && (
                <button type="button" className="kern-btn kern-btn--tertiary" onClick={brichAb}>
                  <span className="kern-label">Abbrechen</span>
                </button>
              )}
            </div>
          </form>
        </section>
      )}
    </article>
  );
}
