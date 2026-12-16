// SPDX-License-Identifier: AGPL-3.0-or-later
// Titel einer Akte (Fachkonzept Kap. 4.5, E-59). Ein Titel ist eine Angabe des Nutzers: Art,
// Stelle, Land, Aktenzeichen, Tag des Erlasses und ob er vorliegt oder der Gläubiger ihn nur
// behauptet. Zustellung und Rechtskraft bleiben Ereignisse und verweisen optional auf ihren
// Titel; einen Titel, auf den ein Ereignis verweist, lehnt die Schnittstelle zu löschen ab.
import { useState, type FormEvent } from "react";

import { api, fehlertext, type Schemas } from "../../kern/api/client";
import { BUNDESLAENDER } from "../../kern/Einrichtung";
import { formatiereDatum } from "../../kern/datum";
import { Meldung } from "../../kern/Meldung";
import { ZEILE } from "./Glaeubiger";
import { NACHWEIS, TITELART } from "./texte";

type Detail = Schemas["AkteDetail"];
type Titelausgabe = Schemas["TitelAusgabe"];
type Titeleingabe = Schemas["TitelEingabe"];
type Titelart = Schemas["Titelart"];
type Nachweis = Schemas["Nachweis"];

/** Ereignisse, die auf einen Titel verweisen dürfen (wie ``TITEL_EREIGNISSE`` im Backend). */
export const TITEL_EREIGNISSE: ReadonlySet<Schemas["Ereignistyp"]> = new Set([
  "zustellung_vollstreckungsbescheid",
  "zustellung_urteil",
  "zustellung_kostenfestsetzungsbeschluss",
  "rechtskraft",
  "errichtung_titel",
]);

/** Ein Titel in einer Zeile: Art, Stelle und Aktenzeichen. */
export function titelText(t: Titelausgabe): string {
  return `${TITELART[t.art]} · ${t.stelle} · ${t.aktenzeichen}`;
}

const LEER: Titeleingabe = {
  art: "vollstreckungsbescheid",
  stelle: "",
  land: null,
  aktenzeichen: "",
  erlassen_am: null,
  nachweis: "liegt_vor",
};

function eingabeAus(t: Titelausgabe): Titeleingabe {
  const { id: _id, ...angaben } = t;
  return angaben;
}

function TitelFormular({
  akteId,
  titel,
  fertig,
  abbrechen,
}: {
  akteId: string;
  titel?: Titelausgabe;
  fertig: () => void;
  abbrechen?: () => void;
}) {
  const [angaben, setAngaben] = useState<Titeleingabe>(titel ? eingabeAus(titel) : LEER);
  const [fehler, setFehler] = useState<string | null>(null);
  const praefix = titel ? `t-${titel.id}` : "t-neu";
  const aufgabe = titel ? "Titel speichern" : "Titel hinzufügen";

  function setze<K extends keyof Titeleingabe>(feld: K, wert: Titeleingabe[K]) {
    setAngaben((alt) => ({ ...alt, [feld]: wert }));
  }

  async function absenden(ereignis: FormEvent) {
    ereignis.preventDefault();
    const { error } = titel
      ? await api.PUT("/api/verbindlichkeiten/akten/{akte_id}/titel/{titel_id}", {
          params: { path: { akte_id: akteId, titel_id: titel.id } },
          body: angaben,
        })
      : await api.POST("/api/verbindlichkeiten/akten/{akte_id}/titel", {
          params: { path: { akte_id: akteId } },
          body: angaben,
        });
    if (error) {
      setFehler(fehlertext(error));
      return;
    }
    setFehler(null);
    if (!titel) setAngaben(LEER);
    fertig();
  }

  return (
    <form onSubmit={(e) => void absenden(e)} className="kern-stack" aria-label={aufgabe}>
      {fehler && <Meldung art="danger">{fehler}</Meldung>}
      <div className="fm-formular">
        <div className="kern-form-input">
          <label className="kern-label" htmlFor={`${praefix}-art`}>
            Art
          </label>
          <div className="kern-form-input__select-wrapper">
            <select
              id={`${praefix}-art`}
              className="kern-form-input__select"
              value={angaben.art}
              onChange={(e) => setze("art", e.target.value as Titelart)}
            >
              {Object.entries(TITELART).map(([schluessel, name]) => (
                <option key={schluessel} value={schluessel}>
                  {name}
                </option>
              ))}
            </select>
          </div>
        </div>
        <div className="kern-form-input">
          {/* Vorschlag für den Wortlaut, den Henry entscheidet (M9b). */}
          <label className="kern-label" htmlFor={`${praefix}-stelle`}>
            Gericht oder Behörde
          </label>
          <input
            id={`${praefix}-stelle`}
            className="kern-form-input__input"
            required
            maxLength={ZEILE}
            value={angaben.stelle}
            onChange={(e) => setze("stelle", e.target.value)}
          />
        </div>
        <div className="kern-form-input">
          <label className="kern-label" htmlFor={`${praefix}-land`}>
            Land <span className="kern-label__optional">(optional)</span>
          </label>
          <div className="kern-form-input__select-wrapper">
            <select
              id={`${praefix}-land`}
              className="kern-form-input__select"
              value={angaben.land ?? ""}
              onChange={(e) => setze("land", e.target.value || null)}
            >
              {/* Vorschlag für den Wortlaut, den Henry entscheidet (M9b). */}
              <option value="">nicht angegeben</option>
              {BUNDESLAENDER.map(([kuerzel, name]) => (
                <option key={kuerzel} value={kuerzel}>
                  {name}
                </option>
              ))}
            </select>
          </div>
        </div>
        <div className="kern-form-input">
          {/* Vorschlag für den Wortlaut, den Henry entscheidet (M9b). */}
          <label className="kern-label" htmlFor={`${praefix}-zeichen`}>
            Aktenzeichen des Titels
          </label>
          <input
            id={`${praefix}-zeichen`}
            className="kern-form-input__input"
            required
            maxLength={ZEILE}
            value={angaben.aktenzeichen}
            onChange={(e) => setze("aktenzeichen", e.target.value)}
          />
        </div>
        <div className="kern-form-input">
          {/* Vorschlag für den Wortlaut, den Henry entscheidet (M9b). */}
          <label className="kern-label" htmlFor={`${praefix}-erlassen`}>
            Erlassen am <span className="kern-label__optional">(optional)</span>
          </label>
          <input
            id={`${praefix}-erlassen`}
            type="date"
            className="kern-form-input__input"
            value={angaben.erlassen_am ?? ""}
            onChange={(e) => setze("erlassen_am", e.target.value || null)}
          />
        </div>
        <div className="kern-form-input">
          {/* Vorschlag für den Wortlaut, den Henry entscheidet (M9b). */}
          <label className="kern-label" htmlFor={`${praefix}-nachweis`}>
            Nachweis
          </label>
          <div className="kern-form-input__select-wrapper">
            <select
              id={`${praefix}-nachweis`}
              className="kern-form-input__select"
              value={angaben.nachweis}
              onChange={(e) => setze("nachweis", e.target.value as Nachweis)}
            >
              <option value="liegt_vor">Der Titel liegt mir vor</option>
              <option value="behauptet">Der Gläubiger behauptet ihn nur</option>
            </select>
          </div>
        </div>
        <div className="fm-formular__absenden">
          <button type="submit" className="kern-btn kern-btn--primary">
            <span className="kern-label">{aufgabe}</span>
          </button>
          {abbrechen && (
            <>
              {" "}
              <button type="button" className="kern-btn kern-btn--secondary" onClick={abbrechen}>
                <span className="kern-label">Abbrechen</span>
              </button>
            </>
          )}
        </div>
      </div>
    </form>
  );
}

/** Weitere Angaben eines Titels in einer Zeile: Erlass, Land. */
function nebenText(t: Titelausgabe): string {
  const land = BUNDESLAENDER.find(([kuerzel]) => kuerzel === t.land)?.[1];
  return [t.erlassen_am ? `erlassen am ${formatiereDatum(t.erlassen_am)}` : null, land]
    .filter(Boolean)
    .join(" · ");
}

export function Titel({ akte, fertig }: { akte: Detail; fertig: () => void }) {
  const [fehler, setFehler] = useState<string | null>(null);
  const [inArbeit, setInArbeit] = useState<string | null>(null);
  const bearbeiten = akte.stufe !== "lesen";

  async function loesche(titelId: string) {
    const { error } = await api.DELETE("/api/verbindlichkeiten/akten/{akte_id}/titel/{titel_id}", {
      params: { path: { akte_id: akte.id, titel_id: titelId } },
    });
    setFehler(error ? fehlertext(error) : null);
    fertig();
  }

  return (
    <section aria-labelledby="titel" className="kern-stack">
      {/* Vorschlag für den Wortlaut, den Henry entscheidet (M9b): Überschrift und Texte. */}
      <h2 className="kern-heading-medium" id="titel">
        Titel
      </h2>
      {fehler && <Meldung art="danger">{fehler}</Meldung>}
      {akte.titel.length === 0 ? (
        <p className="kern-body">Noch kein Titel erfasst.</p>
      ) : (
        <ul className="kern-list" aria-labelledby="titel">
          {akte.titel.map((t) => (
            <li key={t.id}>
              {inArbeit === t.id ? (
                <TitelFormular
                  akteId={akte.id}
                  titel={t}
                  fertig={() => {
                    setInArbeit(null);
                    fertig();
                  }}
                  abbrechen={() => setInArbeit(null)}
                />
              ) : (
                <>
                  <span className="kern-body">
                    <strong>{titelText(t)}</strong>
                    {nebenText(t) && ` · ${nebenText(t)}`}
                  </span>{" "}
                  {t.nachweis === "behauptet" ? (
                    <span className="kern-badge kern-badge--warning">
                      <span className="kern-label">{NACHWEIS.behauptet}</span>
                    </span>
                  ) : (
                    <span className="kern-badge kern-badge--success">
                      <span className="kern-label">{NACHWEIS.liegt_vor}</span>
                    </span>
                  )}
                  {bearbeiten && (
                    <>
                      {" "}
                      <button
                        type="button"
                        className="kern-btn kern-btn--tertiary"
                        aria-label={`Titel ${t.aktenzeichen} ändern`}
                        onClick={() => setInArbeit(t.id)}
                      >
                        <span className="kern-label">Ändern</span>
                      </button>{" "}
                      <button
                        type="button"
                        className="kern-btn kern-btn--tertiary"
                        aria-label={`Titel ${t.aktenzeichen} löschen`}
                        onClick={() => void loesche(t.id)}
                      >
                        <span className="kern-label">Löschen</span>
                      </button>
                    </>
                  )}
                </>
              )}
            </li>
          ))}
        </ul>
      )}
      {akte.titel.some((t) => t.nachweis === "behauptet") && (
        <p className="kern-body kern-body--small">
          Einen behaupteten Titel hast du nicht gesehen. Liegt er dir vor, ändere den Nachweis.
        </p>
      )}
      {bearbeiten && inArbeit === null && <TitelFormular akteId={akte.id} fertig={fertig} />}
    </section>
  );
}
