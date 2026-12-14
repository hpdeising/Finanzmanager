// SPDX-License-Identifier: AGPL-3.0-or-later
// Dokumente einer Akte (Fachkonzept 11.1, E-43): hochladen, herunterladen, löschen und einem
// Ereignis als Beleg zuordnen; ein Ereignis kann mehrere Belege haben. Erlaubt sind PDF, JPEG
// und PNG bis 20 MiB; die Art prüft der Server am Inhalt. Der Server speichert jedes Dokument
// verschlüsselt; der Browser hält die Datei nur für das Senden, nie in seinem Speicher.
// Gelöschte Dokumente bleiben in älteren Sicherungen enthalten; das sagt die Oberfläche vor
// dem Löschen. Wer die Akte nur lesen darf, sieht und lädt die Dokumente nur herunter.
import { useCallback, useEffect, useRef, useState, type FormEvent } from "react";

import { api, fehlertext, type Schemas } from "../../kern/api/client";
import { formatiereDatum } from "../../kern/datum";
import { DATEINAME_KOPF, kodiereDateiname } from "../../kern/dateiname";
import { Meldung } from "../../kern/Meldung";
import { EREIGNISTYP } from "./texte";

type Dokument = Schemas["DokumentAusgabe"];
type Ereignis = Schemas["EreignisAusgabe"];

/** Obergrenze des Servers (20 MiB); größere Dateien sendet die Oberfläche gar nicht erst. */
export const HOECHSTGROESSE = 20 * 1024 * 1024;

const DATEIART: Record<Schemas["Dateiart"], string> = {
  pdf: "PDF",
  jpeg: "JPEG",
  png: "PNG",
};

export const LOESCHHINWEIS =
  "Das Dokument wird endgültig gelöscht. In älteren Sicherungen bleibt es bis zu deren Ablauf enthalten.";

const ZAHL = new Intl.NumberFormat("de-DE", { maximumFractionDigits: 1 });

/** Größe in Byte als Text, etwa „1,5 MB“ (Basis 1024, wie die Obergrenze). */
export function formatiereGroesse(byte: number): string {
  if (byte < 1024) return `${byte} Byte`;
  if (byte < 1024 * 1024) return `${ZAHL.format(byte / 1024)} KB`;
  return `${ZAHL.format(byte / (1024 * 1024))} MB`;
}

function angelegtAm(zeitstempel: string): string {
  return new Date(zeitstempel).toLocaleDateString("de-DE", {
    day: "2-digit",
    month: "2-digit",
    year: "numeric",
  });
}

function ereignisText(e: Ereignis): string {
  return `${EREIGNISTYP[e.typ]} vom ${formatiereDatum(e.datum)}`;
}

function inhaltPfad(akteId: string, dokumentId: string): string {
  return `/api/verbindlichkeiten/akten/${akteId}/dokumente/${dokumentId}/inhalt`;
}

export function Dokumente({
  akteId,
  ereignisse,
  bearbeiten = true,
}: {
  akteId: string;
  ereignisse: Ereignis[];
  /** Hochladen, Löschen und Belege zuordnen; ohne nur Ansehen (Stufe „lesen“). */
  bearbeiten?: boolean;
}) {
  const [dokumente, setDokumente] = useState<Dokument[]>([]);
  const [fehler, setFehler] = useState<string | null>(null);
  const [erledigt, setErledigt] = useState<string | null>(null);
  const [datei, setDatei] = useState<File | null>(null);
  // Neuer Schlüssel leert das Dateifeld nach dem Hochladen.
  const [dateifeld, setDateifeld] = useState(0);
  const [belegZu, setBelegZu] = useState("");
  const [sendet, setSendet] = useState(false);
  const [zuordnungDokument, setZuordnungDokument] = useState("");
  const [zuordnungEreignis, setZuordnungEreignis] = useState("");
  const [zuLoeschen, setZuLoeschen] = useState<Dokument | null>(null);
  const rueckfrage = useRef<HTMLDivElement>(null);

  const lade = useCallback(() => {
    void api
      .GET("/api/verbindlichkeiten/akten/{akte_id}/dokumente", {
        params: { path: { akte_id: akteId } },
      })
      .then(({ data, error }) => {
        if (error || !data) {
          setFehler(fehlertext(error));
        } else {
          setDokumente(data);
        }
      });
  }, [akteId]);
  // Auch neu laden, wenn sich die Ereignisse ändern: Ein gelöschtes Ereignis nimmt seinen
  // Beleg mit.
  useEffect(lade, [lade, ereignisse]);

  useEffect(() => {
    if (zuLoeschen) rueckfrage.current?.focus();
  }, [zuLoeschen]);

  const ereignisNach = new Map(ereignisse.map((e) => [e.id, e]));
  const ereignisBezeichnung = (ereignisId: string) => {
    const e = ereignisNach.get(ereignisId);
    return e ? ereignisText(e) : "Ereignis";
  };
  // Belege je Ereignis in der Reihenfolge der Ereignisse der Akte (E-43: beliebig viele).
  const belegeNachEreignis = ereignisse
    .map((e) => [e.id, dokumente.filter((d) => d.belegt.includes(e.id))] as const)
    .filter(([, belege]) => belege.length > 0);

  async function hochladen(ereignis: FormEvent) {
    ereignis.preventDefault();
    setErledigt(null);
    if (datei === null) {
      setFehler("Bitte eine Datei wählen.");
      return;
    }
    if (datei.size > HOECHSTGROESSE) {
      setFehler("Die Datei ist größer als 20 MiB.");
      return;
    }
    setSendet(true);
    const { error } = await api.POST("/api/verbindlichkeiten/akten/{akte_id}/dokumente", {
      params: {
        path: { akte_id: akteId },
        query: belegZu ? { ereignis_id: belegZu } : {},
        // Der Dateiname steht im Header, nie in der URL (Protokolle ohne personenbezogene Daten).
        header: { [DATEINAME_KOPF]: kodiereDateiname(datei.name) },
      },
      // openapi-typescript beschreibt binäre Inhalte als string; gesendet wird die Datei selbst.
      body: datei as unknown as string,
      bodySerializer: (inhalt) => inhalt as unknown as Blob,
      headers: { "Content-Type": "application/octet-stream" },
    });
    setSendet(false);
    if (error) {
      setFehler(fehlertext(error));
      return;
    }
    setFehler(null);
    setErledigt("Das Dokument ist gespeichert.");
    setDatei(null);
    setBelegZu("");
    setDateifeld((n) => n + 1);
    lade();
  }

  async function zuordnen(ereignis: FormEvent) {
    ereignis.preventDefault();
    setErledigt(null);
    const { error } = await api.POST(
      "/api/verbindlichkeiten/akten/{akte_id}/ereignisse/{ereignis_id}/belege",
      {
        params: { path: { akte_id: akteId, ereignis_id: zuordnungEreignis } },
        body: { dokument_id: zuordnungDokument },
      },
    );
    if (error) {
      setFehler(fehlertext(error));
    } else {
      setFehler(null);
      setErledigt("Der Beleg ist hinzugefügt.");
      setZuordnungDokument("");
      setZuordnungEreignis("");
    }
    lade();
  }

  async function entferneBeleg(ereignisId: string, dokumentId: string) {
    setErledigt(null);
    const { error } = await api.DELETE(
      "/api/verbindlichkeiten/akten/{akte_id}/ereignisse/{ereignis_id}/belege/{dokument_id}",
      { params: { path: { akte_id: akteId, ereignis_id: ereignisId, dokument_id: dokumentId } } },
    );
    setFehler(error ? fehlertext(error) : null);
    lade();
  }

  async function loesche(dokument: Dokument) {
    setErledigt(null);
    const { error } = await api.DELETE(
      "/api/verbindlichkeiten/akten/{akte_id}/dokumente/{dokument_id}",
      { params: { path: { akte_id: akteId, dokument_id: dokument.id } } },
    );
    setZuLoeschen(null);
    if (error) {
      setFehler(fehlertext(error));
    } else {
      setFehler(null);
      setErledigt("Das Dokument ist gelöscht.");
    }
    lade();
  }

  return (
    <section aria-labelledby="dokumente" className="kern-stack">
      <h2 className="kern-heading-medium" id="dokumente">
        Dokumente
      </h2>
      <p className="kern-body">
        PDF, JPEG oder PNG bis 20 MiB. Jedes Dokument wird verschlüsselt gespeichert und kann einem
        Ereignis als Beleg dienen, etwa der Kontoauszug zu einer Zahlung.
      </p>
      {fehler && <Meldung art="danger">{fehler}</Meldung>}
      {erledigt && <Meldung art="success">{erledigt}</Meldung>}

      {zuLoeschen && (
        <div
          className="kern-stack"
          role="group"
          aria-labelledby="loeschen-frage"
          tabIndex={-1}
          ref={rueckfrage}
        >
          <Meldung art="warning">
            <span id="loeschen-frage">
              „{zuLoeschen.dateiname}“ löschen? {LOESCHHINWEIS}
            </span>
          </Meldung>
          <div className="fm-aktionen">
            <button
              type="button"
              className="kern-btn kern-btn--primary"
              onClick={() => void loesche(zuLoeschen)}
            >
              <span className="kern-label">Endgültig löschen</span>
            </button>
            <button
              type="button"
              className="kern-btn kern-btn--secondary"
              onClick={() => setZuLoeschen(null)}
            >
              <span className="kern-label">Abbrechen</span>
            </button>
          </div>
        </div>
      )}

      {dokumente.length > 0 ? (
        <div className="kern-table-responsive">
          <table className="kern-table">
            <thead className="kern-table__header">
              <tr>
                <th scope="col">Datei</th>
                <th scope="col">Art</th>
                <th scope="col" className="kern-table__header--numeric">
                  Größe
                </th>
                <th scope="col">Abgelegt am</th>
                <th scope="col">Beleg zu</th>
                {bearbeiten && (
                  <th scope="col" className="kern-table__header--action">
                    Aktion
                  </th>
                )}
              </tr>
            </thead>
            <tbody className="kern-table__body">
              {dokumente.map((d) => (
                <tr key={d.id}>
                  <td className="kern-table__cell">
                    <a className="kern-link" href={inhaltPfad(akteId, d.id)} download={d.dateiname}>
                      {d.dateiname}
                    </a>
                    {d.entwurf && (
                      <>
                        {" "}
                        <span className="kern-badge kern-badge--info">
                          <span className="kern-label">Entwurf</span>
                        </span>
                      </>
                    )}
                  </td>
                  <td className="kern-table__cell">{DATEIART[d.art]}</td>
                  <td className="kern-table__cell kern-table__cell--numeric">
                    {formatiereGroesse(d.groesse)}
                  </td>
                  <td className="kern-table__cell">{angelegtAm(d.angelegt_am)}</td>
                  <td className="kern-table__cell">
                    {d.belegt.length === 0
                      ? "–"
                      : d.belegt.map((ereignisId) => (
                          <div key={ereignisId}>{ereignisBezeichnung(ereignisId)}</div>
                        ))}
                  </td>
                  {bearbeiten && (
                    <td className="kern-table__cell kern-table__cell--action">
                      <button
                        type="button"
                        className="kern-btn kern-btn--tertiary kern-btn--small"
                        aria-label={`Löschen: ${d.dateiname}`}
                        onClick={() => {
                          setErledigt(null);
                          setZuLoeschen(d);
                        }}
                      >
                        <span className="kern-label">Löschen</span>
                      </button>
                    </td>
                  )}
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      ) : (
        <p className="kern-body">Zu dieser Akte gibt es noch keine Dokumente.</p>
      )}

      {belegeNachEreignis.length > 0 && (
        <>
          <h3 className="kern-heading-small" id="belege-nach-ereignis">
            Belege nach Ereignis
          </h3>
          <ul className="kern-list" aria-labelledby="belege-nach-ereignis">
            {belegeNachEreignis.map(([ereignisId, belege]) => {
              const text = ereignisBezeichnung(ereignisId);
              return (
                <li key={ereignisId}>
                  {text}
                  <ul className="kern-list">
                    {belege.map((d) => (
                      <li key={d.id}>
                        {d.dateiname}{" "}
                        {bearbeiten && (
                          <button
                            type="button"
                            className="kern-btn kern-btn--tertiary kern-btn--small"
                            aria-label={`Beleg entfernen: ${d.dateiname} von ${text}`}
                            onClick={() => void entferneBeleg(ereignisId, d.id)}
                          >
                            <span className="kern-label">Entfernen</span>
                          </button>
                        )}
                      </li>
                    ))}
                  </ul>
                </li>
              );
            })}
          </ul>
        </>
      )}

      {bearbeiten && (
        <>
          <h3 className="kern-heading-small">Dokument hochladen</h3>
          <form
            onSubmit={(e) => void hochladen(e)}
            className="kern-stack"
            aria-label="Dokument hochladen"
          >
            <div className="fm-formular">
              <div className="kern-form-input fm-feld-datei">
                <label className="kern-label" htmlFor="d-datei">
                  Datei
                </label>
                <input
                  key={dateifeld}
                  id="d-datei"
                  type="file"
                  className="kern-form-input__input"
                  accept="application/pdf,image/jpeg,image/png,.pdf,.jpg,.jpeg,.png"
                  onChange={(e) => setDatei(e.target.files?.[0] ?? null)}
                />
              </div>
              {ereignisse.length > 0 && (
                <div className="kern-form-input">
                  <label className="kern-label" htmlFor="d-beleg">
                    Beleg zu Ereignis <span className="kern-label__optional">(optional)</span>
                  </label>
                  <div className="kern-form-input__select-wrapper">
                    <select
                      id="d-beleg"
                      className="kern-form-input__select"
                      value={belegZu}
                      onChange={(e) => setBelegZu(e.target.value)}
                    >
                      <option value="">Kein Beleg</option>
                      {ereignisse.map((e) => (
                        <option key={e.id} value={e.id}>
                          {ereignisText(e)}
                        </option>
                      ))}
                    </select>
                  </div>
                </div>
              )}
              <div className="fm-formular__absenden">
                <button type="submit" className="kern-btn kern-btn--primary" disabled={sendet}>
                  <span className="kern-label">Hochladen</span>
                </button>
              </div>
            </div>
          </form>
        </>
      )}

      {bearbeiten && dokumente.length > 0 && ereignisse.length > 0 && (
        <>
          <h3 className="kern-heading-small">Beleg hinzufügen</h3>
          <p className="kern-body">
            Ein Ereignis kann mehrere Belege haben, etwa jede Seite eines Briefs als eigenes Foto.
          </p>
          <form
            onSubmit={(e) => void zuordnen(e)}
            className="kern-stack"
            aria-label="Beleg hinzufügen"
          >
            <div className="fm-formular">
              <div className="kern-form-input">
                <label className="kern-label" htmlFor="z-ereignis">
                  Ereignis
                </label>
                <div className="kern-form-input__select-wrapper">
                  <select
                    id="z-ereignis"
                    className="kern-form-input__select"
                    required
                    value={zuordnungEreignis}
                    onChange={(e) => setZuordnungEreignis(e.target.value)}
                  >
                    <option value="">Bitte wählen</option>
                    {ereignisse.map((e) => (
                      <option key={e.id} value={e.id}>
                        {ereignisText(e)}
                      </option>
                    ))}
                  </select>
                </div>
              </div>
              <div className="kern-form-input">
                <label className="kern-label" htmlFor="z-dokument">
                  Dokument
                </label>
                <div className="kern-form-input__select-wrapper">
                  <select
                    id="z-dokument"
                    className="kern-form-input__select"
                    required
                    value={zuordnungDokument}
                    onChange={(e) => setZuordnungDokument(e.target.value)}
                  >
                    <option value="">Bitte wählen</option>
                    {dokumente.map((d) => (
                      <option key={d.id} value={d.id}>
                        {d.dateiname}
                      </option>
                    ))}
                  </select>
                </div>
              </div>
              <div className="fm-formular__absenden">
                <button type="submit" className="kern-btn kern-btn--secondary">
                  <span className="kern-label">Hinzufügen</span>
                </button>
              </div>
            </div>
          </form>
        </>
      )}
    </section>
  );
}
