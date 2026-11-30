// SPDX-License-Identifier: AGPL-3.0-or-later
// Ein Importlauf (Fachkonzept Kap. 8): Zahlungskandidaten, Duplikate, Abschluss. Die Zuordnung
// zu Akten macht ein Modul; der Kern bietet dafür nur einen Platz (``zuordnung``) und kennt das
// Modul nicht.
import { useCallback, useEffect, useState, type ReactNode } from "react";

import { api, fehlertext, type Schemas } from "../api/client";
import { formatiereDatum } from "../datum";
import { formatiereBetrag } from "../geld";
import { Meldung } from "../Meldung";
import { FORMAT, WERTSTELLUNG_AUS, ZEILENSTATUS, formatiereZeitpunkt } from "./texte";

type Zuordnung = (offen: Schemas["ZeileAusgabe"][], neuLaden: () => void) => ReactNode;

export function Lauf({ id, zuordnung }: { id: string; zuordnung?: Zuordnung }) {
  const [lauf, setLauf] = useState<Schemas["LaufAusgabe"] | null>(null);
  const [fehler, setFehler] = useState<string | null>(null);

  const lade = useCallback(() => {
    void api
      .GET("/api/import/laeufe/{lauf_id}", { params: { path: { lauf_id: id } } })
      .then(({ data, error }) => {
        if (error) {
          setFehler(fehlertext(error));
        } else {
          setLauf(data);
        }
      });
  }, [id]);
  useEffect(lade, [lade]);

  async function abschliessen() {
    const { data, error } = await api.POST("/api/import/laeufe/{lauf_id}/abschluss", {
      params: { path: { lauf_id: id } },
    });
    if (error || !data) {
      setFehler(fehlertext(error));
      return;
    }
    setLauf(data);
  }

  if (lauf === null) {
    return fehler ? <Meldung art="danger">{fehler}</Meldung> : <p className="kern-body">Lädt …</p>;
  }
  const offen = lauf.zeilen.filter((zeile) => zeile.status === "offen");
  return (
    <section className="kern-stack">
      <p className="kern-body">
        <a className="kern-link" href="#/importe">
          Zurück zu den Importen
        </a>
      </p>
      <h1 className="kern-heading-large">Import vom {formatiereZeitpunkt(lauf.angelegt_am)}</h1>
      {fehler && <Meldung art="danger">{fehler}</Meldung>}
      <dl className="kern-description-list">
        <div className="kern-description-list-item">
          <dt className="kern-description-list-item__key">Format</dt>
          <dd className="kern-description-list-item__value">
            {FORMAT[lauf.format]}
            {lauf.profil_name ? ` (${lauf.profil_name})` : ""}
          </dd>
        </div>
        <div className="kern-description-list-item">
          <dt className="kern-description-list-item__key">Wertstellung aus</dt>
          <dd className="kern-description-list-item__value">
            {WERTSTELLUNG_AUS[lauf.wertstellung_aus]}
          </dd>
        </div>
        <div className="kern-description-list-item">
          <dt className="kern-description-list-item__key">Umsätze in der Datei</dt>
          <dd className="kern-description-list-item__value">
            {lauf.umsaetze_gelesen}, davon {lauf.zeilen.length}{" "}
            {lauf.zeilen.length === 1 ? "Belastung" : "Belastungen"} übernommen
          </dd>
        </div>
        <div className="kern-description-list-item">
          <dt className="kern-description-list-item__key">Stand</dt>
          <dd className="kern-description-list-item__value">
            {lauf.abgeschlossen_am
              ? `Abgeschlossen am ${formatiereZeitpunkt(lauf.abgeschlossen_am)}`
              : "Offen"}
          </dd>
        </div>
      </dl>

      {lauf.zeilen.length === 0 ? (
        <p className="kern-body">Keine Belastungen.</p>
      ) : (
        <div className="kern-table-responsive">
          <table className="kern-table">
            <caption className="kern-title">Belastungen in der Reihenfolge der Datei</caption>
            <thead className="kern-table__header">
              <tr>
                <th scope="col">Nr.</th>
                <th scope="col">Wertstellung</th>
                <th scope="col" className="kern-table__header--numeric">
                  Betrag
                </th>
                <th scope="col">Empfänger</th>
                <th scope="col">Verwendungszweck</th>
                <th scope="col">Stand</th>
              </tr>
            </thead>
            <tbody className="kern-table__body">
              {lauf.zeilen.map((zeile) => (
                <tr key={zeile.id}>
                  <td className="kern-table__cell">{zeile.position}</td>
                  <td className="kern-table__cell">{formatiereDatum(zeile.datum)}</td>
                  <td className="kern-table__cell kern-table__cell--numeric">
                    {formatiereBetrag(zeile.betrag)}
                  </td>
                  <td className="kern-table__cell">{zeile.gegen_name ?? zeile.gegen_iban ?? "–"}</td>
                  <td className="kern-table__cell">{zeile.verwendungszweck}</td>
                  <td className="kern-table__cell">
                    {ZEILENSTATUS[zeile.status]}
                    {zeile.duplikat ? ", mögliches Duplikat" : ""}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}

      {!lauf.abgeschlossen_am && offen.length > 0 && zuordnung?.(offen, lade)}

      {!lauf.abgeschlossen_am && (
        <section className="kern-stack" aria-labelledby="abschluss">
          <h2 className="kern-heading-medium" id="abschluss">
            Import abschließen
          </h2>
          <p className="kern-body">
            Beim Abschluss werden alle Zeilen verworfen, die nicht gebucht sind. Spätestens 7 Tage
            nach dem Hochladen wird der Import automatisch abgeschlossen.
          </p>
          <div>
            <button
              type="button"
              className="kern-btn kern-btn--secondary"
              onClick={() => void abschliessen()}
            >
              <span className="kern-label">Import abschließen</span>
            </button>
          </div>
        </section>
      )}
    </section>
  );
}
