// SPDX-License-Identifier: AGPL-3.0-or-later
// Einrichtung des Chats in der Akte (Fachkonzept 11.1, E-66; M9d): standardmäßig aus, jede
// Person schaltet ihn nur für sich ein, mit ihrem Passwort. Vor dem Einschalten steht hier,
// welche Daten an welche Adresse gehen. Den API-Schlüssel gibt der Server nie zurück; die Seite
// zeigt nur, dass einer gespeichert ist.
//
// Verbindungen zum Anbieter entstehen nur auf Knopfdruck („Modelle laden“, „Verbindung prüfen“),
// nicht schon beim Öffnen der Seite.
import { useEffect, useState, type FormEvent } from "react";

import { api, fehlertext, type Schemas } from "./api/client";
import { formatiereZeitpunkt } from "./datum";
import { Meldung } from "./Meldung";

type Stand = Schemas["ChatEinrichtungAusgabe"];
type Anbieter = Schemas["ChatEinrichtungEingabe"]["anbieter"];
type Modell = Schemas["ModellAusgabe"];

/** Alphabetisch und ohne Vorauswahl: Das Programm bevorzugt keinen Anbieter (E-66). */
const ANBIETER: [Anbieter, string][] = [
  ["anthropic", "Anthropic"],
  ["google", "Google"],
  ["mistral", "Mistral"],
  ["openai", "OpenAI"],
  ["anderer", "Anderer Anbieter oder eigener Rechner"],
];
export const NAMEN = Object.fromEntries(ANBIETER) as Record<Anbieter, string>;
/** Auswahl in der Liste der Modelle: den Namen selbst eingeben. */
const EIGENER_NAME = "";

function feste(stand: Stand, anbieter: Anbieter | ""): string | null {
  return stand.feste_adressen.find((a) => a.anbieter === anbieter)?.adresse ?? null;
}

export function ChatZugang() {
  const [stand, setStand] = useState<Stand | null>(null);
  const [aendern, setAendern] = useState(false);
  const [fehler, setFehler] = useState<string | null>(null);
  const [erfolg, setErfolg] = useState<string | null>(null);
  const [sendet, setSendet] = useState(false);

  useEffect(() => {
    let aktiv = true;
    void api.GET("/api/zugang/chat").then(({ data, error }) => {
      if (!aktiv) {
        return;
      }
      if (data) {
        setStand(data);
      } else {
        setFehler(fehlertext(error));
      }
    });
    return () => {
      aktiv = false;
    };
  }, []);

  function melde(neu: { fehler?: string; erfolg?: string }) {
    setFehler(neu.fehler ?? null);
    setErfolg(neu.erfolg ?? null);
  }

  async function entferne() {
    setSendet(true);
    const { error, response } = await api.DELETE("/api/zugang/chat");
    setSendet(false);
    if (error || !response.ok) {
      melde({ fehler: fehlertext(error) });
      return;
    }
    setAendern(false);
    setStand((alt) => alt && { eingerichtet: false, feste_adressen: alt.feste_adressen });
    melde({ erfolg: "Der Chat ist aus. Schlüssel und Einstellungen sind gelöscht." });
  }

  const eingerichtet = stand?.eingerichtet === true && stand.anbieter != null;

  return (
    <section className="kern-stack" aria-labelledby="chat-titel">
      <h2 className="kern-heading-medium" id="chat-titel">
        Chat in der Akte
      </h2>
      <p className="kern-body">
        Im Chat sprichst du in einer geöffneten Akte mit einem Sprachmodell deiner Wahl, über
        deinen eigenen Zugang zum Anbieter. Das Modell liest, rechnet mit dem Finanzmanager und
        schlägt Änderungen vor; ein Vorschlag wirkt erst, wenn du ihn übernimmst.
      </p>
      {fehler && <Meldung art="danger">{fehler}</Meldung>}
      {stand === null && !fehler && <p className="kern-body">Lädt …</p>}
      {erfolg && <Meldung art="success">{erfolg}</Meldung>}
      {stand && !eingerichtet && <p className="kern-body">Der Chat ist aus.</p>}
      {stand && eingerichtet && stand.anbieter && (
        <>
          <dl className="kern-description-list">
            <Angabe name="Anbieter" wert={NAMEN[stand.anbieter]} />
            <Angabe name="Adresse" wert={stand.adresse ?? feste(stand, stand.anbieter) ?? ""} />
            <Angabe
              name="API-Schlüssel"
              wert={stand.schluessel_gespeichert ? "gespeichert" : "keiner"}
            />
            <Angabe name="Modell" wert={stand.modell ?? "noch keines gewählt"} />
            {stand.modell && (
              <Angabe name="Denkaufwand" wert={stand.denkaufwand ?? "Standard des Anbieters"} />
            )}
            {stand.seit && (
              <Angabe name="Eingeschaltet seit" wert={formatiereZeitpunkt(stand.seit)} />
            )}
          </dl>
          <Modellwahl
            key={`${stand.anbieter} ${stand.adresse ?? ""}`}
            stand={stand}
            gespeichert={(neu) => {
              setStand(neu);
              melde({ erfolg: "Modell und Denkaufwand sind gespeichert." });
            }}
            melde={melde}
          />
          <div className="fm-aktionen">
            <button
              type="button"
              className="kern-btn kern-btn--tertiary"
              aria-expanded={aendern}
              onClick={() => setAendern(!aendern)}
            >
              <span className="kern-label">Anbieter oder Schlüssel ändern</span>
            </button>
            <button
              type="button"
              className="kern-btn kern-btn--tertiary"
              disabled={sendet}
              onClick={() => void entferne()}
            >
              <span className="kern-label">Chat ausschalten und Schlüssel entfernen</span>
            </button>
          </div>
        </>
      )}
      {stand && (!eingerichtet || aendern) && (
        <Einschalten
          stand={stand}
          eingeschaltet={(neu) => {
            setStand(neu);
            setAendern(false);
            melde({
              erfolg: neu.modell
                ? "Die Änderung ist gespeichert."
                : "Der Chat ist eingeschaltet. Wähle jetzt ein Modell.",
            });
          }}
          melde={melde}
        />
      )}
    </section>
  );
}

function Angabe({ name, wert }: { name: string; wert: string }) {
  return (
    <div className="kern-description-list-item">
      <dt className="kern-description-list-item__key">{name}</dt>
      <dd className="kern-description-list-item__value">{wert}</dd>
    </div>
  );
}

type Melde = (neu: { fehler?: string; erfolg?: string }) => void;

function Einschalten({
  stand,
  eingeschaltet,
  melde,
}: {
  stand: Stand;
  eingeschaltet: (stand: Stand) => void;
  melde: Melde;
}) {
  const [anbieter, setAnbieter] = useState<Anbieter | "">(stand.anbieter ?? "");
  const [adresse, setAdresse] = useState(stand.adresse ?? "");
  const [schluessel, setSchluessel] = useState("");
  const [passwort, setPasswort] = useState("");
  const [sendet, setSendet] = useState(false);

  const anderer = anbieter === "anderer";
  const ziel = anderer ? adresse.trim() : feste(stand, anbieter);

  async function absenden(ereignis: FormEvent) {
    ereignis.preventDefault();
    if (anbieter === "") {
      return;
    }
    setSendet(true);
    const { data, error } = await api.PUT("/api/zugang/chat", {
      body: {
        passwort,
        anbieter,
        adresse: anderer ? adresse : null,
        schluessel: schluessel || null,
      },
    });
    setSendet(false);
    setPasswort("");
    if (error || !data) {
      melde({ fehler: fehlertext(error) });
      return;
    }
    setSchluessel("");
    eingeschaltet(data);
  }

  return (
    <form onSubmit={(e) => void absenden(e)} className="kern-stack">
      <div className="kern-form-input">
        <label className="kern-label" htmlFor="chat-anbieter">
          Anbieter
        </label>
        <div className="kern-form-input__select-wrapper">
          <select
            id="chat-anbieter"
            className="kern-form-input__select"
            required
            value={anbieter}
            onChange={(e) => setAnbieter(e.target.value as Anbieter | "")}
          >
            <option value="">Bitte wählen</option>
            {ANBIETER.map(([wert, name]) => (
              <option key={wert} value={wert}>
                {name}
              </option>
            ))}
          </select>
        </div>
      </div>
      {anderer && (
        <div className="kern-form-input">
          <label className="kern-label" htmlFor="chat-adresse">
            Adresse
          </label>
          <div className="kern-hint" id="chat-adresse-hinweis">
            Die Adresse der Schnittstelle im Format von OpenAI, oft mit /v1 am Ende. Für ein Modell
            auf dem Rechner, auf dem der Finanzmanager läuft, zum Beispiel
            http://host.docker.internal:11434/v1; localhost geht nicht. Adressen mit http:// gehen
            nur im eigenen Netz.
          </div>
          <input
            id="chat-adresse"
            className="kern-form-input__input"
            inputMode="url"
            autoComplete="off"
            autoCapitalize="none"
            spellCheck={false}
            maxLength={500}
            aria-describedby="chat-adresse-hinweis"
            required
            value={adresse}
            onChange={(e) => setAdresse(e.target.value)}
          />
        </div>
      )}
      <div className="kern-form-input">
        <label className="kern-label" htmlFor="chat-schluessel">
          {anderer ? "API-Schlüssel (optional)" : "API-Schlüssel"}
        </label>
        <div className="kern-hint" id="chat-schluessel-hinweis">
          Du bekommst ihn beim Anbieter. Er wird verschlüsselt gespeichert und nie wieder angezeigt.
        </div>
        <input
          id="chat-schluessel"
          type="password"
          className="kern-form-input__input"
          autoComplete="off"
          maxLength={4000}
          aria-describedby="chat-schluessel-hinweis"
          required={!anderer}
          value={schluessel}
          onChange={(e) => setSchluessel(e.target.value)}
        />
      </div>
      {/* Kein Live-Bereich: Sonst läse ein Screenreader jede Änderung der Adresse vor. */}
      <div className="kern-alert kern-alert--info" role="note" aria-labelledby="chat-daten">
        <div className="kern-alert__header">
          <span className="kern-title" id="chat-daten">
            Welche Daten wohin gehen
          </span>
        </div>
        <div className="kern-alert__body">
          <p className="kern-body">
            Das Programm verlassen deine Nachrichten und alles, was das Modell für die Antwort aus
            der Akte abruft, etwa Beträge, Zinsen, Ereignisse, Fristen, Notizen, Schriftverkehr und
            die Angaben zum Gläubiger. Von Dokumenten geht nur die Liste hinaus, nicht der Inhalt.
          </p>
          <p className="kern-body">
            Sie gehen{" "}
            {ziel ? (
              <>
                an <strong className="fm-adresse">{ziel}</strong>
              </>
            ) : (
              "an den Anbieter, den du wählst"
            )}
            .
          </p>
          <p className="kern-body">
            Den Anbieter wählst du selbst. Es gelten seine Bedingungen, auch dafür, was er mit den
            Daten macht und was er dir berechnet. Die Alternative ist ein Sprachmodell, das auf
            deinem eigenen Rechner läuft.
          </p>
        </div>
      </div>
      <div className="kern-form-input">
        <label className="kern-label" htmlFor="chat-passwort">
          Dein Passwort für den Finanzmanager
        </label>
        <input
          id="chat-passwort"
          type="password"
          className="kern-form-input__input"
          autoComplete="current-password"
          required
          value={passwort}
          onChange={(e) => setPasswort(e.target.value)}
        />
      </div>
      <div>
        <button type="submit" className="kern-btn kern-btn--secondary" disabled={sendet}>
          <span className="kern-label">
            {stand.eingerichtet ? "Änderung speichern" : "Chat einschalten"}
          </span>
        </button>
      </div>
    </form>
  );
}

function Modellwahl({
  stand,
  gespeichert,
  melde,
}: {
  stand: Stand;
  gespeichert: (stand: Stand) => void;
  melde: Melde;
}) {
  const [modelle, setModelle] = useState<Modell[] | null>(null);
  const [auswahl, setAuswahl] = useState(stand.modell ?? "");
  const [name, setName] = useState(stand.modell ?? "");
  const [denkaufwand, setDenkaufwand] = useState(stand.denkaufwand ?? "");
  const [laeuft, setLaeuft] = useState<"modelle" | "speichern" | "pruefung" | null>(null);

  const bekannt = modelle?.find((m) => m.kennung === auswahl) ?? null;
  const ausListe = modelle !== null && modelle.length > 0;
  const modell = bekannt ? bekannt.kennung : name.trim();
  const stufen = bekannt?.stufen ?? null;
  const geaendert = modell !== (stand.modell ?? "") || denkaufwand !== (stand.denkaufwand ?? "");

  async function lade() {
    setLaeuft("modelle");
    const { data, error } = await api.POST("/api/zugang/chat/modelle");
    setLaeuft(null);
    if (error || !data) {
      melde({ fehler: `${fehlertext(error)} Du kannst den Namen des Modells selbst eingeben.` });
      return;
    }
    setModelle(data);
    // Ein schon gewähltes Modell bleibt gewählt, sonst wählt die Person.
    setAuswahl(data.some((m) => m.kennung === name.trim()) ? name.trim() : EIGENER_NAME);
    melde(
      data.length > 0
        ? {}
        : { fehler: "Der Anbieter nennt keine Modelle. Gib den Namen des Modells selbst ein." },
    );
  }

  async function speichere(ereignis: FormEvent) {
    ereignis.preventDefault();
    setLaeuft("speichern");
    const { data, error } = await api.PUT("/api/zugang/chat/modell", {
      body: {
        modell,
        denkaufwand: denkaufwand.trim() || null,
        antwort_hoechstens: bekannt?.antwort_hoechstens ?? null,
      },
    });
    setLaeuft(null);
    if (error || !data) {
      melde({ fehler: fehlertext(error) });
      return;
    }
    gespeichert(data);
  }

  async function pruefe() {
    setLaeuft("pruefung");
    const { error, response } = await api.POST("/api/zugang/chat/pruefung");
    setLaeuft(null);
    melde(
      error || !response.ok
        ? { fehler: fehlertext(error) }
        : { erfolg: "Die Verbindung steht. Das Modell hat geantwortet." },
    );
  }

  function waehle(kennung: string) {
    setAuswahl(kennung);
    setName(kennung);
    setDenkaufwand(""); // Stufen gelten je Modell.
  }

  return (
    <form onSubmit={(e) => void speichere(e)} className="kern-stack">
      {ausListe && (
        <div className="kern-form-input">
          <label className="kern-label" htmlFor="chat-modell">
            Modell
          </label>
          <div className="kern-form-input__select-wrapper">
            <select
              id="chat-modell"
              className="kern-form-input__select"
              value={auswahl}
              onChange={(e) => waehle(e.target.value)}
            >
              <option value={EIGENER_NAME}>Namen selbst eingeben</option>
              {modelle.map((m) => (
                <option key={m.kennung} value={m.kennung}>
                  {m.name === m.kennung ? m.name : `${m.name} (${m.kennung})`}
                </option>
              ))}
            </select>
          </div>
        </div>
      )}
      {!bekannt && (
        <div className="kern-form-input">
          <label className="kern-label" htmlFor="chat-modellname">
            Name des Modells
          </label>
          <div className="kern-hint" id="chat-modellname-hinweis">
            So, wie der Anbieter ihn in seiner Schnittstelle nennt.
          </div>
          <input
            id="chat-modellname"
            className="kern-form-input__input"
            autoComplete="off"
            autoCapitalize="none"
            spellCheck={false}
            maxLength={200}
            pattern="\S+"
            aria-describedby="chat-modellname-hinweis"
            required
            value={name}
            onChange={(e) => setName(e.target.value)}
          />
        </div>
      )}
      <Denkaufwand modell={bekannt} stufen={stufen} wert={denkaufwand} setze={setDenkaufwand} />
      <div className="fm-aktionen">
        <button
          type="submit"
          className="kern-btn kern-btn--secondary"
          disabled={laeuft !== null || modell === ""}
        >
          <span className="kern-label">Modell speichern</span>
        </button>
        <button
          type="button"
          className="kern-btn kern-btn--tertiary"
          disabled={laeuft !== null}
          onClick={() => void lade()}
        >
          <span className="kern-label">
            {laeuft === "modelle" ? "Modelle werden geladen …" : "Modelle beim Anbieter laden"}
          </span>
        </button>
        <button
          type="button"
          className="kern-btn kern-btn--tertiary"
          disabled={laeuft !== null || !stand.modell || geaendert}
          onClick={() => void pruefe()}
        >
          <span className="kern-label">
            {laeuft === "pruefung" ? "Verbindung wird geprüft …" : "Verbindung prüfen"}
          </span>
        </button>
      </div>
      <p className="kern-body kern-body--small">
        „Verbindung prüfen“ sendet dem gespeicherten Modell einen kurzen, festen Satz, keine Daten
        aus deinen Akten.
      </p>
    </form>
  );
}

function Denkaufwand({
  modell,
  stufen,
  wert,
  setze,
}: {
  modell: Modell | null;
  /** Leer: nicht einstellbar; ``null``: unbekannt, also freie Eingabe. */
  stufen: string[] | null;
  wert: string;
  setze: (wert: string) => void;
}) {
  if (stufen !== null && stufen.length === 0) {
    return (
      <p className="kern-body">Bei diesem Modell lässt sich der Denkaufwand nicht einstellen.</p>
    );
  }
  const hinweis = (
    <div className="kern-hint" id="chat-denkaufwand-hinweis">
      Wie viel das Modell vor der Antwort nachdenkt. Mehr dauert länger und kostet beim Anbieter
      meist mehr.
      {stufen === null && " Leer gilt der Standard des Anbieters."}
    </div>
  );
  if (stufen === null) {
    return (
      <div className="kern-form-input">
        <label className="kern-label" htmlFor="chat-denkaufwand">
          Denkaufwand (optional)
        </label>
        {hinweis}
        <input
          id="chat-denkaufwand"
          className="kern-form-input__input"
          autoComplete="off"
          autoCapitalize="none"
          spellCheck={false}
          maxLength={50}
          pattern="\S+"
          aria-describedby="chat-denkaufwand-hinweis"
          value={wert}
          onChange={(e) => setze(e.target.value)}
        />
      </div>
    );
  }
  const standard = modell?.standard ? ` (${modell.standard})` : "";
  return (
    <div className="kern-form-input">
      <label className="kern-label" htmlFor="chat-denkaufwand">
        Denkaufwand
      </label>
      {hinweis}
      <div className="kern-form-input__select-wrapper">
        <select
          id="chat-denkaufwand"
          className="kern-form-input__select"
          aria-describedby="chat-denkaufwand-hinweis"
          value={wert}
          onChange={(e) => setze(e.target.value)}
        >
          <option value="">Standard des Anbieters{standard}</option>
          {stufen.map((stufe) => (
            <option key={stufe} value={stufe}>
              {stufe}
            </option>
          ))}
        </select>
      </div>
    </div>
  );
}
