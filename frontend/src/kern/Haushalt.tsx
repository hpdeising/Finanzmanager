// SPDX-License-Identifier: AGPL-3.0-or-later
// Haushalt (Fachkonzept 11.1, Rechte; E-51, E-53): Betriebsart, die aktiven Personen und für
// Verwalter die Einladungen. Jeder angemeldete Benutzer sieht die Liste der Personen; einladen
// und Einladungen zurückziehen darf nur ein Verwalter. Lädt er die zweite Person ein, wählt er
// dabei die Betriebsart, nicht im Installer (E-53).
// Der Einladungscode steht nur in der Antwort, die ihn erzeugt hat; die Seite hält ihn nur im
// Arbeitsspeicher, bis sie verlassen wird, nie im Speicher des Browsers.
// Ein Verwalter entfernt hier Personen (E-52) und wechselt von „gemeinsam“ nach „getrennt“
// (E-53, P-22). Nach dem Entfernen meldet die Seite der App, dass der Schlüsselwechsel läuft; den
// treibt die App an. Was ein Modul für Verwalter beiträgt (etwa Akten entfernter Personen), steht
// unter „Verwaltung“; der Kern kennt das Modul nicht.
// Hat eine Wiederherstellung eine entfernte Person zurückgebracht, kann der Verwalter sie erneut
// entfernen oder bewusst behalten (E-56, Entscheidung vom 15.12.2026); danach meldet die Seite
// der App, dass der Hinweis zur Wiederherstellung verschwindet.
import { Fragment, useCallback, useEffect, useState, type FormEvent, type ReactNode } from "react";

import { api, fehlertext, type Schemas } from "./api/client";
import { formatiereZeitpunkt } from "./datum";
import { Meldung } from "./Meldung";

type Betriebsart = Schemas["HaushaltAusgabe"]["betriebsart"];
type Gewaehlt = Exclude<Betriebsart, "einzel">;

export const BETRIEBSART: Record<Betriebsart, string> = {
  einzel: "Eine Person",
  haushalt_gemeinsam: "Gemeinsam",
  haushalt_getrennt: "Getrennt",
};

export const BETRIEBSART_TEXT: Record<Betriebsart, string> = {
  einzel: "Im Haushalt gibt es nur dich.",
  haushalt_gemeinsam: "Alle Personen sehen und bearbeiten alle Akten.",
  haushalt_getrennt:
    "Jede Person sieht nur ihre eigenen Akten und die, die ihr jemand freigegeben hat.",
};

/**
 * Grenze der Trennung (P-21), Wortlaut entschieden am 15.12.2026 (Fachkonzept 11.1, Rechte); in
 * der Anrede der Oberfläche.
 */
export const GRENZE_DER_TRENNUNG =
  "Andere Personen sehen deine Akten in der Oberfläche nicht. Wer den Rechner verwaltet oder " +
  "eine Sicherung öffnen kann, sieht alle Daten des Haushalts.";

const WAHL: ReadonlyArray<readonly [Gewaehlt, string]> = [
  [
    "haushalt_gemeinsam",
    "Gemeinsam: Alle Personen sehen und bearbeiten alle Akten. Später lässt sich der Haushalt " +
      "noch auf „getrennt“ umstellen.",
  ],
  [
    "haushalt_getrennt",
    "Getrennt: Jede Person sieht nur ihre eigenen Akten und die, die ihr jemand freigibt. " +
      "Zurück auf „gemeinsam“ geht es danach nicht.",
  ],
];

/**
 * Hinweis vor dem Entfernen, Wortlaut entschieden am 15.12.2026 (Fachkonzept 11.1,
 * Schlüsselwechsel).
 */
export const ALTE_SICHERUNGEN_ENTFERNTER =
  "Ältere Sicherungen öffnet das bisherige Passwort dieser Person weiter, bis sie ablaufen. Wer " +
  "an das Sicherungsziel kommt und dieses Passwort kennt, kann sie lesen. Vorher löschen lassen " +
  "sie sich nur von Hand im Sicherungsziel.";

export const FOLGEN_DES_ENTFERNENS =
  "Der Zugang ist sofort gesperrt; alle anderen Personen werden abgemeldet. Die Akten der Person " +
  "bleiben bei ihr und sind für niemanden sichtbar, außer über bestehende Freigaben; ein " +
  "Verwalter kann sie später übertragen. Danach verschlüsselt der Finanzmanager alle Dokumente " +
  "mit einem neuen Schlüssel und legt eine neue Sicherung an.";

export const FOLGEN_DES_WECHSELS =
  "Danach sieht jede Person nur noch ihre eigenen Akten und die, die ihr freigegeben sind. " +
  "Freigaben, die schon vergeben sind, gelten ab dann; neue entstehen nicht. Zurück auf " +
  "„gemeinsam“ geht es nicht.";

type Neu = Schemas["NeueEinladungAusgabe"];
type Person = Schemas["BenutzerAusgabe"];

/** Markiert eine Person, die eine Wiederherstellung zurückgebracht hat (E-56); nur der Verwalter
 * erfährt es vom Server. Wortlaut entschieden am 15.12.2026. */
export const ZURUECKGEKEHRT =
  " – nach einer Wiederherstellung zurück, bitte entfernen oder behalten";

/**
 * Rückfrage vor dem Behalten, Wortlaut entschieden am 15.12.2026 (Fachkonzept 11.1, Benutzer nach
 * einer Wiederherstellung).
 */
export const FOLGEN_DES_BEHALTENS =
  "Die Person kann sich weiter mit ihrem Passwort aus der Zeit der Sicherung anmelden und sieht " +
  "wieder, was sie vor dem Entfernen sehen durfte. Der Hinweis zur Wiederherstellung verschwindet.";

function Behalten({
  person,
  behalten,
  abbrechen,
}: {
  person: Person;
  behalten: () => void;
  abbrechen: () => void;
}) {
  const [fehler, setFehler] = useState<string | null>(null);
  const [sendet, setSendet] = useState(false);

  async function behalte() {
    setSendet(true);
    const { error } = await api.POST("/api/benutzer/{benutzer_id}/behalten", {
      params: { path: { benutzer_id: person.id } },
    });
    setSendet(false);
    if (error !== undefined) {
      setFehler(fehlertext(error));
      return;
    }
    behalten();
  }

  return (
    <div className="kern-stack" role="group" aria-labelledby="behalten-frage">
      <h3 className="kern-heading-small" id="behalten-frage">
        {person.anmeldename} behalten?
      </h3>
      <p className="kern-body">{FOLGEN_DES_BEHALTENS}</p>
      {fehler && <Meldung art="danger">{fehler}</Meldung>}
      <div className="fm-aktionen">
        <button
          type="button"
          className="kern-btn kern-btn--primary"
          disabled={sendet}
          onClick={() => void behalte()}
        >
          <span className="kern-label">Behalten</span>
        </button>
        <button type="button" className="kern-btn kern-btn--secondary" onClick={abbrechen}>
          <span className="kern-label">Abbrechen</span>
        </button>
      </div>
    </div>
  );
}

function Entfernen({
  person,
  entfernt,
  abbrechen,
}: {
  person: Person;
  entfernt: (wechsel: Schemas["SchluesselwechselAusgabe"]) => void;
  abbrechen: () => void;
}) {
  const [fehler, setFehler] = useState<string | null>(null);
  const [sendet, setSendet] = useState(false);

  async function entferne() {
    setSendet(true);
    const { data, error } = await api.POST("/api/benutzer/{benutzer_id}/entfernung", {
      params: { path: { benutzer_id: person.id } },
    });
    setSendet(false);
    if (!data) {
      setFehler(fehlertext(error));
      return;
    }
    entfernt(data);
  }

  return (
    <div className="kern-stack" role="group" aria-labelledby="entfernen-frage">
      <h3 className="kern-heading-small" id="entfernen-frage">
        {person.anmeldename} entfernen?
      </h3>
      <p className="kern-body">{FOLGEN_DES_ENTFERNENS}</p>
      <Meldung art="warning">{ALTE_SICHERUNGEN_ENTFERNTER}</Meldung>
      {fehler && <Meldung art="danger">{fehler}</Meldung>}
      <div className="fm-aktionen">
        <button
          type="button"
          className="kern-btn kern-btn--primary"
          disabled={sendet}
          onClick={() => void entferne()}
        >
          <span className="kern-label">Endgültig entfernen</span>
        </button>
        <button type="button" className="kern-btn kern-btn--secondary" onClick={abbrechen}>
          <span className="kern-label">Abbrechen</span>
        </button>
      </div>
    </div>
  );
}

export const ENDGUELTIG_GETRENNT = "Mir ist klar, dass es nicht zurück auf „gemeinsam“ geht.";

function Wechsel({ gewechselt }: { gewechselt: () => void }) {
  const [frage, setFrage] = useState(false);
  const [verstanden, setVerstanden] = useState(false);
  const [fehler, setFehler] = useState<string | null>(null);
  const [sendet, setSendet] = useState(false);

  async function wechsle() {
    // Der Wechsel ist endgültig (P-22); ohne ausdrückliche Bestätigung geht nichts hinaus.
    if (!verstanden) {
      setFehler("Bitte bestätige, dass es nicht zurück auf „gemeinsam“ geht.");
      return;
    }
    setSendet(true);
    const { data, error } = await api.PUT("/api/haushalt/betriebsart", {
      body: { betriebsart: "haushalt_getrennt" },
    });
    setSendet(false);
    if (!data) {
      setFehler(fehlertext(error));
      return;
    }
    setFrage(false);
    gewechselt();
  }

  if (!frage) {
    return (
      <div>
        <button
          type="button"
          className="kern-btn kern-btn--secondary"
          onClick={() => setFrage(true)}
        >
          <span className="kern-label">Auf „getrennt“ umstellen</span>
        </button>
      </div>
    );
  }
  return (
    <div className="kern-stack" role="group" aria-labelledby="wechsel-frage">
      <h3 className="kern-heading-small" id="wechsel-frage">
        Haushalt auf „getrennt“ umstellen?
      </h3>
      <p className="kern-body">{FOLGEN_DES_WECHSELS}</p>
      <Meldung art="info">{GRENZE_DER_TRENNUNG}</Meldung>
      <div className="kern-form-check">
        <input
          id="wechsel-verstanden"
          type="checkbox"
          className="kern-form-check__checkbox"
          checked={verstanden}
          onChange={(e) => setVerstanden(e.target.checked)}
        />
        <label className="kern-label" htmlFor="wechsel-verstanden">
          {ENDGUELTIG_GETRENNT}
        </label>
      </div>
      {fehler && <Meldung art="danger">{fehler}</Meldung>}
      <div className="fm-aktionen">
        <button
          type="button"
          className="kern-btn kern-btn--primary"
          disabled={sendet}
          onClick={() => void wechsle()}
        >
          <span className="kern-label">Endgültig umstellen</span>
        </button>
        <button
          type="button"
          className="kern-btn kern-btn--secondary"
          onClick={() => {
            setFehler(null);
            setVerstanden(false);
            setFrage(false);
          }}
        >
          <span className="kern-label">Abbrechen</span>
        </button>
      </div>
    </div>
  );
}

function Einladen({
  einzel,
  eingeladen,
}: {
  einzel: boolean;
  eingeladen: (einladung: Neu) => void;
}) {
  const [betriebsart, setBetriebsart] = useState<Gewaehlt | null>(null);
  const [fehler, setFehler] = useState<string | null>(null);
  const [sendet, setSendet] = useState(false);

  async function absenden(ereignis: FormEvent) {
    ereignis.preventDefault();
    if (einzel && betriebsart === null) {
      setFehler("Bitte wähle, wie ihr den Haushalt nutzen wollt.");
      return;
    }
    setSendet(true);
    const { data, error } = await api.POST("/api/einladungen", {
      body: einzel ? { betriebsart } : {},
    });
    setSendet(false);
    if (error || !data) {
      setFehler(fehlertext(error));
      return;
    }
    setFehler(null);
    setBetriebsart(null);
    eingeladen(data);
  }

  return (
    <form onSubmit={(e) => void absenden(e)} className="kern-stack">
      {fehler && <Meldung art="danger">{fehler}</Meldung>}
      {einzel && (
        <fieldset className="kern-fieldset">
          <legend className="kern-label">Wie wollt ihr den Haushalt nutzen?</legend>
          <div className="kern-fieldset__body kern-stack">
            <p className="kern-body">
              Das gilt ab der Annahme der Einladung für alle Akten. Akten, die es schon gibt,
              bleiben deine.
            </p>
            {WAHL.map(([wert, text]) => (
              <div className="kern-form-check" key={wert}>
                <input
                  id={`h-betriebsart-${wert}`}
                  type="radio"
                  name="betriebsart"
                  className="kern-form-check__radio"
                  checked={betriebsart === wert}
                  onChange={() => setBetriebsart(wert)}
                />
                <label className="kern-label" htmlFor={`h-betriebsart-${wert}`}>
                  {text}
                </label>
              </div>
            ))}
            {betriebsart === "haushalt_getrennt" && (
              <Meldung art="info">{GRENZE_DER_TRENNUNG}</Meldung>
            )}
          </div>
        </fieldset>
      )}
      <div>
        <button type="submit" className="kern-btn kern-btn--primary" disabled={sendet}>
          <span className="kern-label">Einladung erzeugen</span>
        </button>
      </div>
    </form>
  );
}

function NeueEinladung({ einladung }: { einladung: Neu }) {
  return (
    <div className="kern-stack" role="status">
      <h3 className="kern-heading-small">Einladungscode</h3>
      <p className="fm-schluessel">
        <code>{einladung.einladungscode}</code>
      </p>
      <p className="kern-body">
        Gib den Code der Person selbst, nicht per E-Mail oder Chat. Sie öffnet diese Seite auf ihrem
        Gerät, wählt bei der Anmeldung „Einladung annehmen“ und legt Anmeldename und Passwort fest.
        Der Code gilt einmal und bis {formatiereZeitpunkt(einladung.gueltig_bis)}. Er wird nur jetzt
        angezeigt.
      </p>
    </div>
  );
}

function OffeneEinladungen({
  einladungen,
  zurueckgezogen,
}: {
  einladungen: Schemas["EinladungAusgabe"][];
  zurueckgezogen: () => void;
}) {
  const [fehler, setFehler] = useState<string | null>(null);

  async function ziehZurueck(id: string) {
    const { error } = await api.DELETE("/api/einladungen/{einladung_id}", {
      params: { path: { einladung_id: id } },
    });
    setFehler(error ? fehlertext(error) : null);
    zurueckgezogen();
  }

  if (einladungen.length === 0) {
    return <p className="kern-body">Keine offenen Einladungen.</p>;
  }
  return (
    <div className="kern-stack">
      {fehler && <Meldung art="danger">{fehler}</Meldung>}
      <div className="kern-table-responsive">
        <table className="kern-table">
          <caption className="kern-sr-only">Offene Einladungen</caption>
          <thead className="kern-table__header">
            <tr>
              <th scope="col">Erzeugt am</th>
              <th scope="col">Gültig bis</th>
              <th scope="col">Betriebsart</th>
              <th scope="col">
                <span className="kern-sr-only">Aktion</span>
              </th>
            </tr>
          </thead>
          <tbody className="kern-table__body">
            {einladungen.map((e) => (
              <tr key={e.id}>
                <td className="kern-table__cell">{formatiereZeitpunkt(e.angelegt_am)}</td>
                <td className="kern-table__cell">{formatiereZeitpunkt(e.gueltig_bis)}</td>
                <td className="kern-table__cell">
                  {e.betriebsart ? BETRIEBSART[e.betriebsart] : "–"}
                </td>
                <td className="kern-table__cell">
                  <button
                    type="button"
                    className="kern-btn kern-btn--tertiary"
                    onClick={() => void ziehZurueck(e.id)}
                  >
                    <span className="kern-label">
                      Zurückziehen
                      <span className="kern-sr-only">
                        {" "}
                        (Einladung vom {formatiereZeitpunkt(e.angelegt_am)})
                      </span>
                    </span>
                  </button>
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </div>
  );
}

interface Stand {
  haushalt: Schemas["HaushaltAusgabe"];
  personen: Schemas["BenutzerAusgabe"][];
  einladungen: Schemas["EinladungAusgabe"][] | null;
}

export function Haushalt({
  entfernt = () => {},
  behalten = () => {},
  verwaltung = null,
}: {
  /** Eine Person ist entfernt; der Schlüsselwechsel läuft (E-52). */
  entfernt?: (wechsel: Schemas["SchluesselwechselAusgabe"]) => void;
  /** Der Verwalter behält eine zurückgekehrte Person (E-56); der Hinweis verschwindet. */
  behalten?: () => void;
  /** Beitrag eines Moduls für Verwalter. */
  verwaltung?: ReactNode;
}) {
  const [stand, setStand] = useState<Stand | null>(null);
  const [fehler, setFehler] = useState<string | null>(null);
  const [neu, setNeu] = useState<Neu | null>(null);
  const [zuEntfernen, setZuEntfernen] = useState<Person | null>(null);
  const [zuBehalten, setZuBehalten] = useState<Person | null>(null);
  // Zählt jedes Laden; der Beitrag der Module lädt mit, etwa nach dem Entfernen einer Person.
  const [fassung, setFassung] = useState(0);

  const lade = useCallback(async () => {
    const [haushalt, personen] = await Promise.all([
      api.GET("/api/haushalt"),
      api.GET("/api/benutzer"),
    ]);
    if (!haushalt.data || !personen.data) {
      setFehler(fehlertext(haushalt.error ?? personen.error));
      return;
    }
    const verwalter = personen.data.some((p) => p.ich && p.verwalter);
    const einladungen = verwalter ? await api.GET("/api/einladungen") : null;
    setFehler(null);
    setStand({
      haushalt: haushalt.data,
      personen: personen.data,
      einladungen: einladungen?.data ?? null,
    });
    setFassung((n) => n + 1);
  }, []);

  useEffect(() => {
    void lade();
  }, [lade]);

  if (stand === null) {
    return fehler ? <Meldung art="danger">{fehler}</Meldung> : <p className="kern-body">Lädt …</p>;
  }
  const { haushalt, personen, einladungen } = stand;
  const verwalter = einladungen !== null;
  return (
    <section className="kern-stack">
      <h1 className="kern-heading-large">Haushalt</h1>
      <div className="fm-spalten fm-spalten--gleich">
        <div className="kern-stack">
          <h2 className="kern-heading-medium">Betriebsart: {BETRIEBSART[haushalt.betriebsart]}</h2>
          <p className="kern-body">{BETRIEBSART_TEXT[haushalt.betriebsart]}</p>
          {haushalt.betriebsart === "haushalt_getrennt" && (
            <Meldung art="info">{GRENZE_DER_TRENNUNG}</Meldung>
          )}
          {verwalter && haushalt.betriebsart === "haushalt_gemeinsam" && (
            <Wechsel gewechselt={() => void lade()} />
          )}
          <h2 className="kern-heading-medium">Personen</h2>
          <ul className="kern-list">
            {personen.map((p) => (
              <li key={p.id} className="kern-body">
                {p.anmeldename}
                {p.ich ? " (du)" : ""}
                {p.verwalter ? " – Verwalter" : ""}
                {p.zurueckgekehrt ? ZURUECKGEKEHRT : ""}
                {verwalter && !p.ich && (
                  <>
                    {" "}
                    <button
                      type="button"
                      className="kern-btn kern-btn--tertiary kern-btn--small"
                      aria-label={`${p.anmeldename} entfernen`}
                      onClick={() => {
                        setZuBehalten(null);
                        setZuEntfernen(p);
                      }}
                    >
                      <span className="kern-label">Entfernen</span>
                    </button>
                  </>
                )}
                {verwalter && !p.ich && p.zurueckgekehrt && (
                  <>
                    {" "}
                    <button
                      type="button"
                      className="kern-btn kern-btn--tertiary kern-btn--small"
                      aria-label={`${p.anmeldename} behalten`}
                      onClick={() => {
                        setZuEntfernen(null);
                        setZuBehalten(p);
                      }}
                    >
                      <span className="kern-label">Behalten</span>
                    </button>
                  </>
                )}
              </li>
            ))}
          </ul>
          {zuEntfernen && (
            <Entfernen
              key={zuEntfernen.id}
              person={zuEntfernen}
              abbrechen={() => setZuEntfernen(null)}
              entfernt={(wechsel) => {
                setZuEntfernen(null);
                entfernt(wechsel);
                void lade();
              }}
            />
          )}
          {zuBehalten && (
            <Behalten
              key={zuBehalten.id}
              person={zuBehalten}
              abbrechen={() => setZuBehalten(null)}
              behalten={() => {
                setZuBehalten(null);
                behalten();
                void lade();
              }}
            />
          )}
        </div>
        <div className="kern-stack">
          <h2 className="kern-heading-medium">Person einladen</h2>
          {verwalter ? (
            <>
              <p className="kern-body">
                Jede Person im Haushalt hat ihren eigenen Zugang mit eigenem Passwort und eigenem
                Wiederherstellungsschlüssel.
              </p>
              {neu ? (
                <>
                  <NeueEinladung einladung={neu} />
                  <div>
                    <button
                      type="button"
                      className="kern-btn kern-btn--secondary"
                      onClick={() => setNeu(null)}
                    >
                      <span className="kern-label">Code ist weitergegeben</span>
                    </button>
                  </div>
                </>
              ) : (
                <Einladen
                  einzel={haushalt.betriebsart === "einzel"}
                  eingeladen={(einladung) => {
                    setNeu(einladung);
                    void lade();
                  }}
                />
              )}
              <h3 className="kern-heading-small">Offene Einladungen</h3>
              <OffeneEinladungen einladungen={einladungen} zurueckgezogen={() => void lade()} />
            </>
          ) : (
            <p className="kern-body">Einladen kann nur ein Verwalter des Haushalts.</p>
          )}
        </div>
      </div>
      {verwalter && <Fragment key={fassung}>{verwaltung}</Fragment>}
    </section>
  );
}
