// SPDX-License-Identifier: AGPL-3.0-or-later
// Dashboard-Widgets des Moduls Verbindlichkeiten (Fachkonzept Kap. 10). Jedes Widget fragt
// seine Daten selbst ab und zeigt sie als Tabelle; Farben stehen immer auch als Text da.
// Der Import dieser Datei registriert die Komponenten beim Kern.
import { useEffect, useState, type ReactNode } from "react";

import { api, fehlertext, type Schemas } from "../../kern/api/client";
import { registriereWidget } from "../../kern/dashboard/register";
import { formatiereDatum } from "../../kern/datum";
import { formatiereBetrag } from "../../kern/geld";
import { Meldung } from "../../kern/Meldung";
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
  return <>{children ?? <p className="kern-body">Lädt …</p>}</>;
}

function AkteLink({ akte }: { akte: Schemas["AkteVerweis"] }) {
  return (
    <a className="kern-link" href={`#/akten/${akte.id}`}>
      {/* Ein Element im Link: Als Flex-Container (stil.css, Zielgröße) stellte er Name und
          Aktenzeichen sonst nebeneinander statt im Fließtext. */}
      <span>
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
  kopf,
  children,
}: {
  titel: string;
  kopf: ReactNode;
  children: ReactNode;
}) {
  return (
    <div className="kern-table-responsive">
      <table className="kern-table">
        <caption className="kern-title">{titel}</caption>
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

const AMPEL: Record<Schemas["Ampel"], [string, string]> = {
  rot: ["Rot", "kern-badge--danger"],
  gelb: ["Gelb", "kern-badge--warning"],
  gruen: ["Grün", "kern-badge--success"],
};

function Fristen() {
  const { daten, fehler } = useDaten(() => api.GET("/api/verbindlichkeiten/dashboard/fristen"));
  return (
    <Zustand fehler={fehler}>
      {daten &&
        (daten.length === 0 ? (
          <p className="kern-body">Keine anstehenden Fristen.</p>
        ) : (
          <Tabelle
            titel="Nächste Fristen; Notfristen stehen immer oben"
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
              const [wort, klasse] = AMPEL[e.ampel];
              return (
                <tr key={`${e.akte.id}-${e.frist.name}-${e.frist.ende}`}>
                  <td className={ZELLE}>
                    <span className={`kern-badge ${klasse}`}>
                      <span className="kern-label">{wort}</span>
                    </span>
                  </td>
                  <td className={ZELLE}>
                    {e.frist.name} ({FRISTART[e.frist.art]}, {e.frist.norm})
                  </td>
                  <td className={ZELLE}>
                    <AkteLink akte={e.akte} />
                  </td>
                  <td className={ZELLE}>
                    {formatiereDatum(e.frist.ende)},{" "}
                    {e.tage_bis === 0
                      ? "heute"
                      : e.tage_bis === 1
                        ? "noch 1 Tag"
                        : `noch ${e.tage_bis} Tage`}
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
          // Vorschlag für den Wortlaut, den Henry entscheidet (M9b).
          <p className="kern-body">
            Keine Akte mit Zahlungen, laufendem Ratenplan oder vereinbartem Vergleich mit Rate.
          </p>
        ) : (
          <Tabelle
            titel="Fortschritt je Akte: Anteil des Gezahlten an Gezahltem und Restschuld"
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
                <td className={ZAHL}>
                  {formatiereBetrag(r.gezahlt)}
                  <span className="fm-zeile fm-fortschritt">
                    <progress max={100} value={r.fortschritt} aria-hidden="true" />{" "}
                    <span>{r.fortschritt} %</span>
                  </span>
                </td>
                <td className={ZAHL}>{formatiereBetrag(r.restschuld)}</td>
                <td className={ZAHL}>
                  {r.laufende_rate && formatiereBetrag(r.laufende_rate)}
                  {!r.laufende_rate && !r.vergleichsrate && "–"}
                  {r.vergleichsrate && (
                    // Vorschlag für den Wortlaut, den Henry entscheidet (M9b).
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
          {daten.je_akte.length > 0 && (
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
            <p className="kern-body">Noch keine Akte.</p>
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
            <p className="kern-body">Keine offenen Aufgaben.</p>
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
                  <td className={ZELLE}>
                    <AkteLink akte={a.akte} />
                  </td>
                  <td className={ZELLE}>{formatiereDatum(a.faellig_ab)}</td>
                </tr>
              ))}
            </Tabelle>
          )}
          {daten.loeschdaten.length > 0 && (
            <Tabelle
              titel="Löschdaten im Schuldnerverzeichnis"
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
                  <td className={ZELLE}>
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

function Wiedervorlagen() {
  const { daten, fehler } = useDaten(() =>
    api.GET("/api/verbindlichkeiten/dashboard/wiedervorlagen"),
  );
  return (
    <Zustand fehler={fehler}>
      {daten &&
        (daten.length === 0 ? (
          // Vorschlag für den Wortlaut, den Henry entscheidet (M9b): Texte dieses Widgets.
          <p className="kern-body">Keine offenen Wiedervorlagen.</p>
        ) : (
          <Tabelle
            titel="Offene Wiedervorlagen, überfällige oben; eingetragen, keine berechneten Fristen"
            kopf={
              <>
                <th scope="col">Stand</th>
                <th scope="col">Wiedervorlage</th>
                <th scope="col">Akte oder Gläubiger</th>
                <th scope="col">Fällig am</th>
              </>
            }
          >
            {daten.map((w) => (
              <tr key={w.id}>
                <td className={ZELLE}>
                  <StandBadge stand={w.stand} />
                </td>
                <td className={ZELLE}>
                  {w.betreff}
                  <span className="fm-zeile kern-body kern-body--small">
                    {WIEDERVORLAGEKATEGORIE[w.kategorie]}
                  </span>
                </td>
                <td className={ZELLE}>
                  {w.akte ? (
                    <AkteLink akte={w.akte} />
                  ) : (
                    <a className="kern-link" href={`#/glaeubiger/${w.glaeubiger.id}`}>
                      <span>{w.glaeubiger.name} (am Gläubiger)</span>
                    </a>
                  )}
                </td>
                <td className={ZELLE}>
                  {formatiereDatum(w.faellig_am)}, {bisFaellig(w.tage_bis)}
                </td>
              </tr>
            ))}
          </Tabelle>
        ))}
    </Zustand>
  );
}

registriereWidget("verbindlichkeiten.restschuld", Restschuld);
registriereWidget("verbindlichkeiten.fristen", Fristen);
registriereWidget("verbindlichkeiten.raten", Raten);
registriereWidget("verbindlichkeiten.zinszuwachs", Zinszuwachs);
registriereWidget("verbindlichkeiten.status", StatusVerteilung);
registriereWidget("verbindlichkeiten.nachwirkung", Nachwirkung);
registriereWidget("verbindlichkeiten.wiedervorlagen", Wiedervorlagen);
