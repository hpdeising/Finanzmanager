// SPDX-License-Identifier: AGPL-3.0-or-later
// Festschreibung einer Akte (Fachkonzept Kap. 4.5, 5.2 Schritt 7; E-25 bis E-28): Zinsen,
// Anrechnung und Erlass werden bis zum Stichtag gebucht, die Konten der Akte bis dahin gesperrt.
// Der Stichtag liegt nach dem der vorigen Festschreibung und höchstens auf dem Vortag. Was danach
// im festgeschriebenen Zeitraum noch geändert wird, gleicht die nächste Festschreibung mit einer
// Korrekturbuchung aus; Buchungen einer Festschreibung werden nie storniert. Eine mit Stand
// übernommene Akte wird erst festgeschrieben, wenn sie vollständig ist (E-65).
import { useCallback, useEffect, useState, type FormEvent } from "react";

import { api, fehlertext, type Schemas } from "../../kern/api/client";
import { formatiereDatum, formatiereZeitpunkt, heute } from "../../kern/datum";
import { formatiereBetrag } from "../../kern/geld";
import { Meldung } from "../../kern/Meldung";
import { FESTSCHREIBUNGSART } from "./texte";

type Ausgabe = Schemas["FestschreibungAusgabe"];
type Buchung = Schemas["FestschreibungsbuchungAusgabe"];

/** Tag nach ``text`` (YYYY-MM-DD), ohne Zeitzone gerechnet. */
export function tagDanach(text: string): string {
  const [jahr, monat, tag] = text.split("-").map(Number);
  const datum = new Date(Date.UTC(jahr ?? 0, (monat ?? 1) - 1, (tag ?? 1) + 1));
  return datum.toISOString().slice(0, 10);
}

/** Vortag von heute, der späteste mögliche Stichtag (E-25). */
export function vortag(): string {
  const [jahr, monat, tag] = heute().split("-").map(Number);
  const datum = new Date(Date.UTC(jahr ?? 0, (monat ?? 1) - 1, (tag ?? 1) - 1));
  return datum.toISOString().slice(0, 10);
}

/** Zeitraum einer Festschreibung als Text: ohne vorige alles bis zum Stichtag (Kap. 4.5). */
export function zeitraumText(f: Pick<Ausgabe, "stichtag" | "vorige">): string {
  return f.vorige
    ? `${formatiereDatum(tagDanach(f.vorige))} bis ${formatiereDatum(f.stichtag)}`
    : `bis ${formatiereDatum(f.stichtag)}`;
}

function buchungText(b: Buchung): string {
  return b.text ?? FESTSCHREIBUNGSART[b.art];
}

/** Soll positiv, Haben negativ (Kap. 4.1); getrennt in zwei Spalten, ohne Vorzeichen. */
function sollHaben(betrag: string): [string, string] {
  return betrag.startsWith("-")
    ? ["", formatiereBetrag(betrag.slice(1))]
    : [formatiereBetrag(betrag), ""];
}

function Buchungen({ eintrag }: { eintrag: Ausgabe }) {
  if (eintrag.buchungen.length === 0) {
    return <p className="kern-body">In diesem Zeitraum war nichts zu buchen.</p>;
  }
  return (
    <div className="kern-table-responsive">
      <table className="kern-table">
        <caption className="kern-sr-only">Buchungen {zeitraumText(eintrag)}</caption>
        <thead className="kern-table__header">
          <tr>
            <th scope="col">Buchung</th>
            <th scope="col">Konto</th>
            <th scope="col" className="kern-table__header--numeric">
              Soll
            </th>
            <th scope="col" className="kern-table__header--numeric">
              Haben
            </th>
          </tr>
        </thead>
        {eintrag.buchungen.map((b, i) => (
          <tbody key={i} className="kern-table__body">
            {b.posten.map((p, j) => {
              const [soll, haben] = sollHaben(p.betrag);
              return (
                <tr key={j}>
                  {j === 0 && (
                    <th scope="rowgroup" rowSpan={b.posten.length} className="kern-table__cell">
                      {buchungText(b)}
                      {b.korrigiert && (
                        <>
                          {" "}
                          <span className="kern-badge kern-badge--info">
                            <span className="kern-label">
                              Korrektur zum {formatiereDatum(b.korrigiert)}
                            </span>
                          </span>
                        </>
                      )}
                    </th>
                  )}
                  <td className="kern-table__cell">{p.konto}</td>
                  <td className="kern-table__cell kern-table__cell--numeric">{soll}</td>
                  <td className="kern-table__cell kern-table__cell--numeric">{haben}</td>
                </tr>
              );
            })}
          </tbody>
        ))}
      </table>
    </div>
  );
}

/**
 * Festschreibungen der Akte mit ihren Buchungen und die Aktion „Festschreiben“ ab Stufe
 * „bearbeiten“. ``sperre`` nennt den Grund, aus dem die Akte noch nicht festgeschrieben werden
 * kann; die Schnittstelle prüft das ebenso.
 */
export function Festschreibungen({
  akteId,
  bearbeiten,
  sperre,
  fertig,
}: {
  akteId: string;
  bearbeiten: boolean;
  sperre: string | null;
  fertig: () => void;
}) {
  const [eintraege, setEintraege] = useState<Ausgabe[] | null>(null);
  const [fehler, setFehler] = useState<string | null>(null);
  const [offen, setOffen] = useState(false);
  const [stichtag, setStichtag] = useState(vortag);
  const [gebucht, setGebucht] = useState<string | null>(null);

  const lade = useCallback(() => {
    void api
      .GET("/api/verbindlichkeiten/akten/{akte_id}/festschreibungen", {
        params: { path: { akte_id: akteId } },
      })
      .then(({ data, error }) => {
        if (error || !data) {
          setFehler(fehlertext(error));
          return;
        }
        setEintraege(data);
      });
  }, [akteId]);
  useEffect(lade, [lade]);

  async function festschreiben(ereignis: FormEvent) {
    ereignis.preventDefault();
    const { error } = await api.POST("/api/verbindlichkeiten/akten/{akte_id}/festschreibungen", {
      params: { path: { akte_id: akteId } },
      body: { stichtag },
    });
    if (error) {
      setFehler(fehlertext(error));
      return;
    }
    setFehler(null);
    setOffen(false);
    setGebucht(stichtag);
    lade();
    fertig();
  }

  const letzte = eintraege && eintraege.length > 0 ? eintraege[eintraege.length - 1] : null;

  return (
    <section aria-labelledby="festschreibungen" className="kern-stack">
      <h2 className="kern-heading-medium" id="festschreibungen">
        Festschreibungen
      </h2>
      {gebucht && <Meldung art="success">Festgeschrieben bis {formatiereDatum(gebucht)}.</Meldung>}
      {fehler && <Meldung art="danger">{fehler}</Meldung>}
      {eintraege === null ? (
        !fehler && <p className="kern-body">Lädt …</p>
      ) : eintraege.length === 0 ? (
        <p className="kern-body">Diese Akte ist noch nicht festgeschrieben.</p>
      ) : (
        eintraege.map((f) => (
          <div key={f.id} className="kern-stack">
            <h3 className="kern-heading-small">Zeitraum {zeitraumText(f)}</h3>
            <p className="kern-body">Festgeschrieben am {formatiereZeitpunkt(f.erfasst_am)}.</p>
            <Buchungen eintrag={f} />
          </div>
        ))
      )}
      {bearbeiten &&
        (sperre ? (
          <Meldung art="info">{sperre}</Meldung>
        ) : offen ? (
          <form
            onSubmit={(e) => void festschreiben(e)}
            className="kern-stack"
            aria-label="Festschreiben"
          >
            {/* Vorschlag, noch nicht freigegeben. */}
            <p className="kern-body">
              Festschreiben bucht Zinsen, Anrechnung und Erlass bis zum Stichtag und sperrt diesen
              Zeitraum. Das lässt sich nicht rückgängig machen. Was du danach im Zeitraum noch
              änderst, gleicht die nächste Festschreibung mit einer Korrekturbuchung aus.
            </p>
            <div className="kern-form-input">
              <label className="kern-label" htmlFor="festschreibung-stichtag">
                Stichtag
              </label>
              <div className="kern-hint" id="festschreibung-stichtag-hinweis">
                Höchstens gestern
                {letzte ? `, nach dem ${formatiereDatum(letzte.stichtag)}` : ""}.
              </div>
              <input
                id="festschreibung-stichtag"
                type="date"
                className="kern-form-input__input"
                required
                max={vortag()}
                min={letzte ? tagDanach(letzte.stichtag) : undefined}
                aria-describedby="festschreibung-stichtag-hinweis"
                value={stichtag}
                onChange={(e) => setStichtag(e.target.value)}
              />
            </div>
            <div className="fm-formular__absenden">
              <button type="submit" className="kern-btn kern-btn--primary">
                <span className="kern-label">Bis {formatiereDatum(stichtag)} festschreiben</span>
              </button>
              <button
                type="button"
                className="kern-btn kern-btn--tertiary"
                onClick={() => setOffen(false)}
              >
                <span className="kern-label">Abbrechen</span>
              </button>
            </div>
          </form>
        ) : (
          <div>
            <button
              type="button"
              className="kern-btn kern-btn--secondary"
              onClick={() => {
                setGebucht(null);
                setOffen(true);
              }}
            >
              <span className="kern-label">Festschreiben</span>
            </button>
          </div>
        ))}
    </section>
  );
}
