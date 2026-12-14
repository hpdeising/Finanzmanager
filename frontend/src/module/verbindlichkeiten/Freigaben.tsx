// SPDX-License-Identifier: AGPL-3.0-or-later
// Wer sieht diese Akte? Freigaben und Übertragung (Fachkonzept 11.1, Rechte; E-54).
// Freigeben, Freigaben entziehen und übertragen darf nur der Eigentümer. Die Stufen sind „lesen“
// und „bearbeiten“; beim Übertragen wählt der Eigentümer seine eigene Stufe danach. Die Seite
// sagt je Betriebsart, wer die Akte sieht: In `haushalt_gemeinsam` alle, Freigaben wirken erst
// nach dem Wechsel; in `haushalt_getrennt` der Eigentümer und die Freigaben, dazu der Hinweis zur
// Grenze der Trennung (P-21). Wer nicht Eigentümer ist, liest nur seine eigene Stufe.
import { useCallback, useEffect, useState, type FormEvent } from "react";

import { api, fehlertext, type Schemas } from "../../kern/api/client";
import { GRENZE_DER_TRENNUNG } from "../../kern/Haushalt";
import { Meldung } from "../../kern/Meldung";

type Stufe = Schemas["FreigabeEingabe"]["stufe"];
type EigeneStufe = Schemas["UebertragungEingabe"]["eigene_stufe"];
type Betriebsart = Schemas["HaushaltAusgabe"]["betriebsart"];

export const STUFE: Record<Stufe, string> = { lesen: "Lesen", bearbeiten: "Bearbeiten" };

const EIGENE_STUFE: ReadonlyArray<readonly [EigeneStufe, string]> = [
  ["keine", "Keine: Du siehst die Akte danach nicht mehr."],
  ["lesen", "Lesen"],
  ["bearbeiten", "Bearbeiten"],
];

const WER_SIEHT: Record<Betriebsart, string> = {
  einzel: "Im Haushalt gibt es nur dich; niemand sonst sieht diese Akte.",
  haushalt_gemeinsam:
    "Im gemeinsamen Haushalt sehen und bearbeiten alle Personen diese Akte. Freigaben gelten " +
    "erst, wenn der Haushalt auf „getrennt“ umgestellt wird.",
  haushalt_getrennt: "Diese Akte sehen nur du und die Personen, denen du sie freigegeben hast.",
};

/** Eigene Stufe einer Akte, die einer anderen Person gehört. */
export function FremdeAkte({ stufe }: { stufe: Stufe }) {
  return (
    <p className="kern-body">
      Diese Akte gehört einer anderen Person. Du darfst sie{" "}
      {stufe === "lesen" ? "nur lesen" : "lesen und bearbeiten"}; freigeben, übertragen und löschen
      darf nur sie.
    </p>
  );
}

function Uebertragen({
  akteId,
  personen,
  uebertragen,
}: {
  akteId: string;
  personen: Schemas["BenutzerAusgabe"][];
  uebertragen: (eigeneStufe: EigeneStufe) => void;
}) {
  const [an, setAn] = useState("");
  const [eigene, setEigene] = useState<EigeneStufe>("keine");
  const [frage, setFrage] = useState(false);
  const [fehler, setFehler] = useState<string | null>(null);
  const [sendet, setSendet] = useState(false);
  const empfaenger = personen.find((p) => p.id === an)?.anmeldename ?? "";

  function fragen(ereignis: FormEvent) {
    ereignis.preventDefault();
    setFehler(null);
    setFrage(true);
  }

  async function uebertrage() {
    setSendet(true);
    const { error } = await api.POST("/api/verbindlichkeiten/akten/{akte_id}/uebertragung", {
      params: { path: { akte_id: akteId } },
      body: { an, eigene_stufe: eigene },
    });
    setSendet(false);
    setFrage(false);
    if (error) {
      setFehler(fehlertext(error));
      return;
    }
    uebertragen(eigene);
  }

  if (frage) {
    return (
      <div className="kern-stack" role="group" aria-labelledby="fg-frage">
        <h3 className="kern-heading-small" id="fg-frage">
          Akte an {empfaenger} übertragen?
        </h3>
        <p className="kern-body">
          Danach gehört die Akte {empfaenger}; freigeben, übertragen und löschen kann dann nur noch{" "}
          {empfaenger}.{" "}
          {eigene === "keine"
            ? "Du siehst die Akte danach nicht mehr."
            : `Du behältst die Stufe „${STUFE[eigene]}“.`}
        </p>
        <div className="fm-aktionen">
          <button
            type="button"
            className="kern-btn kern-btn--primary"
            disabled={sendet}
            onClick={() => void uebertrage()}
          >
            <span className="kern-label">Endgültig übertragen</span>
          </button>
          <button
            type="button"
            className="kern-btn kern-btn--secondary"
            onClick={() => setFrage(false)}
          >
            <span className="kern-label">Abbrechen</span>
          </button>
        </div>
      </div>
    );
  }
  return (
    <form onSubmit={fragen} className="kern-stack">
      <h3 className="kern-heading-small">Akte übertragen</h3>
      {fehler && <Meldung art="danger">{fehler}</Meldung>}
      <div className="kern-form-input">
        <label className="kern-label" htmlFor="fg-an">
          Neue Eigentümerin oder neuer Eigentümer
        </label>
        <div className="kern-form-input__select-wrapper">
          <select
            id="fg-an"
            className="kern-form-input__select"
            required
            value={an}
            onChange={(e) => setAn(e.target.value)}
          >
            <option value="">Bitte wählen</option>
            {personen.map((p) => (
              <option key={p.id} value={p.id}>
                {p.anmeldename}
              </option>
            ))}
          </select>
        </div>
      </div>
      <fieldset className="kern-fieldset">
        <legend className="kern-label">Deine Stufe danach</legend>
        <div className="kern-fieldset__body kern-stack">
          {EIGENE_STUFE.map(([wert, text]) => (
            <div className="kern-form-check" key={wert}>
              <input
                id={`fg-eigene-${wert}`}
                type="radio"
                name="eigene-stufe"
                className="kern-form-check__radio"
                checked={eigene === wert}
                onChange={() => setEigene(wert)}
              />
              <label className="kern-label" htmlFor={`fg-eigene-${wert}`}>
                {text}
              </label>
            </div>
          ))}
        </div>
      </fieldset>
      <div>
        <button type="submit" className="kern-btn kern-btn--secondary" disabled={sendet}>
          <span className="kern-label">Übertragen</span>
        </button>
      </div>
    </form>
  );
}

export function Freigaben({
  akteId,
  uebertragen,
}: {
  akteId: string;
  /** Die Akte gehört jetzt einer anderen Person; die eigene Stufe danach. */
  uebertragen: (eigeneStufe: EigeneStufe) => void;
}) {
  const [freigaben, setFreigaben] = useState<Schemas["FreigabeAusgabe"][]>([]);
  const [personen, setPersonen] = useState<Schemas["BenutzerAusgabe"][]>([]);
  const [betriebsart, setBetriebsart] = useState<Betriebsart | null>(null);
  const [fehler, setFehler] = useState<string | null>(null);
  const [neuFuer, setNeuFuer] = useState("");
  const [neuStufe, setNeuStufe] = useState<Stufe>("lesen");

  const lade = useCallback(async () => {
    const [liste, aktive, haushalt] = await Promise.all([
      api.GET("/api/verbindlichkeiten/akten/{akte_id}/freigaben", {
        params: { path: { akte_id: akteId } },
      }),
      api.GET("/api/benutzer"),
      api.GET("/api/haushalt"),
    ]);
    if (liste.error) {
      setFehler(fehlertext(liste.error));
    }
    setFreigaben(liste.data ?? []);
    setPersonen((aktive.data ?? []).filter((p) => !p.ich));
    setBetriebsart(haushalt.data?.betriebsart ?? null);
  }, [akteId]);

  useEffect(() => {
    void lade();
  }, [lade]);

  async function setze(benutzerId: string, stufe: Stufe) {
    const { error } = await api.PUT(
      "/api/verbindlichkeiten/akten/{akte_id}/freigaben/{benutzer_id}",
      { params: { path: { akte_id: akteId, benutzer_id: benutzerId } }, body: { stufe } },
    );
    setFehler(error ? fehlertext(error) : null);
    await lade();
  }

  async function entziehe(benutzerId: string) {
    const { error } = await api.DELETE(
      "/api/verbindlichkeiten/akten/{akte_id}/freigaben/{benutzer_id}",
      { params: { path: { akte_id: akteId, benutzer_id: benutzerId } } },
    );
    setFehler(error ? fehlertext(error) : null);
    await lade();
  }

  async function gibFrei(ereignis: FormEvent) {
    ereignis.preventDefault();
    await setze(neuFuer, neuStufe);
    setNeuFuer("");
    setNeuStufe("lesen");
  }

  const ohneFreigabe = personen.filter((p) => !freigaben.some((f) => f.benutzer_id === p.id));
  return (
    <section aria-labelledby="wer-sieht" className="kern-stack">
      <h2 className="kern-heading-medium" id="wer-sieht">
        Wer sieht diese Akte?
      </h2>
      {betriebsart && <p className="kern-body">{WER_SIEHT[betriebsart]}</p>}
      {betriebsart === "haushalt_getrennt" && <Meldung art="info">{GRENZE_DER_TRENNUNG}</Meldung>}
      {fehler && <Meldung art="danger">{fehler}</Meldung>}
      {freigaben.length > 0 && (
        <div className="kern-table-responsive">
          <table className="kern-table">
            <caption className="kern-sr-only">Freigaben der Akte</caption>
            <thead className="kern-table__header">
              <tr>
                <th scope="col">Person</th>
                <th scope="col">Stufe</th>
                <th scope="col">
                  <span className="kern-sr-only">Aktion</span>
                </th>
              </tr>
            </thead>
            <tbody className="kern-table__body">
              {freigaben.map((f) => (
                <tr key={f.benutzer_id}>
                  <th scope="row" className="kern-table__cell">
                    {f.anmeldename}
                  </th>
                  <td className="kern-table__cell">
                    <div className="kern-form-input__select-wrapper">
                      <select
                        className="kern-form-input__select"
                        aria-label={`Stufe für ${f.anmeldename}`}
                        value={f.stufe}
                        onChange={(e) => void setze(f.benutzer_id, e.target.value as Stufe)}
                      >
                        <option value="lesen">{STUFE.lesen}</option>
                        <option value="bearbeiten">{STUFE.bearbeiten}</option>
                      </select>
                    </div>
                  </td>
                  <td className="kern-table__cell">
                    <button
                      type="button"
                      className="kern-btn kern-btn--tertiary kern-btn--small"
                      aria-label={`Freigabe für ${f.anmeldename} entziehen`}
                      onClick={() => void entziehe(f.benutzer_id)}
                    >
                      <span className="kern-label">Entziehen</span>
                    </button>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
      {ohneFreigabe.length > 0 && (
        <form onSubmit={(e) => void gibFrei(e)} className="kern-stack">
          <h3 className="kern-heading-small">Freigeben</h3>
          <div className="fm-formular">
            <div className="kern-form-input">
              <label className="kern-label" htmlFor="fg-person">
                Person
              </label>
              <div className="kern-form-input__select-wrapper">
                <select
                  id="fg-person"
                  className="kern-form-input__select"
                  required
                  value={neuFuer}
                  onChange={(e) => setNeuFuer(e.target.value)}
                >
                  <option value="">Bitte wählen</option>
                  {ohneFreigabe.map((p) => (
                    <option key={p.id} value={p.id}>
                      {p.anmeldename}
                    </option>
                  ))}
                </select>
              </div>
            </div>
            <div className="kern-form-input">
              <label className="kern-label" htmlFor="fg-stufe">
                Stufe
              </label>
              <div className="kern-form-input__select-wrapper">
                <select
                  id="fg-stufe"
                  className="kern-form-input__select"
                  value={neuStufe}
                  onChange={(e) => setNeuStufe(e.target.value as Stufe)}
                >
                  <option value="lesen">{STUFE.lesen}</option>
                  <option value="bearbeiten">{STUFE.bearbeiten}</option>
                </select>
              </div>
            </div>
            <div className="fm-formular__absenden">
              <button type="submit" className="kern-btn kern-btn--secondary">
                <span className="kern-label">Freigeben</span>
              </button>
            </div>
          </div>
          <div className="kern-hint">
            „Lesen“ erlaubt, die Akte mit Berechnung, Fristen, Ereignissen und Dokumenten anzusehen
            und Schreiben als Entwurf zu erzeugen. „Bearbeiten“ erlaubt außerdem, Ereignisse,
            Zahlungen, Bestandteile und Dokumente zu erfassen und zu entfernen.
          </div>
        </form>
      )}
      {personen.length > 0 && (
        <Uebertragen akteId={akteId} personen={personen} uebertragen={uebertragen} />
      )}
    </section>
  );
}
