// SPDX-License-Identifier: AGPL-3.0-or-later
// Dashboard-Widgets des Moduls Verbindlichkeiten (Fachkonzept Kap. 10). Jedes Widget fragt
// seine Daten selbst ab und zeigt sie als Tabelle; Farben stehen immer auch als Text da.
// Der Import dieser Datei registriert die Komponenten beim Kern.
import { useEffect, useId, useRef, useState, type ReactNode } from "react";

import { api, fehlertext, type Schemas } from "../../kern/api/client";
import { Tabellentitel, WidgetLaedt, WidgetSatz } from "../../kern/dashboard/bausteine";
import { registriereWidget } from "../../kern/dashboard/register";
import { formatiereDatum } from "../../kern/datum";
import { formatiereBetrag } from "../../kern/geld";
import { Meldung } from "../../kern/Meldung";
import { Ampel, restTage } from "./Ampel";
import { AUFGABE, FRISTART, STATUS, WIEDERVORLAGEKATEGORIE } from "./texte";
import { StandBadge } from "./Wiedervorlagen";

type Antwort<T> = Promise<{ data?: T; error?: unknown }>;

function useDaten<T>(abfrage: () => Antwort<T>): { daten: T | null; fehler: string | null } {
  const [daten, setDaten] = useState<T | null>(null);
  const [fehler, setFehler] = useState<string | null>(null);
  useEffect(() => {
    void abfrage().then(({ data, error }) => {
      if (error || data === undefined) {
        setFehler(fehlertext(error));
      } else {
        setDaten(data);
      }
    });
    // Die Abfrage ist je Widget fest; sie läuft einmal beim Anzeigen.
  }, []);
  return { daten, fehler };
}

function Zustand({ fehler, children }: { fehler: string | null; children: ReactNode }) {
  if (fehler) {
    return <Meldung art="danger">{fehler}</Meldung>;
  }
  return <>{children ?? <WidgetLaedt />}</>;
}

/** Der Betreff in der Liste der Wiedervorlagen: eine Zeile, darunter steht die Kategorie. */
function EineZeile({ text }: { text: string }) {
  return (
    <span className="fm-eine-zeile" title={text}>
      {text}
    </span>
  );
}

/** Akte oder Gläubiger einer Wiedervorlage: der Name auf einer Zeile, das Aktenzeichen oder „am
 *  Gläubiger“ auf der zweiten. So nimmt die Auslassung nur dem Namen etwas weg; der ganze Text
 *  bleibt im Dokument, für Screenreader, und erscheint beim Darüberfahren. */
function VerweisZweizeilig({
  ziel,
  name,
  zusatz,
}: {
  ziel: string;
  name: string;
  zusatz: string | null;
}) {
  const klammer = zusatz && `(${zusatz})`;
  return (
    <a className="kern-link" href={ziel}>
      <span title={klammer ? `${name} ${klammer}` : name}>
        <span className="fm-eine-zeile">{name}</span>
        {klammer && (
          <>
            {" "}
            <span className="fm-eine-zeile">{klammer}</span>
          </>
        )}
      </span>
    </a>
  );
}

function AkteLink({ akte }: { akte: Schemas["AkteVerweis"] }) {
  const name = akte.aktenzeichen
    ? `${akte.glaeubiger_name} (${akte.aktenzeichen})`
    : akte.glaeubiger_name;
  return (
    <a className="kern-link" href={`#/akten/${akte.id}`}>
      {/* Ein Element im Link: Als Flex-Container (stil.css, Zielgröße) stellte er Name und
          Aktenzeichen sonst nebeneinander statt im Fließtext. Höchstens zwei Zeilen. */}
      <span className="fm-zwei-zeilen" title={name}>
        {akte.glaeubiger_name}
        {akte.aktenzeichen && (
          <>
            {" "}
            <span className="fm-ungetrennt">({akte.aktenzeichen})</span>
          </>
        )}
      </span>
    </a>
  );
}

function Tabelle({
  titel,
  erklaerung,
  kopf,
  children,
  id,
}: {
  /** Nur für Screenreader; zu sehen ist die Erklärung, wo es eine gibt. */
  titel?: string;
  erklaerung?: string;
  kopf: ReactNode;
  children: ReactNode;
  id?: string;
}) {
  return (
    <div className="kern-table-responsive" id={id}>
      <table className="kern-table">
        <Tabellentitel titel={titel} erklaerung={erklaerung} />
        <thead className="kern-table__header">
          <tr>{kopf}</tr>
        </thead>
        <tbody className="kern-table__body">{children}</tbody>
      </table>
    </div>
  );
}

const ZAHL = "kern-table__cell kern-table__cell--numeric";
const ZELLE = "kern-table__cell";
const KOPF_ZAHL = "kern-table__header--numeric";

function ohneBerechnung(anzahl: number): string {
  return anzahl === 1 ? "1 Akte ohne Berechnung" : `${anzahl} Akten ohne Berechnung`;
}

// --- Restschuld --------------------------------------------------------------------------------

function Restschuld() {
  const { daten, fehler } = useDaten(() => api.GET("/api/verbindlichkeiten/dashboard/restschuld"));
  return (
    <Zustand fehler={fehler}>
      {daten && (
        <>
          <Tabelle
            titel="Restschuld über alle Akten zum heutigen Tag"
            kopf={
              <>
                <th scope="col">Teil</th>
                <th scope="col" className={KOPF_ZAHL}>
                  Betrag
                </th>
              </>
            }
          >
            {(
              [
                ["Hauptforderung", daten.hauptforderung],
                ["Zinsen", daten.zinsen],
                ["Kosten", daten.kosten],
                // Nicht aufgeteilte Nebenforderungen übernommener Akten (E-65), nur wenn es sie gibt.
                ...(/^-?0*(\.0*)?$/.test(daten.nebenforderung)
                  ? []
                  : ([["Nebenforderung, noch nicht aufgeteilt", daten.nebenforderung]] as const)),
                ["Zusammen", daten.gesamt],
              ] as const
            ).map(([name, betrag]) => (
              <tr key={name}>
                <th scope="row" className={ZELLE}>
                  {name}
                </th>
                <td className={ZAHL}>{formatiereBetrag(betrag)}</td>
              </tr>
            ))}
          </Tabelle>
          {daten.nicht_berechnet > 0 && (
            <p className="kern-body kern-body--small">
              {ohneBerechnung(daten.nicht_berechnet)}, etwa weil Stammdaten fehlen; sie fehlen
              in der Summe.
            </p>
          )}
        </>
      )}
    </Zustand>
  );
}

// --- Fristen -----------------------------------------------------------------------------------

function Fristen() {
  const { daten, fehler } = useDaten(() => api.GET("/api/verbindlichkeiten/dashboard/fristen"));
  return (
    <Zustand fehler={fehler}>
      {daten &&
        (daten.length === 0 ? (
          <WidgetSatz>Keine anstehenden Fristen.</WidgetSatz>
        ) : (
          <Tabelle
            titel="Nächste Fristen;"
            erklaerung="Notfristen stehen immer oben"
            kopf={
              <>
                <th scope="col">Ampel</th>
                <th scope="col">Frist</th>
                <th scope="col">Akte</th>
                <th scope="col">Ende</th>
              </>
            }
          >
            {daten.map((e) => {
              return (
                <tr key={`${e.akte.id}-${e.frist.name}-${e.frist.ende}`}>
                  <td className={ZELLE} data-spalte="Ampel">
                    <Ampel ampel={e.ampel} />
                  </td>
                  <td className={ZELLE}>
                    {e.frist.name} ({FRISTART[e.frist.art]}, {e.frist.norm})
                  </td>
                  <td className={ZELLE} data-spalte="Akte">
                    <AkteLink akte={e.akte} />
                  </td>
                  <td className={ZELLE} data-spalte="Ende">
                    {formatiereDatum(e.frist.ende)}, {restTage(e.tage_bis)}
                  </td>
                </tr>
              );
            })}
          </Tabelle>
        ))}
    </Zustand>
  );
}

// --- Raten -------------------------------------------------------------------------------------

function Raten() {
  const { daten, fehler } = useDaten(() => api.GET("/api/verbindlichkeiten/dashboard/raten"));
  return (
    <Zustand fehler={fehler}>
      {daten &&
        (daten.length === 0 ? (
          <WidgetSatz>
            Keine Akte mit Zahlungen, laufendem Ratenplan oder vereinbartem Vergleich mit Rate.
          </WidgetSatz>
        ) : (
          <Tabelle
            erklaerung="Fortschritt je Akte: Anteil des Gezahlten an Gezahltem und Restschuld"
            kopf={
              <>
                <th scope="col">Akte</th>
                <th scope="col" className={KOPF_ZAHL}>
                  Gezahlt
                </th>
                <th scope="col" className={KOPF_ZAHL}>
                  Restschuld
                </th>
                <th scope="col" className={KOPF_ZAHL}>
                  Rate
                </th>
              </>
            }
          >
            {daten.map((r) => (
              <tr key={r.akte.id}>
                <td className={ZELLE}>
                  <AkteLink akte={r.akte} />
                </td>
                <td className={ZAHL} data-spalte="Gezahlt">
                  {formatiereBetrag(r.gezahlt)}
                  <span className="fm-zeile fm-fortschritt">
                    <progress max={100} value={r.fortschritt} aria-hidden="true" />{" "}
                    <span>{r.fortschritt} %</span>
                  </span>
                </td>
                <td className={ZAHL} data-spalte="Restschuld">
                  {formatiereBetrag(r.restschuld)}
                </td>
                <td className={ZAHL} data-spalte="Rate">
                  {r.laufende_rate && formatiereBetrag(r.laufende_rate)}
                  {!r.laufende_rate && !r.vergleichsrate && "–"}
                  {r.vergleichsrate && (
                    <span className="fm-zeile">
                      Vergleich: {formatiereBetrag(r.vergleichsrate)}
                    </span>
                  )}
                  {r.deckt_zinszuwachs_nicht && (
                    <span className="fm-zeile">
                      <span className="kern-badge kern-badge--warning fm-badge-umbruch">
                        <span className="kern-label">Rate deckt Zinszuwachs nicht</span>
                      </span>
                    </span>
                  )}
                </td>
              </tr>
            ))}
          </Tabelle>
        ))}
    </Zustand>
  );
}

// --- Zinszuwachs -------------------------------------------------------------------------------

function Zinszuwachs() {
  const { daten, fehler } = useDaten(() =>
    api.GET("/api/verbindlichkeiten/dashboard/zinszuwachs"),
  );
  return (
    <Zustand fehler={fehler}>
      {daten && (
        <>
          <p className="kern-body">
            Beim heutigen Stand laufen in 30 Tagen rund{" "}
            <strong>{formatiereBetrag(daten.gesamt)}</strong> Zinsen auf.
          </p>
          {/* Die Liste nennt nur Akten, bei denen Zinsen laufen (Kap. 10); der Satz ohne
              Akte ist ein Vorschlag für den Wortlaut. */}
          {daten.je_akte.length === 0 ? (
            <p className="kern-body">Bei keiner Akte laufen derzeit Zinsen.</p>
          ) : (
            <Tabelle
              titel="Zinszuwachs pro Monat je Akte"
              kopf={
                <>
                  <th scope="col">Akte</th>
                  <th scope="col" className={KOPF_ZAHL}>
                    Pro Monat
                  </th>
                </>
              }
            >
              {daten.je_akte.map((z) => (
                <tr key={z.akte.id}>
                  <td className={ZELLE}>
                    <AkteLink akte={z.akte} />
                  </td>
                  <td className={ZAHL}>{formatiereBetrag(z.betrag)}</td>
                </tr>
              ))}
            </Tabelle>
          )}
          {daten.nicht_berechnet > 0 && (
            <p className="kern-body kern-body--small">
              {ohneBerechnung(daten.nicht_berechnet)}, etwa weil Stammdaten fehlen; sie fehlen
              in der Summe.
            </p>
          )}
        </>
      )}
    </Zustand>
  );
}

// --- Status ------------------------------------------------------------------------------------

function StatusVerteilung() {
  const { daten, fehler } = useDaten(() => api.GET("/api/verbindlichkeiten/dashboard/status"));
  return (
    <Zustand fehler={fehler}>
      {daten && (
        <>
          {daten.anzahl.length === 0 ? (
            daten.nicht_berechnet === 0 ? (
              <WidgetSatz>Noch keine Akte.</WidgetSatz>
            ) : (
              <p className="kern-body">Noch keine Akte.</p>
            )
          ) : (
            <Tabelle
              titel="Akten nach Status"
              kopf={
                <>
                  <th scope="col">Status</th>
                  <th scope="col" className={KOPF_ZAHL}>
                    Akten
                  </th>
                </>
              }
            >
              {daten.anzahl.map((s) => (
                <tr key={s.status}>
                  <th scope="row" className={ZELLE}>
                    {STATUS[s.status]}
                  </th>
                  <td className={ZAHL}>{s.anzahl}</td>
                </tr>
              ))}
            </Tabelle>
          )}
          {daten.nicht_berechnet > 0 && (
            <p className="kern-body kern-body--small">{ohneBerechnung(daten.nicht_berechnet)}.</p>
          )}
        </>
      )}
    </Zustand>
  );
}

// --- Nachwirkung -------------------------------------------------------------------------------

function Nachwirkung() {
  const { daten, fehler } = useDaten(() =>
    api.GET("/api/verbindlichkeiten/dashboard/nachwirkung"),
  );
  return (
    <Zustand fehler={fehler}>
      {daten && (
        <>
          {daten.aufgaben.length === 0 ? (
            daten.loeschdaten.length === 0 ? (
              <WidgetSatz>Keine offenen Aufgaben.</WidgetSatz>
            ) : (
              <p className="kern-body">Keine offenen Aufgaben.</p>
            )
          ) : (
            <Tabelle
              titel="Offene Nachwirkungs-Aufgaben"
              kopf={
                <>
                  <th scope="col">Aufgabe</th>
                  <th scope="col">Akte</th>
                  <th scope="col">Fällig ab</th>
                </>
              }
            >
              {daten.aufgaben.map((a) => (
                <tr key={`${a.akte.id}-${a.typ}`}>
                  <td className={ZELLE}>
                    {AUFGABE[a.typ]} ({a.norm}){a.information ? ", Information" : ""}
                  </td>
                  <td className={ZELLE} data-spalte="Akte">
                    <AkteLink akte={a.akte} />
                  </td>
                  <td className={ZELLE} data-spalte="Fällig ab">
                    {formatiereDatum(a.faellig_ab)}
                  </td>
                </tr>
              ))}
            </Tabelle>
          )}
          {daten.loeschdaten.length > 0 && (
            <Tabelle
              erklaerung="Löschdaten im Schuldnerverzeichnis"
              kopf={
                <>
                  <th scope="col">Akte</th>
                  <th scope="col">Gelöscht am</th>
                </>
              }
            >
              {daten.loeschdaten.map((l) => (
                <tr key={`${l.akte.id}-${l.tag}`}>
                  <td className={ZELLE}>
                    <AkteLink akte={l.akte} />
                  </td>
                  <td className={ZELLE} data-spalte="Gelöscht am">
                    {formatiereDatum(l.tag)} ({l.norm})
                  </td>
                </tr>
              ))}
            </Tabelle>
          )}
        </>
      )}
    </Zustand>
  );
}

// --- Wiedervorlagen ----------------------------------------------------------------------------

/** Tage bis zur Fälligkeit als Text; nach dem Tag als „seit … Tagen“. */
function bisFaellig(tage: number): string {
  if (tage === 0) return "heute";
  if (tage === 1) return "noch 1 Tag";
  if (tage > 1) return `noch ${tage} Tage`;
  return tage === -1 ? "seit 1 Tag" : `seit ${-tage} Tagen`;
}

/** So viele Wiedervorlagen zeigt das Widget, bis die Person alle aufklappt (Kap. 10). */
export const WIEDERVORLAGEN_ZUERST = 10;

function Wiedervorlagen() {
  const { daten, fehler } = useDaten(() =>
    api.GET("/api/verbindlichkeiten/dashboard/wiedervorlagen"),
  );
  const [alle, setAlle] = useState(false);
  const knopf = useRef<HTMLButtonElement>(null);
  const tabelle = useId();
  // Nach dem Zuklappen rückt der Knopf nach oben; er behält den Fokus und bleibt im Blick.
  useEffect(() => {
    if (!alle && document.activeElement === knopf.current) {
      knopf.current?.scrollIntoView?.({ block: "nearest" });
    }
  }, [alle]);
  if (!daten) {
    return <Zustand fehler={fehler}>{null}</Zustand>;
  }
  if (daten.length === 0) {
    return <WidgetSatz>Keine offenen Wiedervorlagen.</WidgetSatz>;
  }
  const sichtbar = alle ? daten : daten.slice(0, WIEDERVORLAGEN_ZUERST);
  return (
    <>
      <Tabelle
        id={tabelle}
        titel="Offene Wiedervorlagen, überfällige oben;"
        erklaerung="eingetragen, keine berechneten Fristen"
        kopf={
          <>
            <th scope="col">Stand</th>
            <th scope="col">Wiedervorlage</th>
            <th scope="col">Akte oder Gläubiger</th>
            <th scope="col">Fällig am</th>
          </>
        }
      >
        {sichtbar.map((w) => (
          <tr key={w.id}>
            <td className={ZELLE}>
              <StandBadge stand={w.stand} />
            </td>
            <td className={ZELLE}>
              <EineZeile text={w.betreff} />
              <span className="fm-zeile fm-nebenangabe">
                {WIEDERVORLAGEKATEGORIE[w.kategorie]}
              </span>
            </td>
            <td className={ZELLE} data-spalte="Akte oder Gläubiger">
              {w.akte ? (
                <VerweisZweizeilig
                  ziel={`#/akten/${w.akte.id}`}
                  name={w.akte.glaeubiger_name}
                  zusatz={w.akte.aktenzeichen}
                />
              ) : (
                <VerweisZweizeilig
                  ziel={`#/glaeubiger/${w.glaeubiger.id}`}
                  name={w.glaeubiger.name}
                  zusatz="am Gläubiger"
                />
              )}
            </td>
            <td className={ZELLE} data-spalte="Fällig am">
              <span className="fm-ungetrennt">{formatiereDatum(w.faellig_am)},</span>{" "}
              <span className="fm-ungetrennt">{bisFaellig(w.tage_bis)}</span>
            </td>
          </tr>
        ))}
      </Tabelle>
      {daten.length > WIEDERVORLAGEN_ZUERST && (
        <p>
          <button
            ref={knopf}
            type="button"
            className="kern-btn kern-btn--tertiary"
            aria-expanded={alle}
            aria-controls={tabelle}
            onClick={() => setAlle(!alle)}
          >
            <span className="kern-label">
              {alle ? "Weniger anzeigen" : `Alle ${daten.length} anzeigen`}
            </span>
          </button>
        </p>
      )}
    </>
  );
}

registriereWidget("verbindlichkeiten.restschuld", Restschuld);
registriereWidget("verbindlichkeiten.fristen", Fristen);
registriereWidget("verbindlichkeiten.raten", Raten);
registriereWidget("verbindlichkeiten.zinszuwachs", Zinszuwachs);
registriereWidget("verbindlichkeiten.status", StatusVerteilung);
registriereWidget("verbindlichkeiten.nachwirkung", Nachwirkung);
registriereWidget("verbindlichkeiten.wiedervorlagen", Wiedervorlagen);
