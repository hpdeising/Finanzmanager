// SPDX-License-Identifier: AGPL-3.0-or-later
// Dokumente einer Akte oder eines Gläubigers (Fachkonzept 11.1, E-43, E-57): hochladen,
// herunterladen, löschen und einem Ereignis als Beleg zuordnen; ein Ereignis kann mehrere Belege
// haben. Am Gläubiger sind das die Einträge des Schriftverkehrs am Gläubiger. Erlaubt sind PDF, JPEG
// und PNG bis 20 MiB; die Art prüft der Server am Inhalt. Der Server speichert jedes Dokument
// verschlüsselt; der Browser hält die Datei nur für das Senden, nie in seinem Speicher.
// Gelöschte Dokumente bleiben in älteren Sicherungen enthalten; das sagt die Oberfläche vor
// dem Löschen. Wer die Akte nur lesen darf, sieht und lädt die Dokumente nur herunter.
// Jedes Dokument trägt Angaben zum Stand des Schriftstücks (E-60): Bezeichnung, Datum des
// Schreibens, versendet am und gegenstandslos. Datei und Inhalt bleiben unverändert. Wer
// „versendet am“ setzt, bekommt angeboten, den Versand als ausgehenden Schriftverkehr zu
// erfassen; erfasst wird er nur, wenn der Nutzer es selbst tut (Kap. 9).
// An der Akte lässt sich jedes Schreiben mit dem eigenen Sprachmodell auslesen (E-67); das
// geschieht auf einer eigenen Seite, erst nach der Freigabe dort. Eigene Entwürfe gehören nicht dazu.
// Darstellung nach dem Entwurf der Aktenseite vom 21.12.2026: eine Liste mit Etiketten, die
// gegenstandslosen Dokumente zugeklappt darunter.
import { FileText, ScanText } from "lucide-react";
import {
  useCallback,
  useEffect,
  useMemo,
  useRef,
  useState,
  type FormEvent,
  type RefObject,
} from "react";

import { api, fehlertext, type Schemas } from "../../kern/api/client";
import { formatiereDatum } from "../../kern/datum";
import { DATEINAME_KOPF, kodiereDateiname } from "../../kern/dateiname";
import { Meldung } from "../../kern/Meldung";
import { NICHT_LESBAR } from "./Aktentexte";
import { EREIGNISTYP } from "./texte";

type Dokument = Schemas["DokumentAusgabe"];
type Angaben = Schemas["SchriftstueckEingabe"];
/** Was die Liste von einem Ereignis braucht; am Gläubiger kommt es aus dessen Chronik. */
type Ereignis = { id: string; typ: Schemas["EreignisAusgabe"]["typ"]; datum: string | null };
type Antwort<T> = Promise<{ data?: T; error?: unknown }>;

/** Wo die Dokumente liegen: an einer Akte oder an einem Gläubiger (E-57, nie an beiden). */
export type Ablage = {
  liste: () => Antwort<Dokument[]>;
  hochladen: (datei: File, ereignisId: string) => Antwort<unknown>;
  zuordnen: (ereignisId: string, dokumentId: string) => Antwort<unknown>;
  entferne: (ereignisId: string, dokumentId: string) => Antwort<unknown>;
  loesche: (dokumentId: string) => Antwort<unknown>;
  angaben: (dokumentId: string, angaben: Angaben) => Antwort<unknown>;
  inhaltPfad: (dokumentId: string) => string;
};

// Der Dateiname steht im Header, nie in der URL (Protokolle ohne personenbezogene Daten).
// openapi-typescript beschreibt binäre Inhalte als string; gesendet wird die Datei selbst.
function sendung(datei: File) {
  return {
    header: { [DATEINAME_KOPF]: kodiereDateiname(datei.name) },
    body: datei as unknown as string,
    bodySerializer: (inhalt: string) => inhalt as unknown as Blob,
    headers: { "Content-Type": "application/octet-stream" },
  };
}

export function aktenablage(akte_id: string): Ablage {
  const basis = "/api/verbindlichkeiten/akten";
  return {
    liste: () => api.GET(`${basis}/{akte_id}/dokumente`, { params: { path: { akte_id } } }),
    hochladen: (datei, ereignis_id) => {
      const { header, ...rest } = sendung(datei);
      return api.POST(`${basis}/{akte_id}/dokumente`, {
        params: { path: { akte_id }, query: ereignis_id ? { ereignis_id } : {}, header },
        ...rest,
      });
    },
    zuordnen: (ereignis_id, dokument_id) =>
      api.POST(`${basis}/{akte_id}/ereignisse/{ereignis_id}/belege`, {
        params: { path: { akte_id, ereignis_id } },
        body: { dokument_id },
      }),
    entferne: (ereignis_id, dokument_id) =>
      api.DELETE(`${basis}/{akte_id}/ereignisse/{ereignis_id}/belege/{dokument_id}`, {
        params: { path: { akte_id, ereignis_id, dokument_id } },
      }),
    loesche: (dokument_id) =>
      api.DELETE(`${basis}/{akte_id}/dokumente/{dokument_id}`, {
        params: { path: { akte_id, dokument_id } },
      }),
    angaben: (dokument_id, body) =>
      api.PUT(`${basis}/{akte_id}/dokumente/{dokument_id}/schriftstueck`, {
        params: { path: { akte_id, dokument_id } },
        body,
      }),
    inhaltPfad: (dokumentId) => `${basis}/${akte_id}/dokumente/${dokumentId}/inhalt`,
  };
}

function glaeubigerablage(glaeubiger_id: string): Ablage {
  const basis = "/api/verbindlichkeiten/glaeubiger";
  return {
    liste: () =>
      api.GET(`${basis}/{glaeubiger_id}/dokumente`, { params: { path: { glaeubiger_id } } }),
    hochladen: (datei, ereignis_id) => {
      const { header, ...rest } = sendung(datei);
      return api.POST(`${basis}/{glaeubiger_id}/dokumente`, {
        params: { path: { glaeubiger_id }, query: ereignis_id ? { ereignis_id } : {}, header },
        ...rest,
      });
    },
    zuordnen: (ereignis_id, dokument_id) =>
      api.POST(`${basis}/{glaeubiger_id}/schriftverkehr/{ereignis_id}/belege`, {
        params: { path: { glaeubiger_id, ereignis_id } },
        body: { dokument_id },
      }),
    entferne: (ereignis_id, dokument_id) =>
      api.DELETE(`${basis}/{glaeubiger_id}/schriftverkehr/{ereignis_id}/belege/{dokument_id}`, {
        params: { path: { glaeubiger_id, ereignis_id, dokument_id } },
      }),
    loesche: (dokument_id) =>
      api.DELETE(`${basis}/{glaeubiger_id}/dokumente/{dokument_id}`, {
        params: { path: { glaeubiger_id, dokument_id } },
      }),
    angaben: (dokument_id, body) =>
      api.PUT(`${basis}/{glaeubiger_id}/dokumente/{dokument_id}/schriftstueck`, {
        params: { path: { glaeubiger_id, dokument_id } },
        body,
      }),
    inhaltPfad: (dokumentId) => `${basis}/${glaeubiger_id}/dokumente/${dokumentId}/inhalt`,
  };
}

/** Obergrenze des Servers (20 MiB); größere Dateien sendet die Oberfläche gar nicht erst. */
export const HOECHSTGROESSE = 20 * 1024 * 1024;

const DATEIART: Record<Schemas["Dateiart"], string> = {
  pdf: "PDF",
  jpeg: "JPEG",
  png: "PNG",
};

export const LOESCHHINWEIS =
  "Das Dokument wird endgültig gelöscht. In älteren Sicherungen bleibt es bis zu deren Ablauf enthalten.";

/** Höchstlänge der Bezeichnung in Zeichen wie im Backend (E-60). */
export const BEZEICHNUNG_LAENGE = 2000;

/** Angaben zum Stand eines Schriftstücks, wie das Formular sie hält; leere Felder als "". */
type Entwurf = {
  bezeichnung: string;
  datumSchreiben: string;
  versendetAm: string;
  gegenstandslos: boolean;
};
type Bearbeitung = { dokument: Dokument; entwurf: Entwurf };

function entwurfAus(d: Dokument): Entwurf {
  return {
    bezeichnung: d.bezeichnung ?? "",
    datumSchreiben: d.datum_schreiben ?? "",
    versendetAm: d.versendet_am ?? "",
    gegenstandslos: d.gegenstandslos,
  };
}

function angabenAus(entwurf: Entwurf): Angaben {
  return {
    bezeichnung: entwurf.bezeichnung.trim() || null,
    datum_schreiben: entwurf.datumSchreiben || null,
    versendet_am: entwurf.versendetAm || null,
    gegenstandslos: entwurf.gegenstandslos,
  };
}

/** Datum des Schreibens und Versand als eine Zeile, etwa „Schreiben vom … · versendet am …“. */
function stand(d: Dokument): string {
  return [
    d.datum_schreiben ? `Schreiben vom ${formatiereDatum(d.datum_schreiben)}` : null,
    d.versendet_am ? `versendet am ${formatiereDatum(d.versendet_am)}` : null,
  ]
    .filter(Boolean)
    .join(" · ");
}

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

type Ort = { akteId: string; glaeubigerId?: never } | { glaeubigerId: string; akteId?: never };

/**
 * Ein Dokument hochladen, optional als Beleg zu einem Ereignis (E-43): in der Liste der
 * Dokumente und im Dialog „Dokument hochladen“ der Aktenseite. ``fertig`` meldet den Erfolg.
 */
export function DokumentHochladen({
  ereignisse,
  fertig,
  ...ort
}: Ort & { ereignisse: Ereignis[]; fertig: () => void }) {
  const { akteId, glaeubigerId } = ort;
  const ablage = useMemo(
    () => (akteId !== undefined ? aktenablage(akteId) : glaeubigerablage(glaeubigerId)),
    [akteId, glaeubigerId],
  );
  const [datei, setDatei] = useState<File | null>(null);
  // Neuer Schlüssel leert das Dateifeld nach dem Hochladen.
  const [dateifeld, setDateifeld] = useState(0);
  const [belegZu, setBelegZu] = useState("");
  const [sendet, setSendet] = useState(false);
  const [fehler, setFehler] = useState<string | null>(null);

  async function hochladen(ereignis: FormEvent) {
    ereignis.preventDefault();
    if (datei === null) {
      setFehler("Bitte eine Datei wählen.");
      return;
    }
    if (datei.size > HOECHSTGROESSE) {
      setFehler("Die Datei ist größer als 20 MiB.");
      return;
    }
    setSendet(true);
    const { error } = await ablage.hochladen(datei, belegZu);
    setSendet(false);
    if (error) {
      setFehler(fehlertext(error));
      return;
    }
    setFehler(null);
    setDatei(null);
    setBelegZu("");
    setDateifeld((n) => n + 1);
    fertig();
  }

  return (
    <form onSubmit={(e) => void hochladen(e)} className="kern-stack" aria-label="Dokument hochladen">
      {fehler && <Meldung art="danger">{fehler}</Meldung>}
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
  );
}

export function Dokumente({
  ereignisse,
  bearbeiten = true,
  hochladen = true,
  onVersand,
  ...ort
}: Ort & {
  ereignisse: Ereignis[];
  /** Hochladen, Löschen, Angaben ändern und Belege zuordnen; ohne nur Ansehen (Stufe „lesen“). */
  bearbeiten?: boolean;
  /** Das Formular zum Hochladen in der Liste; die Aktenseite lädt über ihren Dialog hoch. */
  hochladen?: boolean;
  /**
   * Öffnet das Formular für einen ausgehenden Schriftverkehr mit dem Tag des Versands. Ohne
   * verweist die Oberfläche an der Akte auf den Verlauf.
   */
  onVersand?: (datum: string) => void;
}) {
  const { akteId, glaeubigerId } = ort;
  const ablage = useMemo(
    () => (akteId !== undefined ? aktenablage(akteId) : glaeubigerablage(glaeubigerId)),
    [akteId, glaeubigerId],
  );
  // null, bis die erste Antwort da ist: Bis dahin steht „Lädt …“ statt „noch keine Dokumente“.
  const [geladen, setGeladen] = useState<Dokument[] | null>(null);
  const dokumente = geladen ?? [];
  // Dokumente mit einem Ergebnis, das die Person noch nicht geprüft hat (E-67).
  const [zuPruefen, setZuPruefen] = useState<string[]>([]);
  const [fehler, setFehler] = useState<string | null>(null);
  const [erledigt, setErledigt] = useState<string | null>(null);
  const [zuordnungDokument, setZuordnungDokument] = useState("");
  const [zuordnungEreignis, setZuordnungEreignis] = useState("");
  const [zuLoeschen, setZuLoeschen] = useState<Dokument | null>(null);
  const rueckfrage = useRef<HTMLDivElement>(null);
  const [bearbeitung, setBearbeitung] = useState<Bearbeitung | null>(null);
  // Tag des Versands, zu dem die Oberfläche anbietet, einen Schriftverkehr zu erfassen.
  const [versand, setVersand] = useState<string | null>(null);
  const erstesAngabenfeld = useRef<HTMLTextAreaElement>(null);

  const lade = useCallback(() => {
    void ablage.liste().then(({ data, error }) => {
      if (error || !data) {
        setFehler(fehlertext(error));
      } else {
        setGeladen(data);
      }
    });
  }, [ablage]);
  // Auch neu laden, wenn sich die Ereignisse ändern: Ein gelöschtes Ereignis nimmt seinen
  // Beleg mit.
  useEffect(lade, [lade, ereignisse]);

  useEffect(() => {
    if (akteId === undefined || !bearbeiten) return;
    let aktiv = true;
    void api
      .GET("/api/verbindlichkeiten/akten/{akte_id}/auslesungen", {
        params: { path: { akte_id: akteId } },
      })
      .then(({ data }) => {
        if (aktiv && data) setZuPruefen(data.map((a) => a.dokument_id));
      });
    return () => {
      aktiv = false;
    };
  }, [akteId, bearbeiten]);

  useEffect(() => {
    if (zuLoeschen) rueckfrage.current?.focus();
  }, [zuLoeschen]);

  const bearbeiteteId = bearbeitung?.dokument.id;
  useEffect(() => {
    if (bearbeiteteId) erstesAngabenfeld.current?.focus();
  }, [bearbeiteteId]);

  const ereignisNach = new Map(ereignisse.map((e) => [e.id, e]));
  const ereignisBezeichnung = (ereignisId: string) => {
    const e = ereignisNach.get(ereignisId);
    return e ? ereignisText(e) : "Ereignis";
  };
  // Belege je Ereignis in der Reihenfolge der Ereignisse der Akte (E-43: beliebig viele).
  const belegeNachEreignis = ereignisse
    .map((e) => [e.id, dokumente.filter((d) => d.belegt.includes(e.id))] as const)
    .filter(([, belege]) => belege.length > 0);

  async function zuordnen(ereignis: FormEvent) {
    ereignis.preventDefault();
    setErledigt(null);
    const { error } = await ablage.zuordnen(zuordnungEreignis, zuordnungDokument);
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
    const { error } = await ablage.entferne(ereignisId, dokumentId);
    setFehler(error ? fehlertext(error) : null);
    lade();
  }

  async function speichereAngaben(ereignis: FormEvent) {
    ereignis.preventDefault();
    if (bearbeitung === null) return;
    const { dokument, entwurf } = bearbeitung;
    setErledigt(null);
    setVersand(null);
    const { error } = await ablage.angaben(dokument.id, angabenAus(entwurf));
    if (error) {
      setFehler(fehlertext(error));
      return;
    }
    setFehler(null);
    setErledigt("Die Angaben sind gespeichert.");
    setBearbeitung(null);
    // Angeboten wird der Schriftverkehr nur, wenn der Tag des Versands neu ist.
    if (entwurf.versendetAm && entwurf.versendetAm !== (dokument.versendet_am ?? "")) {
      setVersand(entwurf.versendetAm);
    }
    lade();
  }

  async function loesche(dokument: Dokument) {
    setErledigt(null);
    setVersand(null);
    const { error } = await ablage.loesche(dokument.id);
    setZuLoeschen(null);
    if (bearbeitung?.dokument.id === dokument.id) setBearbeitung(null);
    if (error) {
      setFehler(fehlertext(error));
    } else {
      setFehler(null);
      setErledigt("Das Dokument ist gelöscht.");
    }
    lade();
  }

  const aktuelle = dokumente.filter((d) => !d.gegenstandslos);
  const gegenstandslose = dokumente.filter((d) => d.gegenstandslos);

  /** Ein Dokument der Liste: Datei, Angaben, Etiketten und, mit Recht, die Knöpfe. */
  function eintrag(d: Dokument) {
    return (
      <li key={d.id} className="fm-doku">
        <FileText aria-hidden="true" className="fm-symbol fm-doku__symbol" />
        <div className="fm-doku__inhalt">
          <a className="kern-link fm-fett" href={ablage.inhaltPfad(d.id)} download={d.dateiname}>
            {d.dateiname}
          </a>
          {d.bezeichnung_nicht_lesbar ? (
            <p className="fm-klein">
              <em>Bezeichnung {NICHT_LESBAR}</em>
            </p>
          ) : (
            d.bezeichnung && <p className="fm-mehrzeilig">{d.bezeichnung}</p>
          )}
          <p className="fm-klein fm-leise">
            {[
              DATEIART[d.art],
              formatiereGroesse(d.groesse),
              `abgelegt am ${angelegtAm(d.angelegt_am)}`,
              stand(d) || null,
            ]
              .filter(Boolean)
              .join(" · ")}
          </p>
          {(d.entwurf || d.gegenstandslos || zuPruefen.includes(d.id) || d.belegt.length > 0) && (
            <ul className="fm-etiketten" aria-label="Etiketten">
              {d.entwurf && (
                <li>
                  <span className="fm-etikett">Entwurf</span>
                </li>
              )}
              {d.gegenstandslos && (
                <li>
                  <span className="fm-etikett">Gegenstandslos</span>
                </li>
              )}
              {zuPruefen.includes(d.id) && (
                <li>
                  <span className="fm-etikett">Ausgelesen, noch nicht geprüft</span>
                </li>
              )}
              {d.belegt.map((ereignisId) => (
                <li key={ereignisId}>
                  <span className="fm-etikett">Beleg zu: {ereignisBezeichnung(ereignisId)}</span>
                </li>
              ))}
            </ul>
          )}
        </div>
        {bearbeiten && (
          <div className="fm-doku__knoepfe">
            {akteId !== undefined && !d.entwurf && (
              <a
                className="kern-btn kern-btn--tertiary kern-btn--small"
                href={`#/akten/${akteId}/auslesen/${d.id}`}
                aria-label={
                  zuPruefen.includes(d.id)
                    ? `Ergebnis prüfen: ${d.dateiname}`
                    : `Mit Sprachmodell auslesen: ${d.dateiname}`
                }
              >
                <ScanText aria-hidden="true" className="fm-symbol" />
                <span className="kern-label">
                  {zuPruefen.includes(d.id) ? "Ergebnis prüfen" : "Mit Sprachmodell auslesen"}
                </span>
              </a>
            )}
            <button
              type="button"
              className="kern-btn kern-btn--tertiary kern-btn--small"
              aria-label={`Angaben ändern: ${d.dateiname}`}
              onClick={() => {
                setErledigt(null);
                setVersand(null);
                setBearbeitung({ dokument: d, entwurf: entwurfAus(d) });
              }}
            >
              <span className="kern-label">Angaben</span>
            </button>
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
          </div>
        )}
      </li>
    );
  }

  return (
    <section aria-labelledby="dokumente" className="kern-stack">
      {akteId !== undefined ? (
        <>
          <h2 className="kern-heading-medium" id="dokumente">
            Dokumente
          </h2>
          <p className="kern-body">
            PDF, JPEG oder PNG bis 20 MiB. Jedes Dokument wird verschlüsselt gespeichert und kann
            einem Ereignis als Beleg dienen, etwa der Kontoauszug zu einer Zahlung.
          </p>
        </>
      ) : (
        <>
          <h2 className="kern-heading-medium" id="dokumente">
            Dokumente am Gläubiger
          </h2>
          <p className="kern-body">
            PDF, JPEG oder PNG bis 20 MiB. Jedes Dokument wird verschlüsselt gespeichert und kann
            einem Schriftverkehr am Gläubiger als Beleg dienen. Dokumente zu einer Akte gehören in
            die Akte.
          </p>
        </>
      )}
      {fehler && <Meldung art="danger">{fehler}</Meldung>}
      {erledigt && <Meldung art="success">{erledigt}</Meldung>}
      {versand && (
        <div className="kern-stack" role="group" aria-labelledby="versand-angebot">
          <Meldung art="info">
            <span id="versand-angebot">
              Versendet am {formatiereDatum(versand)}. Den Versand kannst du als ausgehenden
              Schriftverkehr erfassen; von selbst erfasst das Programm ihn nicht.
            </span>
          </Meldung>
          <div className="fm-aktionen">
            {onVersand ? (
              <button
                type="button"
                className="kern-btn kern-btn--secondary"
                onClick={() => {
                  onVersand(versand);
                  setVersand(null);
                }}
              >
                <span className="kern-label">Schriftverkehr erfassen</span>
              </button>
            ) : (
              akteId !== undefined && (
                <a className="kern-link" href={`#/akten/${akteId}/verlauf`}>
                  Zum Verlauf
                </a>
              )
            )}
            <button
              type="button"
              className="kern-btn kern-btn--tertiary"
              onClick={() => setVersand(null)}
            >
              <span className="kern-label">Nicht erfassen</span>
            </button>
          </div>
        </div>
      )}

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

      {geladen === null ? (
        !fehler && <p className="kern-body">Lädt …</p>
      ) : dokumente.length > 0 ? (
        <>
          {aktuelle.length > 0 && <ul className="fm-dokuliste">{aktuelle.map(eintrag)}</ul>}
          {gegenstandslose.length > 0 && (
            <details className="fm-aufklapper">
              <summary>
                {gegenstandslose.length === 1
                  ? "1 gegenstandsloses Dokument anzeigen"
                  : `${gegenstandslose.length} gegenstandslose Dokumente anzeigen`}
              </summary>
              <ul className="fm-dokuliste">{gegenstandslose.map(eintrag)}</ul>
            </details>
          )}
        </>
      ) : (
        <p className="kern-body">
          {akteId !== undefined
            ? "Zu dieser Akte gibt es noch keine Dokumente."
            : "Am Gläubiger liegen noch keine Dokumente."}
        </p>
      )}

      {bearbeiten && bearbeitung && (
        <AngabenFormular
          bearbeitung={bearbeitung}
          onEntwurf={(entwurf) => setBearbeitung({ ...bearbeitung, entwurf })}
          onSpeichern={(e) => void speichereAngaben(e)}
          onAbbrechen={() => setBearbeitung(null)}
          erstesFeld={erstesAngabenfeld}
        />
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

      {bearbeiten && hochladen && (
        <>
          <h3 className="kern-heading-small">Dokument hochladen</h3>
          <DokumentHochladen
            {...ort}
            ereignisse={ereignisse}
            fertig={() => {
              setFehler(null);
              setErledigt("Das Dokument ist gespeichert.");
              lade();
            }}
          />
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

/** Formular für die Angaben zum Stand eines Schriftstücks (E-60). */
function AngabenFormular({
  bearbeitung,
  onEntwurf,
  onSpeichern,
  onAbbrechen,
  erstesFeld,
}: {
  bearbeitung: Bearbeitung;
  onEntwurf: (entwurf: Entwurf) => void;
  onSpeichern: (ereignis: FormEvent) => void;
  onAbbrechen: () => void;
  erstesFeld: RefObject<HTMLTextAreaElement | null>;
}) {
  const { dokument, entwurf } = bearbeitung;
  const setze = (teil: Partial<Entwurf>) => onEntwurf({ ...entwurf, ...teil });
  return (
    <>
      <h3 className="kern-heading-small" id="angaben-titel">
        Angaben zu „{dokument.dateiname}“
      </h3>
      <p className="kern-body">
        Datei und Inhalt bleiben unverändert; geändert werden nur diese Angaben.
      </p>
      {dokument.bezeichnung_nicht_lesbar && (
        <Meldung art="warning">
          Die bisherige Bezeichnung lässt sich nicht öffnen; ihr Feld ist leer. Speichern ersetzt
          sie durch das, was im Feld steht.
        </Meldung>
      )}
      <form className="kern-stack" onSubmit={onSpeichern} aria-labelledby="angaben-titel">
        <div className="kern-form-input">
          <label className="kern-label" htmlFor="a-bezeichnung">
            Bezeichnung <span className="kern-label__optional">(optional)</span>
          </label>
          <div className="kern-hint" id="a-bezeichnung-hinweis">
            Bis 2.000 Zeichen, etwa worum es in dem Schreiben geht. Sie wird verschlüsselt
            gespeichert.
          </div>
          <textarea
            id="a-bezeichnung"
            ref={erstesFeld}
            className="kern-form-input__input"
            rows={3}
            maxLength={BEZEICHNUNG_LAENGE}
            aria-describedby="a-bezeichnung-hinweis"
            value={entwurf.bezeichnung}
            onChange={(e) => setze({ bezeichnung: e.target.value })}
          />
        </div>
        <div className="fm-formular">
          <div className="kern-form-input">
            <label className="kern-label" htmlFor="a-datum">
              Datum des Schreibens <span className="kern-label__optional">(optional)</span>
            </label>
            <input
              id="a-datum"
              type="date"
              className="kern-form-input__input"
              value={entwurf.datumSchreiben}
              onChange={(e) => setze({ datumSchreiben: e.target.value })}
            />
          </div>
          <div className="kern-form-input">
            <label className="kern-label" htmlFor="a-versendet">
              Versendet am <span className="kern-label__optional">(optional)</span>
            </label>
            <input
              id="a-versendet"
              type="date"
              className="kern-form-input__input"
              value={entwurf.versendetAm}
              onChange={(e) => setze({ versendetAm: e.target.value })}
            />
          </div>
        </div>
        <div className="kern-form-check">
          <input
            id="a-gegenstandslos"
            type="checkbox"
            className="kern-form-check__checkbox"
            aria-describedby="a-gegenstandslos-hinweis"
            checked={entwurf.gegenstandslos}
            onChange={(e) => setze({ gegenstandslos: e.target.checked })}
          />
          <label className="kern-label" htmlFor="a-gegenstandslos">
            Gegenstandslos
          </label>
        </div>
        <div className="kern-hint" id="a-gegenstandslos-hinweis">
          Das Schriftstück ist erledigt und wird nicht mehr gebraucht. Ein Entwurf dagegen kann noch
          versendet werden.
        </div>
        <div className="fm-aktionen">
          <button type="submit" className="kern-btn kern-btn--primary">
            <span className="kern-label">Angaben speichern</span>
          </button>
          <button type="button" className="kern-btn kern-btn--secondary" onClick={onAbbrechen}>
            <span className="kern-label">Abbrechen</span>
          </button>
        </div>
      </form>
    </>
  );
}
