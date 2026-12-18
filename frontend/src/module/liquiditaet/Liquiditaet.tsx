// SPDX-License-Identifier: AGPL-3.0-or-later
// Datierte Stände der Liquidität (Fachkonzept Kap. 1.2, 4.5, E-61): was eine Person zu einem
// Stichtag zahlen könnte. Das Modul rechnet nichts und kennt keine Akte; die Werte sind Angaben
// des Nutzers. Ein Stand gehört dem, der ihn anlegt; nur er darf ihn ändern und löschen, in
// einem getrennten Haushalt sieht ihn sonst niemand. Die Notiz ist verschlüsselt (E-62).
// Vorschlag für den Wortlaut, den Henry entscheidet (M9b): alle Texte dieser Seite, auch
// Leertexte, Spalten, Hinweise und Meldungen.
import { useCallback, useEffect, useRef, useState, type FormEvent } from "react";

import { api, fehlertext, type Schemas } from "../../kern/api/client";
import { formatiereDatum } from "../../kern/datum";
import { betragAusEingabe } from "../../kern/geld";
import { Meldung } from "../../kern/Meldung";
import { betrag, eingabeAus, quote } from "./werte";

type Stand = Schemas["StandAusgabe"];
type Eingabe = Schemas["StandEingabe"];

/** Höchstlänge der Notiz wie im Backend (Zeichen). */
export const NOTIZ_LAENGE = 20_000;
export const NICHT_LESBAR = "nicht lesbar";

type Entwurf = {
  stichtag: string;
  pfaendbaresEinkommen: string;
  einmalsumme: string;
  quote: string;
  notiz: string;
};
type Bearbeitung = { id: string | null; entwurf: Entwurf; nichtLesbar: boolean };

const LEER: Entwurf = {
  stichtag: "",
  pfaendbaresEinkommen: "",
  einmalsumme: "",
  quote: "",
  notiz: "",
};

function entwurfAus(s: Stand): Entwurf {
  return {
    stichtag: s.stichtag,
    pfaendbaresEinkommen: eingabeAus(s.pfaendbares_einkommen),
    einmalsumme: eingabeAus(s.einmalsumme),
    quote: eingabeAus(s.quote_insolvenzplan),
    notiz: s.notiz ?? "",
  };
}

/** Leeres Feld → null; sonst der Text der Schnittstelle oder die Fehlermeldung. */
function wert(eingabe: string, fehler: string): { text: string | null } | { fehler: string } {
  if (eingabe.trim() === "") return { text: null };
  const text = betragAusEingabe(eingabe);
  return text === null ? { fehler } : { text };
}

function eingabe(entwurf: Entwurf): Eingabe | string {
  const einkommen = wert(
    entwurf.pfaendbaresEinkommen,
    "Das pfändbare Einkommen ist ungültig, etwa 450,00.",
  );
  if ("fehler" in einkommen) return einkommen.fehler;
  const summe = wert(entwurf.einmalsumme, "Die Einmalsumme ist ungültig, etwa 1.500,00.");
  if ("fehler" in summe) return summe.fehler;
  const anteil = wert(entwurf.quote, "Die Quote ist ungültig, etwa 10 oder 12,5.");
  if ("fehler" in anteil) return anteil.fehler;
  return {
    stichtag: entwurf.stichtag,
    pfaendbares_einkommen: einkommen.text,
    einmalsumme: summe.text,
    quote_insolvenzplan: anteil.text,
    notiz: entwurf.notiz.trim() === "" ? null : entwurf.notiz,
  };
}

function Korrektur({
  rueckfrage,
  onAendern,
  onLoeschen,
  onRueckfrage,
}: {
  rueckfrage: boolean;
  onAendern: () => void;
  onLoeschen: () => void;
  onRueckfrage: (offen: boolean) => void;
}) {
  return rueckfrage ? (
    <div className="fm-aktionen">
      <button
        type="button"
        className="kern-btn kern-btn--secondary kern-btn--small"
        onClick={onLoeschen}
      >
        <span className="kern-label">Endgültig löschen</span>
      </button>
      <button
        type="button"
        className="kern-btn kern-btn--tertiary kern-btn--small"
        onClick={() => onRueckfrage(false)}
      >
        <span className="kern-label">Behalten</span>
      </button>
    </div>
  ) : (
    <div className="fm-aktionen">
      <button
        type="button"
        className="kern-btn kern-btn--tertiary kern-btn--small"
        onClick={onAendern}
      >
        <span className="kern-label">Ändern</span>
      </button>
      <button
        type="button"
        className="kern-btn kern-btn--tertiary kern-btn--small"
        onClick={() => onRueckfrage(true)}
      >
        <span className="kern-label">Löschen</span>
      </button>
    </div>
  );
}

function Feld({
  id,
  label,
  hinweis,
  wert: inhalt,
  onWert,
}: {
  id: string;
  label: string;
  hinweis: string;
  wert: string;
  onWert: (wert: string) => void;
}) {
  return (
    <div className="kern-form-input">
      <label className="kern-label" htmlFor={id}>
        {label} <span className="kern-label__optional">(optional)</span>
      </label>
      <div className="kern-hint" id={`${id}-hinweis`}>
        {hinweis}
      </div>
      <input
        id={id}
        type="text"
        inputMode="decimal"
        autoComplete="off"
        className="kern-form-input__input"
        aria-describedby={`${id}-hinweis`}
        value={inhalt}
        onChange={(e) => onWert(e.target.value)}
      />
    </div>
  );
}

export function Liquiditaet() {
  const [staende, setStaende] = useState<Stand[] | null>(null);
  const [fehler, setFehler] = useState<string | null>(null);
  const [bearbeitung, setBearbeitung] = useState<Bearbeitung>({
    id: null,
    entwurf: LEER,
    nichtLesbar: false,
  });
  const [gespeichert, setGespeichert] = useState(false);
  const [loeschen, setLoeschen] = useState<string | null>(null);
  const erstesFeld = useRef<HTMLInputElement>(null);

  const lade = useCallback(() => {
    void api.GET("/api/liquiditaet/staende").then(({ data, error }) => {
      if (error || !data) {
        setFehler(fehlertext(error));
        return;
      }
      setStaende(data);
    });
  }, []);
  useEffect(lade, [lade]);

  function setze(teil: Partial<Entwurf>) {
    setBearbeitung({ ...bearbeitung, entwurf: { ...bearbeitung.entwurf, ...teil } });
  }

  function aendere(s: Stand) {
    setGespeichert(false);
    setFehler(null);
    setBearbeitung({ id: s.id, entwurf: entwurfAus(s), nichtLesbar: s.notiz_nicht_lesbar });
    erstesFeld.current?.focus();
  }

  function brichAb() {
    setBearbeitung({ id: null, entwurf: LEER, nichtLesbar: false });
  }

  async function speichere(ereignis: FormEvent) {
    ereignis.preventDefault();
    const body = eingabe(bearbeitung.entwurf);
    if (typeof body === "string") {
      setGespeichert(false);
      setFehler(body);
      return;
    }
    const { id } = bearbeitung;
    const { error } =
      id === null
        ? await api.POST("/api/liquiditaet/staende", { body })
        : await api.PUT("/api/liquiditaet/staende/{stand_id}", {
            params: { path: { stand_id: id } },
            body,
          });
    if (error) {
      setGespeichert(false);
      setFehler(fehlertext(error));
      return;
    }
    setFehler(null);
    setGespeichert(true);
    brichAb();
    lade();
  }

  async function loesche(id: string) {
    const { error } = await api.DELETE("/api/liquiditaet/staende/{stand_id}", {
      params: { path: { stand_id: id } },
    });
    setLoeschen(null);
    if (error) {
      setFehler(fehlertext(error));
      return;
    }
    setFehler(null);
    setGespeichert(false);
    if (bearbeitung.id === id) brichAb();
    lade();
  }

  const { entwurf } = bearbeitung;
  return (
    <section className="kern-stack">
      <h1 className="kern-heading-large">Liquidität</h1>
      <p className="kern-body">
        Hier hältst du fest, was du zu einem Stichtag zahlen könntest: pfändbares Einkommen im
        Monat, eine verfügbare Einmalsumme oder die Quote eines Insolvenzplans. Das Programm rechnet
        damit nicht und verbindet die Angaben mit keiner Akte. Ein Stand gehört dir, wenn du ihn
        anlegst; nur du kannst ihn ändern oder löschen, und in einem getrennten Haushalt sieht ihn
        sonst niemand.
      </p>
      {fehler && <Meldung art="danger">{fehler}</Meldung>}
      {staende === null ? (
        !fehler && <p className="kern-body">Lädt …</p>
      ) : staende.length === 0 ? (
        <p className="kern-body">Noch kein Stand erfasst.</p>
      ) : (
        <div className="kern-table-responsive">
          <table className="kern-table">
            <caption className="kern-title">Stände, der jüngste zuerst</caption>
            <thead className="kern-table__header">
              <tr>
                <th scope="col">Stichtag</th>
                <th scope="col" className="kern-table__header--numeric">
                  Pfändbares Einkommen je Monat
                </th>
                <th scope="col" className="kern-table__header--numeric">
                  Einmalsumme
                </th>
                <th scope="col" className="kern-table__header--numeric">
                  Quote Insolvenzplan
                </th>
                <th scope="col">Notiz</th>
                <th scope="col" className="kern-table__header--action">
                  Korrektur
                </th>
              </tr>
            </thead>
            <tbody className="kern-table__body">
              {staende.map((s) => (
                <tr key={s.id}>
                  <td className="kern-table__cell">{formatiereDatum(s.stichtag)}</td>
                  <td className="kern-table__cell kern-table__cell--numeric">
                    {betrag(s.pfaendbares_einkommen)}
                  </td>
                  <td className="kern-table__cell kern-table__cell--numeric">
                    {betrag(s.einmalsumme)}
                  </td>
                  <td className="kern-table__cell kern-table__cell--numeric">
                    {quote(s.quote_insolvenzplan)}
                  </td>
                  <td className="kern-table__cell">
                    <span className="fm-mehrzeilig">
                      {s.notiz_nicht_lesbar ? <em>{NICHT_LESBAR}</em> : (s.notiz ?? "–")}
                    </span>
                  </td>
                  <td className="kern-table__cell kern-table__cell--action">
                    {s.eigen ? (
                      <Korrektur
                        rueckfrage={loeschen === s.id}
                        onAendern={() => aendere(s)}
                        onLoeschen={() => void loesche(s.id)}
                        onRueckfrage={(offen) => setLoeschen(offen ? s.id : null)}
                      />
                    ) : (
                      <span className="kern-body kern-body--small">
                        Von einer anderen Person angelegt
                      </span>
                    )}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
      <h2 className="kern-heading-medium">
        {bearbeitung.id === null ? "Stand erfassen" : "Stand ändern"}
      </h2>
      {gespeichert && <Meldung art="success">Gespeichert.</Meldung>}
      {bearbeitung.nichtLesbar && (
        <Meldung art="warning">
          Die bisherige Notiz lässt sich nicht öffnen; ihr Feld ist leer. Speichern ersetzt sie
          durch das, was im Feld steht.
        </Meldung>
      )}
      <form className="kern-stack" onSubmit={(e) => void speichere(e)}>
        <p className="kern-body">
          Mindestens eine Angabe ist nötig: ein Wert oder eine Notiz. Je Stichtag hast du höchstens
          einen Stand.
        </p>
        <div className="kern-form-input">
          <label className="kern-label" htmlFor="liq-stichtag">
            Stichtag
          </label>
          <input
            id="liq-stichtag"
            ref={erstesFeld}
            type="date"
            required
            className="kern-form-input__input"
            value={entwurf.stichtag}
            onChange={(e) => setze({ stichtag: e.target.value })}
          />
        </div>
        <Feld
          id="liq-einkommen"
          label="Pfändbares Einkommen je Monat"
          hinweis="In Euro, etwa 450,00."
          wert={entwurf.pfaendbaresEinkommen}
          onWert={(pfaendbaresEinkommen) => setze({ pfaendbaresEinkommen })}
        />
        <Feld
          id="liq-einmalsumme"
          label="Verfügbare Einmalsumme"
          hinweis="In Euro, etwa 1.500,00."
          wert={entwurf.einmalsumme}
          onWert={(einmalsumme) => setze({ einmalsumme })}
        />
        <Feld
          id="liq-quote"
          label="Quote eines Insolvenzplans"
          hinweis="In Prozent, von 0 bis 100, etwa 12,5."
          wert={entwurf.quote}
          onWert={(q) => setze({ quote: q })}
        />
        <div className="kern-form-input">
          <label className="kern-label" htmlFor="liq-notiz">
            Notiz <span className="kern-label__optional">(optional)</span>
          </label>
          <div className="kern-hint" id="liq-notiz-hinweis">
            Bis 20.000 Zeichen. Sie wird verschlüsselt gespeichert.
          </div>
          <textarea
            id="liq-notiz"
            className="kern-form-input__input"
            rows={5}
            maxLength={NOTIZ_LAENGE}
            aria-describedby="liq-notiz-hinweis"
            value={entwurf.notiz}
            onChange={(e) => setze({ notiz: e.target.value })}
          />
        </div>
        <div className="fm-aktionen">
          <button type="submit" className="kern-btn kern-btn--primary">
            <span className="kern-label">Speichern</span>
          </button>
          {bearbeitung.id !== null && (
            <button type="button" className="kern-btn kern-btn--tertiary" onClick={brichAb}>
              <span className="kern-label">Abbrechen</span>
            </button>
          )}
        </div>
      </form>
    </section>
  );
}
