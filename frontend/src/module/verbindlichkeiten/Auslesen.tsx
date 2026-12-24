// SPDX-License-Identifier: AGPL-3.0-or-later
// Ein Schreiben der Akte mit dem eigenen Sprachmodell auslesen (Fachkonzept 11.1, E-67; M9e).
// Zuerst steht dort, welches Dokument wohin geht; gesendet wird erst mit der Freigabe, und sie gilt
// für genau dieses Senden. Danach zeigt die Prüfansicht das Dokument neben den gefundenen Werten.
// Nichts ist vorausgewählt: Die Person wählt je Wert, was in die Akte kommt, und kann es ändern.
// Alles aus der Antwort erscheint als Text, ohne HTML und ohne anklickbare Adressen.
import { useCallback, useEffect, useRef, useState } from "react";

import { api, fehlertext, type Schemas } from "../../kern/api/client";
import { NAMEN } from "../../kern/ChatZugang";
import { Meldung } from "../../kern/Meldung";
import { lies } from "./chatstrom";
import { Pruefen } from "./Pruefansicht";

type Dokument = Schemas["DokumentAusgabe"];
type Vorschau = Schemas["AuslesenVorschau"];
type Ereignis = Schemas["AuslesenEreignis"];

export const ABGERISSEN =
  "Die Verbindung ist abgebrochen. Lade die Seite neu; liegt kein Ergebnis vor, lies das Dokument noch einmal aus.";

const GANZE_DATEI =
  "Die ganze Datei geht an die Adresse oben. Dein Name und die Daten der Akte gehen nicht mit.";

const GEHT_HINAUS: Record<NonNullable<Vorschau["weise"]>, string> = {
  text: "Der ganze Text dieses Dokuments geht an die Adresse oben. Die Datei selbst, ihr Name und die Daten der Akte gehen nicht mit.",
  pdf: "Dieses PDF enthält keinen lesbaren Text. Deshalb geht die ganze Datei an die Adresse oben. Dein Name und die Daten der Akte gehen nicht mit.",
  bild: "Das ganze Bild geht an die Adresse oben. Sein Name und die Daten der Akte gehen nicht mit.",
};

const ZAHL = new Intl.NumberFormat("de-DE");

/** Der Text, wie ihn das Programm aus dem PDF gelesen hat und senden würde. */
function AusgelesenerText({ texte }: { texte: string[] }) {
  return (
    <details className="fm-aufklapper">
      <summary>Ausgelesenen Text ansehen</summary>
      {texte.map((text, i) => (
        <div key={i} className="fm-stapel-eng">
          <h3 className="kern-heading-small">Seite {i + 1}</h3>
          {text.trim() === "" ? (
            <p className="fm-leise">Kein Text</p>
          ) : (
            <p className="fm-mehrzeilig fm-umbruch fm-klein">{text.trim()}</p>
          )}
        </div>
      ))}
    </details>
  );
}

function seitenText(seiten: number[]): string {
  return seiten.length === 1
    ? `Seite ${seiten[0]} enthält keinen Text und wird nicht ausgelesen.`
    : `Die Seiten ${seiten.join(", ")} enthalten keinen Text und werden nicht ausgelesen.`;
}

function Freigabe({
  akteId,
  dokumentId,
  fertig,
}: {
  akteId: string;
  dokumentId: string;
  fertig: (auslesungId: string) => void;
}) {
  const [vorschau, setVorschau] = useState<Vorschau | null>(null);
  const [fehler, setFehler] = useState<string | null>(null);
  const [ganzeDatei, setGanzeDatei] = useState(false);
  const [laeuft, setLaeuft] = useState<"vorbereiten" | "senden" | null>(null);
  const abbruch = useRef<AbortController | null>(null);
  const pfad = { params: { path: { akte_id: akteId, dokument_id: dokumentId } } };

  const lade = useCallback(async () => {
    const { data, error } = await api.GET(
      "/api/verbindlichkeiten/akten/{akte_id}/dokumente/{dokument_id}/auslesen",
      { params: { path: { akte_id: akteId, dokument_id: dokumentId } } },
    );
    if (error) setFehler(fehlertext(error));
    else setVorschau(data);
  }, [akteId, dokumentId]);

  useEffect(() => {
    void lade();
    return () => abbruch.current?.abort();
  }, [lade]);

  async function sende(v: Vorschau) {
    if (v.anbieter === null || v.adresse === null || v.modell === null || v.weise === null) return;
    const weise = v.ganze_datei && ganzeDatei ? "pdf" : v.weise;
    const steuerung = new AbortController();
    abbruch.current = steuerung;
    setFehler(null);
    setLaeuft("vorbereiten");
    try {
      const { data, error } = await api.POST(
        "/api/verbindlichkeiten/akten/{akte_id}/dokumente/{dokument_id}/auslesen",
        {
          ...pfad,
          body: { anbieter: v.anbieter, adresse: v.adresse, modell: v.modell, weise },
          parseAs: "stream",
          signal: steuerung.signal,
        },
      );
      if (error || !data) {
        // Auch wenn sich die Einrichtung geändert hat: Die Angaben oben müssen wieder stimmen.
        await lade();
        setFehler(fehlertext(error));
        return;
      }
      for await (const e of lies<Ereignis>(data as unknown as ReadableStream<Uint8Array>)) {
        if (e.art === "gesendet") setLaeuft("senden");
        if (e.art === "ende") {
          if (e.auslesung_id !== null) fertig(e.auslesung_id);
          else setFehler(e.meldung ?? ABGERISSEN);
          return;
        }
      }
      setFehler(ABGERISSEN);
    } catch {
      setFehler(steuerung.signal.aborted ? "Abgebrochen. Es gibt kein Ergebnis." : ABGERISSEN);
    } finally {
      setLaeuft(null);
    }
  }

  if (vorschau === null) {
    return fehler ? <Meldung art="danger">{fehler}</Meldung> : <p className="kern-body">Lädt …</p>;
  }
  const v = vorschau;
  const bereit = v.hindernis === null && !v.einrichten && v.weise !== null;
  const alsDatei = v.ganze_datei && ganzeDatei;
  return (
    <section className="kern-stack" aria-labelledby="freigabe">
      <h2 className="kern-heading-medium" id="freigabe">
        Dieses Dokument freigeben
      </h2>
      {fehler && <Meldung art="danger">{fehler}</Meldung>}
      {v.hindernis && <Meldung art="warning">{v.hindernis}</Meldung>}
      {v.einrichten && (
        <Meldung art="info">
          Dafür brauchst du ein Sprachmodell. Richte es zuerst auf der Seite{" "}
          <a className="kern-link" href="#/zugang">
            Zugang
          </a>{" "}
          ein, mit Anbieter und Modell.
        </Meldung>
      )}
      <dl className="kern-description-list">
        {(
          [
            ["Dokument", v.dateiname],
            ["Seiten", v.seiten === null ? null : String(v.seiten)],
            ["Ausgelesener Text", v.zeichen === null ? null : `${ZAHL.format(v.zeichen)} Zeichen`],
            ["Anbieter", v.anbieter === null ? null : NAMEN[v.anbieter]],
            ["Adresse", v.adresse],
            ["Modell", v.modell],
          ] as const
        ).map(
          ([bezeichnung, wert]) =>
            wert !== null && (
              <div className="kern-description-list-item" key={bezeichnung}>
                <dt className="kern-description-list-item__key">{bezeichnung}</dt>
                <dd className="kern-description-list-item__value fm-umbruch">{wert}</dd>
              </div>
            ),
        )}
      </dl>
      {bereit && v.weise !== null && (
        <>
          {v.weise === "text" && (
            <>
              <AusgelesenerText texte={v.texte} />
              <p className="kern-body">
                Fehlt dort viel oder ist der Text nicht lesbar, findet auch das Modell nichts.
              </p>
            </>
          )}
          {v.ganze_datei && (
            <div className="kern-form-check">
              <input
                id="ganze-datei"
                type="checkbox"
                className="kern-form-check__checkbox"
                checked={ganzeDatei}
                disabled={laeuft !== null}
                onChange={(e) => setGanzeDatei(e.target.checked)}
              />
              <label className="kern-label" htmlFor="ganze-datei">
                Stattdessen die ganze Datei senden
              </label>
            </div>
          )}
          <p className="kern-body" aria-live="polite">
            {alsDatei ? GANZE_DATEI : GEHT_HINAUS[v.weise]} Das Modell sucht darin Absender, Aktenzeichen, Beträge, Zinsen,
            Zahlungen und Fristen. In die Akte kommt nur, was du danach einzeln übernimmst.
          </p>
          {!alsDatei && v.ohne_text.length > 0 && <Meldung art="info">{seitenText(v.ohne_text)}</Meldung>}
          <p className="fm-klein fm-leise">{v.abgrenzung}</p>
          <p role="status" className="kern-body">
            {laeuft === "vorbereiten" && "Das Dokument wird vorbereitet …"}
            {laeuft === "senden" && "Das Modell liest das Dokument. Das kann einige Minuten dauern …"}
          </p>
          <div className="fm-aktionen">
            <button
              type="button"
              className="kern-btn kern-btn--primary"
              disabled={laeuft !== null}
              onClick={() => void sende(v)}
            >
              <span className="kern-label">Freigeben und auslesen</span>
            </button>
            {laeuft !== null && (
              <button
                type="button"
                className="kern-btn kern-btn--secondary"
                onClick={() => abbruch.current?.abort()}
              >
                <span className="kern-label">Abbrechen</span>
              </button>
            )}
          </div>
        </>
      )}
    </section>
  );
}

export function Auslesen({ akteId, dokumentId }: { akteId: string; dokumentId: string }) {
  const [dokument, setDokument] = useState<Dokument | null>(null);
  // undefined, bis feststeht, ob schon ein Ergebnis auf die Prüfung wartet.
  const [ergebnis, setErgebnis] = useState<string | null | undefined>(undefined);
  const [uebernommen, setUebernommen] = useState<number | null>(null);
  const [fehler, setFehler] = useState<string | null>(null);

  useEffect(() => {
    let aktiv = true;
    const pfad = { params: { path: { akte_id: akteId } } };
    void Promise.all([
      api.GET("/api/verbindlichkeiten/akten/{akte_id}/dokumente", pfad),
      api.GET("/api/verbindlichkeiten/akten/{akte_id}/auslesungen", pfad),
    ]).then(([dokumente, offene]) => {
      if (!aktiv) return;
      if (dokumente.error || offene.error) {
        setFehler(fehlertext(dokumente.error ?? offene.error));
        return;
      }
      const gefunden = dokumente.data.find((d) => d.id === dokumentId);
      if (!gefunden) {
        setFehler("Dieses Dokument gibt es in der Akte nicht.");
        return;
      }
      setDokument(gefunden);
      setErgebnis(offene.data.find((a) => a.dokument_id === dokumentId)?.id ?? null);
    });
    return () => {
      aktiv = false;
    };
  }, [akteId, dokumentId]);

  return (
    <article className="kern-stack fm-reiterinhalt">
      <p>
        <a className="kern-link" href={`#/akten/${akteId}/dokumente`}>
          Zurück zu den Dokumenten
        </a>
      </p>
      <h1 className="kern-heading-large">Schreiben auslesen</h1>
      {fehler && <Meldung art="danger">{fehler}</Meldung>}
      {!fehler && ergebnis === undefined && <p className="kern-body">Lädt …</p>}
      {uebernommen !== null ? (
        <>
          <Meldung art="success">
            {uebernommen === 1
              ? "Ein Wert ist in die Akte übernommen."
              : `${uebernommen} Werte sind in die Akte übernommen.`}{" "}
            Das Ergebnis des Auslesens ist damit gelöscht.
          </Meldung>
          <p>
            <a className="kern-link" href={`#/akten/${akteId}`}>
              Zur Akte
            </a>
          </p>
        </>
      ) : (
        dokument !== null &&
        ergebnis !== undefined &&
        (ergebnis === null ? (
          <Freigabe akteId={akteId} dokumentId={dokumentId} fertig={setErgebnis} />
        ) : (
          <Pruefen
            akteId={akteId}
            dokument={dokument}
            auslesungId={ergebnis}
            uebernommen={setUebernommen}
            verworfen={() => setErgebnis(null)}
          />
        ))
      )}
    </article>
  );
}
