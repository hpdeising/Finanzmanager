// SPDX-License-Identifier: AGPL-3.0-or-later
// Vertreter und Aktenzeichen einer Akte (Fachkonzept Kap. 4.5, E-59). Der Vertreter am Stichtag
// folgt aus dem letzten Vertreterwechsel; gewechselt wird über ein Ereignis. Aktenzeichen lassen
// sich nur hinzufügen und löschen, auch an einer als irrtümlich geschlossenen Akte.
import { useState, type FormEvent } from "react";

import { api, fehlertext, type Schemas } from "../../kern/api/client";
import { Meldung } from "../../kern/Meldung";
import { ZEILE } from "./Glaeubiger";
import { STELLE, VERTRETERART } from "./texte";
import {
  KEINE_WAHL,
  VertreterFelder,
  vertreterIdAus,
  useVertreterliste,
  type VertreterWahl,
} from "./Vertreter";

type Detail = Schemas["AkteDetail"];
type Stelle = Schemas["Stelle"];

/** Wem ein Aktenzeichen gehört, in einer Zeile: die Stelle, beim Vertreter mit Namen. */
function stelleText(z: Schemas["AktenzeichenAusgabe"]): string {
  return z.vertreter ? `${STELLE[z.stelle]}: ${z.vertreter.name}` : STELLE[z.stelle];
}

function Hinzufuegen({ akteId, fertig }: { akteId: string; fertig: () => void }) {
  const [stelle, setStelle] = useState<Stelle>("glaeubiger");
  const [vertreter, setVertreter] = useState<VertreterWahl>(KEINE_WAHL);
  const [liste, nachladen] = useVertreterliste(stelle === "vertreter");
  const [zeichen, setZeichen] = useState("");
  const [fehler, setFehler] = useState<string | null>(null);

  async function absenden(ereignis: FormEvent) {
    ereignis.preventDefault();
    let vertreterId: string | null = null;
    if (stelle === "vertreter") {
      if (vertreter.wahl === "") {
        // Vorschlag für den Wortlaut, den Henry entscheidet (M9b).
        setFehler("Wähle den Vertreter, zu dem das Aktenzeichen gehört.");
        return;
      }
      const gewaehlt = await vertreterIdAus(vertreter, setVertreter, nachladen);
      if ("fehler" in gewaehlt) {
        setFehler(gewaehlt.fehler);
        return;
      }
      vertreterId = gewaehlt.id;
    }
    const { error } = await api.POST("/api/verbindlichkeiten/akten/{akte_id}/aktenzeichen", {
      params: { path: { akte_id: akteId } },
      body: { stelle, aktenzeichen: zeichen, vertreter_id: vertreterId },
    });
    if (error) {
      setFehler(fehlertext(error));
      return;
    }
    setFehler(null);
    setZeichen("");
    fertig();
  }

  return (
    <form
      onSubmit={(e) => void absenden(e)}
      className="kern-stack"
      aria-label="Aktenzeichen hinzufügen"
    >
      {fehler && <Meldung art="danger">{fehler}</Meldung>}
      <div className="fm-formular">
        <div className="kern-form-input">
          <label className="kern-label" htmlFor="az-stelle">
            Stelle
          </label>
          <div className="kern-form-input__select-wrapper">
            <select
              id="az-stelle"
              className="kern-form-input__select"
              value={stelle}
              onChange={(e) => setStelle(e.target.value as Stelle)}
            >
              {Object.entries(STELLE).map(([schluessel, titel]) => (
                <option key={schluessel} value={schluessel}>
                  {titel}
                </option>
              ))}
            </select>
          </div>
        </div>
        {stelle === "vertreter" && (
          <VertreterFelder
            id="az-vertreter"
            // Vorschlag für den Wortlaut, den Henry entscheidet (M9b).
            leer="Bitte wählen"
            liste={liste}
            wert={vertreter}
            setWert={setVertreter}
          />
        )}
        <div className="kern-form-input">
          <label className="kern-label" htmlFor="az-zeichen">
            Aktenzeichen
          </label>
          <input
            id="az-zeichen"
            className="kern-form-input__input"
            required
            maxLength={ZEILE}
            value={zeichen}
            onChange={(e) => setZeichen(e.target.value)}
          />
        </div>
        <div className="fm-formular__absenden">
          <button type="submit" className="kern-btn kern-btn--primary">
            <span className="kern-label">Aktenzeichen hinzufügen</span>
          </button>
        </div>
      </div>
    </form>
  );
}

export function VertreterUndAktenzeichen({ akte, fertig }: { akte: Detail; fertig: () => void }) {
  const [fehler, setFehler] = useState<string | null>(null);
  const bearbeiten = akte.stufe !== "lesen";

  async function loesche(aktenzeichenId: string) {
    const { error } = await api.DELETE(
      "/api/verbindlichkeiten/akten/{akte_id}/aktenzeichen/{aktenzeichen_id}",
      { params: { path: { akte_id: akte.id, aktenzeichen_id: aktenzeichenId } } },
    );
    setFehler(error ? fehlertext(error) : null);
    fertig();
  }

  return (
    <section aria-labelledby="vertreter" className="kern-stack">
      {/* Vorschlag für den Wortlaut, den Henry entscheidet (M9b): Überschrift und Texte. */}
      <h2 className="kern-heading-medium" id="vertreter">
        Vertreter und Aktenzeichen
      </h2>
      {fehler && <Meldung art="danger">{fehler}</Meldung>}
      <p className="kern-body">
        {akte.vertreter ? (
          <>
            Vertreter am Stichtag:{" "}
            <a className="kern-link" href={`#/vertreter/${akte.vertreter.id}`}>
              {akte.vertreter.name}
            </a>{" "}
            ({VERTRETERART[akte.vertreter.art]})
          </>
        ) : (
          "Kein Vertreter am Stichtag – der Gläubiger schreibt selbst."
        )}
      </p>
      <p className="kern-body kern-body--small">
        Einen neuen Vertreter oder sein Ende trägst du als Ereignis „Vertreterwechsel“ ein.
      </p>
      {akte.aktenzeichen.length === 0 ? (
        <p className="kern-body">Noch kein Aktenzeichen erfasst.</p>
      ) : (
        <ul className="kern-list" aria-labelledby="vertreter">
          {akte.aktenzeichen.map((z) => (
            <li key={z.id}>
              <span className="kern-body">
                <strong>{z.aktenzeichen}</strong> · {stelleText(z)}
              </span>
              {bearbeiten && (
                <>
                  {" "}
                  <button
                    type="button"
                    className="kern-btn kern-btn--tertiary"
                    aria-label={`Aktenzeichen ${z.aktenzeichen} löschen`}
                    onClick={() => void loesche(z.id)}
                  >
                    <span className="kern-label">Löschen</span>
                  </button>
                </>
              )}
            </li>
          ))}
        </ul>
      )}
      {bearbeiten && <Hinzufuegen akteId={akte.id} fertig={fertig} />}
    </section>
  );
}
