// SPDX-License-Identifier: AGPL-3.0-or-later
// Wiedervorlagen an einer Akte oder am Gläubiger (Fachkonzept Kap. 4.5, 5.4, 10; E-57, E-62):
// Termine, die der Nutzer selbst einträgt, ohne Norm. Sie sind keine berechneten Fristen und
// heißen nie „Frist“ ohne den Zusatz „eingetragen“. Sie warnen 7 Tage vorher und am Tag selbst.
// Erledigt wird eine Wiedervorlage mit einem Datum; löschen lässt sich ein falsch angelegter
// Eintrag. An der Akte folgt sie deren Rechten; am Gläubiger gehört sie dem, der sie anlegt, und
// in einem getrennten Haushalt sieht nur er sie. Die Notiz wird verschlüsselt gespeichert.
import { useCallback, useEffect, useRef, useState, type FormEvent, type RefObject } from "react";

import { api, fehlertext, type Schemas } from "../../kern/api/client";
import { formatiereDatum, heute } from "../../kern/datum";
import { Meldung } from "../../kern/Meldung";
import { NICHT_LESBAR } from "./Aktentexte";
import { Korrektur } from "./Schriftverkehr";
import { WIEDERVORLAGEKATEGORIE, WIEDERVORLAGESTAND } from "./texte";

type Ausgabe = Schemas["WiedervorlageAusgabe"];
type Kategorie = Schemas["Wiedervorlagekategorie"];
type Stand = Schemas["Wiedervorlagestand"];
type Entwurf = {
  betreff: string;
  kategorie: Kategorie;
  faellig_am: string;
  erledigt_am: string;
  notiz: string;
};
type Bearbeitung = { id: string | null; entwurf: Entwurf; nichtLesbar: boolean };
/** Genau eines: die Akte (mit Stufe) oder der Gläubiger. */
type Ort =
  | {
      akteId: string;
      bearbeiten: boolean;
      /** Ändert sich, wenn die Akte neu geladen ist, etwa nach „Wiedervorlage anlegen“. */
      stand?: unknown;
      /** Nach jeder Änderung, damit die Akte ihre Zahlen im Kopf neu lädt. */
      geaendert?: () => void;
    }
  | { glaeubigerId: string };

/** Grenzen in Zeichen wie im Backend (Kap. 4.5). */
export const BETREFF_LAENGE = 300;
export const NOTIZ_LAENGE = 20000;

const KATEGORIEN = Object.keys(WIEDERVORLAGEKATEGORIE) as Kategorie[];

/** Farbe des Stands; der Text steht immer daneben. */
const STAND_KLASSE: Record<Stand, string | null> = {
  offen: null,
  bald: "kern-badge--warning",
  heute: "kern-badge--warning",
  ueberfaellig: "kern-badge--danger",
  erledigt: "kern-badge--success",
};

function leererEntwurf(): Entwurf {
  return { betreff: "", kategorie: "wiedervorlage", faellig_am: "", erledigt_am: "", notiz: "" };
}

function entwurfAus(w: Ausgabe): Entwurf {
  return {
    betreff: w.betreff,
    kategorie: w.kategorie,
    faellig_am: w.faellig_am,
    erledigt_am: w.erledigt_am ?? "",
    notiz: w.notiz ?? "",
  };
}

function eingabe(entwurf: Entwurf): Schemas["WiedervorlageEingabe"] {
  return {
    betreff: entwurf.betreff,
    kategorie: entwurf.kategorie,
    faellig_am: entwurf.faellig_am,
    erledigt_am: entwurf.erledigt_am || null,
    notiz: entwurf.notiz.trim() ? entwurf.notiz : null,
  };
}

/** Rumpf, der eine Wiedervorlage heute erledigt und alles andere lässt, wie es ist. */
export function erledigtEingabe(w: Ausgabe): Schemas["WiedervorlageEingabe"] {
  return eingabe({ ...entwurfAus(w), erledigt_am: heute() });
}

export function StandBadge({ stand }: { stand: Stand }) {
  const klasse = STAND_KLASSE[stand];
  const text = WIEDERVORLAGESTAND[stand];
  return klasse ? (
    <span className={`kern-badge ${klasse}`}>
      <span className="kern-label">{text}</span>
    </span>
  ) : (
    <>{text}</>
  );
}

/** Die Felder einer Wiedervorlage, für das Ändern in der Liste und das Anlegen im Dialog. */
function WiedervorlageFelder({
  kennung,
  entwurf,
  setze,
  erstesFeld,
}: {
  kennung: string;
  entwurf: Entwurf;
  setze: (teil: Partial<Entwurf>) => void;
  erstesFeld?: RefObject<HTMLInputElement | null>;
}) {
  return (
    <>
      <div className="kern-form-input">
        <label className="kern-label" htmlFor={`${kennung}-betreff`}>
          Betreff
        </label>
        <input
          id={`${kennung}-betreff`}
          ref={erstesFeld}
          className="kern-form-input__input"
          required
          maxLength={BETREFF_LAENGE}
          value={entwurf.betreff}
          onChange={(e) => setze({ betreff: e.target.value })}
        />
      </div>
      <div className="fm-formular">
        <div className="kern-form-input">
          <label className="kern-label" htmlFor={`${kennung}-kategorie`}>
            Kategorie
          </label>
          <div className="kern-form-input__select-wrapper">
            <select
              id={`${kennung}-kategorie`}
              className="kern-form-input__select"
              value={entwurf.kategorie}
              onChange={(e) => setze({ kategorie: e.target.value as Kategorie })}
            >
              {KATEGORIEN.map((k) => (
                <option key={k} value={k}>
                  {WIEDERVORLAGEKATEGORIE[k]}
                </option>
              ))}
            </select>
          </div>
        </div>
        <div className="kern-form-input">
          <label className="kern-label" htmlFor={`${kennung}-faellig`}>
            Fällig am
          </label>
          <input
            id={`${kennung}-faellig`}
            type="date"
            className="kern-form-input__input"
            required
            value={entwurf.faellig_am}
            onChange={(e) => setze({ faellig_am: e.target.value })}
          />
        </div>
        <div className="kern-form-input">
          <label className="kern-label" htmlFor={`${kennung}-erledigt`}>
            Erledigt am <span className="kern-label__optional">(optional)</span>
          </label>
          <input
            id={`${kennung}-erledigt`}
            type="date"
            className="kern-form-input__input"
            value={entwurf.erledigt_am}
            onChange={(e) => setze({ erledigt_am: e.target.value })}
          />
        </div>
      </div>
      <div className="kern-form-input">
        <label className="kern-label" htmlFor={`${kennung}-notiz`}>
          Notiz <span className="kern-label__optional">(optional)</span>
        </label>
        <div className="kern-hint" id={`${kennung}-notiz-hinweis`}>
          Bis 20.000 Zeichen. Sie wird verschlüsselt gespeichert; der Betreff nicht.
        </div>
        <textarea
          id={`${kennung}-notiz`}
          className="kern-form-input__input"
          rows={4}
          maxLength={NOTIZ_LAENGE}
          aria-describedby={`${kennung}-notiz-hinweis`}
          value={entwurf.notiz}
          onChange={(e) => setze({ notiz: e.target.value })}
        />
      </div>
    </>
  );
}

/**
 * Neue Wiedervorlage an der Akte, für den Dialog „Wiedervorlage anlegen“ der Aktenseite. Nach
 * dem Speichern meldet ``fertig`` den Erfolg; schließen und neu laden übernimmt der Aufrufer.
 */
export function NeueWiedervorlage({ akteId, fertig }: { akteId: string; fertig: () => void }) {
  const [entwurf, setEntwurf] = useState<Entwurf>(leererEntwurf);
  const [fehler, setFehler] = useState<string | null>(null);
  const setze = (teil: Partial<Entwurf>) => setEntwurf({ ...entwurf, ...teil });

  async function speichere(ereignis: FormEvent) {
    ereignis.preventDefault();
    const { error } = await api.POST("/api/verbindlichkeiten/akten/{akte_id}/wiedervorlagen", {
      params: { path: { akte_id: akteId } },
      body: eingabe(entwurf),
    });
    if (error) {
      setFehler(fehlertext(error));
      return;
    }
    fertig();
  }

  return (
    <form className="kern-stack" onSubmit={(e) => void speichere(e)}>
      {fehler && <Meldung art="danger">{fehler}</Meldung>}
      <WiedervorlageFelder kennung="neue-wiedervorlage" entwurf={entwurf} setze={setze} />
      <div className="fm-aktionen">
        <button type="submit" className="kern-btn kern-btn--primary">
          <span className="kern-label">Speichern</span>
        </button>
      </div>
    </form>
  );
}

export function Wiedervorlagen(ort: Ort) {
  const amGlaeubiger = "glaeubigerId" in ort;
  const bearbeiten = amGlaeubiger || ort.bearbeiten;
  const schluessel = amGlaeubiger ? ort.glaeubigerId : ort.akteId;
  const [eintraege, setEintraege] = useState<Ausgabe[] | null>(null);
  const [fehler, setFehler] = useState<string | null>(null);
  const [bearbeitung, setBearbeitung] = useState<Bearbeitung>({
    id: null,
    entwurf: leererEntwurf(),
    nichtLesbar: false,
  });
  const [gespeichert, setGespeichert] = useState(false);
  const [loeschen, setLoeschen] = useState<string | null>(null);
  const erstesFeld = useRef<HTMLInputElement>(null);

  const lade = useCallback(() => {
    const antwort = amGlaeubiger
      ? api.GET("/api/verbindlichkeiten/glaeubiger/{glaeubiger_id}/wiedervorlagen", {
          params: { path: { glaeubiger_id: schluessel } },
        })
      : api.GET("/api/verbindlichkeiten/akten/{akte_id}/wiedervorlagen", {
          params: { path: { akte_id: schluessel } },
        });
    void antwort.then(({ data, error }) => {
      if (error || !data) {
        setFehler(fehlertext(error));
        return;
      }
      setFehler(null);
      setEintraege(data);
    });
  }, [amGlaeubiger, schluessel]);
  const stand = amGlaeubiger ? undefined : ort.stand;
  useEffect(lade, [lade, stand]);
  /** Nach einer Änderung: die Liste und, an der Akte, die Zahlen im Kopf neu laden. */
  const nachAenderung = () => {
    if (!amGlaeubiger && ort.geaendert) {
      ort.geaendert();
    } else {
      lade();
    }
  };

  async function sende(id: string | null, body: Schemas["WiedervorlageEingabe"]) {
    if (amGlaeubiger) {
      const pfad = { glaeubiger_id: schluessel };
      return id === null
        ? api.POST("/api/verbindlichkeiten/glaeubiger/{glaeubiger_id}/wiedervorlagen", {
            params: { path: pfad },
            body,
          })
        : api.PUT(
            "/api/verbindlichkeiten/glaeubiger/{glaeubiger_id}/wiedervorlagen/{wiedervorlage_id}",
            { params: { path: { ...pfad, wiedervorlage_id: id } }, body },
          );
    }
    const pfad = { akte_id: schluessel };
    return id === null
      ? api.POST("/api/verbindlichkeiten/akten/{akte_id}/wiedervorlagen", {
          params: { path: pfad },
          body,
        })
      : api.PUT("/api/verbindlichkeiten/akten/{akte_id}/wiedervorlagen/{wiedervorlage_id}", {
          params: { path: { ...pfad, wiedervorlage_id: id } },
          body,
        });
  }

  function brichAb() {
    setBearbeitung({ id: null, entwurf: leererEntwurf(), nichtLesbar: false });
  }

  function aendere(w: Ausgabe) {
    setGespeichert(false);
    setBearbeitung({ id: w.id, entwurf: entwurfAus(w), nichtLesbar: w.notiz_nicht_lesbar });
    setFokus((n) => n + 1);
  }
  // Das Formular erscheint an der Akte erst mit „Ändern“; den Fokus bekommt es danach.
  const [fokus, setFokus] = useState(0);
  useEffect(() => {
    if (fokus > 0) erstesFeld.current?.focus();
  }, [fokus]);

  async function speichere(ereignis: FormEvent) {
    ereignis.preventDefault();
    const { error } = await sende(bearbeitung.id, eingabe(bearbeitung.entwurf));
    if (error) {
      setFehler(fehlertext(error));
      return;
    }
    setFehler(null);
    setGespeichert(true);
    brichAb();
    nachAenderung();
  }

  async function erledige(w: Ausgabe) {
    // Eine Notiz, die sich nicht öffnen lässt, ginge beim Erledigen verloren: erst ändern.
    const { error } = await sende(w.id, erledigtEingabe(w));
    if (error) {
      setFehler(fehlertext(error));
      return;
    }
    setFehler(null);
    setGespeichert(false);
    nachAenderung();
  }

  async function loesche(id: string) {
    const { error } = amGlaeubiger
      ? await api.DELETE(
          "/api/verbindlichkeiten/glaeubiger/{glaeubiger_id}/wiedervorlagen/{wiedervorlage_id}",
          { params: { path: { glaeubiger_id: schluessel, wiedervorlage_id: id } } },
        )
      : await api.DELETE(
          "/api/verbindlichkeiten/akten/{akte_id}/wiedervorlagen/{wiedervorlage_id}",
          { params: { path: { akte_id: schluessel, wiedervorlage_id: id } } },
        );
    setLoeschen(null);
    if (error) {
      setFehler(fehlertext(error));
      return;
    }
    setGespeichert(false);
    if (bearbeitung.id === id) brichAb();
    nachAenderung();
  }

  const setze = (teil: Partial<Entwurf>) =>
    setBearbeitung({ ...bearbeitung, entwurf: { ...bearbeitung.entwurf, ...teil } });
  const { entwurf } = bearbeitung;
  const kennung = amGlaeubiger ? "glaeubiger-wiedervorlagen" : "wiedervorlagen";

  return (
    <section aria-labelledby={kennung} className="kern-stack">
      <h2 className="kern-heading-medium" id={kennung}>
        {amGlaeubiger ? "Wiedervorlagen am Gläubiger" : "Wiedervorlagen"}
      </h2>
      <p className="kern-body">
        Termine, die du selbst einträgst, etwa für eine Antwort der Gegenseite oder eine
        eingetragene eigene Frist. Sie haben keine Norm und sind keine berechneten Fristen; sie
        warnen 7 Tage vorher und am Tag selbst. Erledige sie, statt sie zu löschen.
        {amGlaeubiger &&
          " Eine Wiedervorlage am Gläubiger gehört dir, wenn du sie anlegst; in einem getrennten Haushalt sieht sie sonst niemand."}
      </p>
      {fehler && <Meldung art="danger">{fehler}</Meldung>}
      {eintraege === null ? (
        !fehler && <p className="kern-body">Lädt …</p>
      ) : eintraege.length === 0 ? (
        <p className="kern-body">
          {amGlaeubiger ? "Am Gläubiger steht keine Wiedervorlage." : "Keine Wiedervorlagen."}
        </p>
      ) : (
        <div className="kern-table-responsive">
          <table className="kern-table">
            <thead className="kern-table__header">
              <tr>
                <th scope="col">Fällig am</th>
                <th scope="col">Wiedervorlage</th>
                <th scope="col">Stand</th>
                {bearbeiten && (
                  <th scope="col" className="kern-table__header--action">
                    Korrektur
                  </th>
                )}
              </tr>
            </thead>
            <tbody className="kern-table__body">
              {eintraege.map((w) => (
                <tr key={w.id} id={`wv-${w.id}`}>
                  <td className="kern-table__cell">{formatiereDatum(w.faellig_am)}</td>
                  <td className="kern-table__cell">
                    {w.betreff}
                    <span className="fm-zeile kern-body kern-body--small">
                      {WIEDERVORLAGEKATEGORIE[w.kategorie]}
                    </span>
                    {(w.notiz ?? w.notiz_nicht_lesbar) && (
                      <span className="fm-zeile fm-mehrzeilig">
                        {w.notiz_nicht_lesbar ? <em>{NICHT_LESBAR}</em> : w.notiz}
                      </span>
                    )}
                  </td>
                  <td className="kern-table__cell">
                    <StandBadge stand={w.stand} />
                    {w.erledigt_am && (
                      <span className="fm-zeile">am {formatiereDatum(w.erledigt_am)}</span>
                    )}
                  </td>
                  {bearbeiten && (
                    <td className="kern-table__cell kern-table__cell--action">
                      <div className="fm-aktionen">
                        {w.erledigt_am === null && !w.notiz_nicht_lesbar && (
                          <button
                            type="button"
                            className="kern-btn kern-btn--secondary kern-btn--small"
                            onClick={() => void erledige(w)}
                          >
                            <span className="kern-label">Erledigt</span>
                          </button>
                        )}
                        <Korrektur
                          rueckfrage={loeschen === w.id}
                          onAendern={() => aendere(w)}
                          onLoeschen={() => void loesche(w.id)}
                          onRueckfrage={(offen) => setLoeschen(offen ? w.id : null)}
                        />
                      </div>
                    </td>
                  )}
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
      {/* An der Akte legt der Dialog „Wiedervorlage anlegen“ im Kopf an; hier steht das
          Formular nur zum Ändern. */}
      {bearbeiten && (amGlaeubiger || bearbeitung.id !== null) && (
        <>
          <h3 className="kern-heading-small">
            {bearbeitung.id === null ? "Wiedervorlage eintragen" : "Wiedervorlage ändern"}
          </h3>
          {gespeichert && <Meldung art="success">Gespeichert.</Meldung>}
          {bearbeitung.nichtLesbar && (
            <Meldung art="warning">
              Die bisherige Notiz lässt sich nicht öffnen; ihr Feld ist leer. Speichern ersetzt sie
              durch das, was im Feld steht.
            </Meldung>
          )}
          <form className="kern-stack" onSubmit={(e) => void speichere(e)}>
            <WiedervorlageFelder
              kennung={kennung}
              entwurf={entwurf}
              setze={setze}
              erstesFeld={erstesFeld}
            />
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
        </>
      )}
    </section>
  );
}
