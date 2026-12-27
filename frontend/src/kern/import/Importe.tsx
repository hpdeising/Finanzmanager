// SPDX-License-Identifier: AGPL-3.0-or-later
// Import von Zahlungen (Fachkonzept Kap. 8): Datei hochladen, Läufe auflisten, CSV-Profile.
// Gespeichert werden nur Belastungen; die Datei selbst nie.
import { useCallback, useEffect, useState, type FormEvent } from "react";

import { api, fehlertext, type Schemas } from "../api/client";
import { Meldung } from "../Meldung";
import { Blattwahl } from "./Blattwahl";
import { CsvProfile } from "./CsvProfile";
import { ladeHoch } from "./hochladen";
import { FORMAT, WERTSTELLUNG_AUS, formatiereZeitpunkt } from "./texte";

export function Importe() {
  const [laeufe, setLaeufe] = useState<Schemas["LaufKopf"][] | null>(null);
  const [profile, setProfile] = useState<Schemas["CsvProfilAusgabe"][]>([]);
  const [datei, setDatei] = useState<File | null>(null);
  const [blatt, setBlatt] = useState<number | null>(null);
  const [format, setFormat] = useState<Schemas["Format"]>("camt053");
  const [profilId, setProfilId] = useState("");
  const [wertstellung, setWertstellung] = useState<Schemas["WertstellungAus"]>("buchungstag");
  const [fehler, setFehler] = useState<string | null>(null);

  const lade = useCallback(() => {
    void api.GET("/api/import/laeufe").then(({ data, error }) => {
      if (error) {
        setFehler(fehlertext(error));
      } else {
        setLaeufe(data);
      }
    });
    void api.GET("/api/import/csv-profile").then(({ data }) => {
      if (data) {
        setProfile(data);
      }
    });
  }, []);
  useEffect(lade, [lade]);

  async function absenden(ereignis: FormEvent) {
    ereignis.preventDefault();
    if (datei === null) {
      setFehler("Bitte eine Datei wählen.");
      return;
    }
    const { data, error } = await ladeHoch(datei, {
      dateiformat: format,
      wertstellung_aus: wertstellung,
      ...(format === "csv" ? { profil_id: profilId } : {}),
      ...(blatt === null ? {} : { blatt }),
    });
    if (error || !data) {
      setFehler(fehlertext(error));
      return;
    }
    window.location.hash = `#/importe/${data.id}`;
  }

  return (
    <section className="kern-stack">
      <h1 className="kern-heading-large">Import von Zahlungen</h1>
      <p className="kern-body">
        Lade einen Kontoauszug hoch. Übernommen werden nur Belastungen; ob und welcher Akte eine
        Zahlung zugeordnet wird, bestätigst du danach Zeile für Zeile. Die Datei selbst wird nicht
        gespeichert.
      </p>
      {fehler && <Meldung art="danger">{fehler}</Meldung>}
      <form onSubmit={(e) => void absenden(e)} className="kern-stack" aria-label="Datei hochladen">
        <div className="fm-formular">
          <div className="kern-form-input fm-feld-datei">
            <label className="kern-label" htmlFor="i-datei">
              Datei
            </label>
            <input
              id="i-datei"
              type="file"
              className="kern-form-input__input"
              required
              accept=".xml,.csv,.xlsx,.txt"
              onChange={(e) => {
                setDatei(e.target.files?.[0] ?? null);
                setBlatt(null);
              }}
            />
          </div>
          <Blattwahl id="i-blatt" datei={datei} blatt={blatt} setBlatt={setBlatt} />
          <div className="kern-form-input">
            <label className="kern-label" htmlFor="i-format">
              Format
            </label>
            <div className="kern-form-input__select-wrapper">
              <select
                id="i-format"
                className="kern-form-input__select"
                value={format}
                onChange={(e) => setFormat(e.target.value as Schemas["Format"])}
              >
                {(Object.entries(FORMAT) as [Schemas["Format"], string][]).map(([wert, name]) => (
                  <option key={wert} value={wert}>
                    {name}
                  </option>
                ))}
              </select>
            </div>
          </div>
          {format === "csv" && (
            <div className="kern-form-input">
              <label className="kern-label" htmlFor="i-profil">
                CSV-Profil
              </label>
              <div className="kern-form-input__select-wrapper">
                <select
                  id="i-profil"
                  className="kern-form-input__select"
                  required
                  value={profilId}
                  onChange={(e) => setProfilId(e.target.value)}
                >
                  <option value="">Bitte wählen</option>
                  {profile.map((profil) => (
                    <option key={profil.id} value={profil.id}>
                      {profil.name}
                    </option>
                  ))}
                </select>
              </div>
            </div>
          )}
          <div className="kern-form-input">
            <label className="kern-label" htmlFor="i-wertstellung">
              Wertstellung aus
            </label>
            <div className="kern-form-input__select-wrapper">
              <select
                id="i-wertstellung"
                className="kern-form-input__select"
                value={wertstellung}
                onChange={(e) => setWertstellung(e.target.value as Schemas["WertstellungAus"])}
              >
                {(
                  Object.entries(WERTSTELLUNG_AUS) as [Schemas["WertstellungAus"], string][]
                ).map(([wert, name]) => (
                  <option key={wert} value={wert}>
                    {name}
                  </option>
                ))}
              </select>
            </div>
          </div>
          <div className="fm-formular__absenden">
            <button type="submit" className="kern-btn kern-btn--primary">
              <span className="kern-label">Hochladen</span>
            </button>
          </div>
        </div>
      </form>

      <section className="kern-stack" aria-labelledby="laeufe">
        <h2 className="kern-heading-medium" id="laeufe">
          Bisherige Importe
        </h2>
        {laeufe === null && !fehler && <p className="kern-body">Lädt …</p>}
        {laeufe !== null && laeufe.length === 0 && (
          <p className="kern-body">Noch kein Import.</p>
        )}
        {laeufe !== null && laeufe.length > 0 && (
          <div className="kern-table-responsive">
            <table className="kern-table">
              <caption className="kern-title">Importe, der neueste zuerst</caption>
              <thead className="kern-table__header">
                <tr>
                  <th scope="col">Hochgeladen</th>
                  <th scope="col">Format</th>
                  <th scope="col" className="kern-table__header--numeric">
                    Umsätze
                  </th>
                  <th scope="col">Stand</th>
                </tr>
              </thead>
              <tbody className="kern-table__body">
                {laeufe.map((lauf) => (
                  <tr key={lauf.id}>
                    <td className="kern-table__cell">
                      <a className="kern-link" href={`#/importe/${lauf.id}`}>
                        {formatiereZeitpunkt(lauf.angelegt_am)}
                      </a>
                    </td>
                    <td className="kern-table__cell">
                      {lauf.profil_name ? `CSV oder Excel (${lauf.profil_name})` : "CAMT.053"}
                    </td>
                    <td className="kern-table__cell kern-table__cell--numeric">
                      {lauf.umsaetze_gelesen}
                    </td>
                    <td className="kern-table__cell">
                      {lauf.abgeschlossen_am ? "Abgeschlossen" : "Offen"}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </section>

      <CsvProfile profile={profile} geaendert={lade} />
    </section>
  );
}
