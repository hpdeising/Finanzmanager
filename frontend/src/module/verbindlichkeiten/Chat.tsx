// SPDX-License-Identifier: AGPL-3.0-or-later
// Chat in der Akte (Fachkonzept 11.1, E-66; M9d): Gespräch der angemeldeten Person mit dem
// Sprachmodell, das sie auf der Seite „Zugang“ eingerichtet hat. Auf breiten Fenstern steht er
// rechts neben der Akte, sonst als eigene Ansicht (Akte.tsx).
// Öffnen und Lesen baut keine Verbindung zum Anbieter auf, erst „Senden“. Die Antwort läuft
// fortlaufend ein; „Abbrechen“ und das Schließen des Chats beenden sie, auch beim Anbieter.
// An jeder Antwort steht, welche Daten das Modell abgefragt hat. Vorschläge wirken erst, wenn die
// Person sie auf der Seite „Vorschläge“ übernimmt. Der Hinweis zur Abgrenzung kommt vom Server
// und bleibt sichtbar (P-09).
// Screenreader: Der einlaufende Text ist kein Live-Bereich, sonst läsen sie jedes Stück vor; ein
// eigener Status sagt, was geschieht und wann die Antwort fertig ist.
import { X } from "lucide-react";
import { useCallback, useEffect, useRef, useState } from "react";
import type { FormEvent, KeyboardEvent, RefObject } from "react";

import { api, fehlertext, type Schemas } from "../../kern/api/client";
import { formatiereZeitpunkt } from "../../kern/datum";
import { Meldung } from "../../kern/Meldung";
import { Antworttext } from "./Antworttext";
import { sende, type ChatEreignis } from "./chatstrom";

type Nachricht = Schemas["NachrichtAusgabe"];

interface Beitrag extends Pick<
  Nachricht,
  "rolle" | "stand" | "text" | "werkzeuge" | "vorschlaege" | "eingabe_token" | "ausgabe_token"
> {
  schluessel: string;
  laeuft?: boolean;
  /** Warum die Antwort nicht vollständig ist; nur solange die Seite offen ist. */
  meldung?: string | null;
}

/** Höchstlänge einer Nachricht, wie der Server sie prüft. */
const HOECHSTLAENGE = 20_000;

/** Was das Modell gelesen hat, in Worten der Oberfläche; Vorschläge stehen eigens da. */
export const ABFRAGE: Record<string, string> = {
  akte: "Akte",
  berechnung: "Berechnung",
  chronik: "Verlauf und Schriftverkehr",
  glaeubiger: "Angaben zum Gläubiger",
  wiedervorlagen: "Wiedervorlagen",
  schreiben_entwerfen: "Entwurf eines Schreibens",
};

const LEERE_ANTWORT: Beitrag = {
  schluessel: "",
  rolle: "modell",
  stand: "vollstaendig",
  text: "",
  werkzeuge: [],
  vorschlaege: [],
  eingabe_token: null,
  ausgabe_token: null,
  laeuft: true,
};

function alsBeitrag(n: Nachricht): Beitrag {
  return { ...n, schluessel: n.id };
}

/** Ein Ereignis des Datenstroms auf die laufende Antwort anwenden. */
function mitEreignis(b: Beitrag, e: ChatEreignis): Beitrag {
  switch (e.art) {
    case "text":
      return { ...b, text: (b.text ?? "") + e.text };
    case "werkzeug":
      return b.werkzeuge.includes(e.name) ? b : { ...b, werkzeuge: [...b.werkzeuge, e.name] };
    case "vorschlag":
      return { ...b, vorschlaege: [...b.vorschlaege, e.vorschlag_id] };
    case "ende":
      return {
        ...b,
        laeuft: false,
        stand: e.stand,
        eingabe_token: e.eingabe_token,
        ausgabe_token: e.ausgabe_token,
        meldung:
          e.nachricht_id === null
            ? `${e.meldung ? `${e.meldung} ` : ""}Diese Antwort steht nicht im Verlauf.`
            : e.meldung,
      };
    default:
      return b;
  }
}

const zahl = (n: number) => n.toLocaleString("de-DE");

/** Verbrauch, soweit der Anbieter ihn meldet; Beträge in Euro nennt das Programm nicht. */
function verbrauch(b: Beitrag): string | null {
  const teile = [
    b.eingabe_token === null ? null : `${zahl(b.eingabe_token)} Eingabe`,
    b.ausgabe_token === null ? null : `${zahl(b.ausgabe_token)} Ausgabe`,
  ].filter(Boolean);
  return teile.length > 0 ? `Token laut Anbieter: ${teile.join(", ")}` : null;
}

function Antwort({ b }: { b: Beitrag }) {
  const abfragen = b.werkzeuge.map((w) => ABFRAGE[w]).filter(Boolean);
  const token = verbrauch(b);
  return (
    <>
      {b.text === null ? (
        <p className="fm-leise">Diese Nachricht lässt sich nicht lesen.</p>
      ) : (
        b.text !== "" && <Antworttext text={b.text} />
      )}
      {b.laeuft && (
        <p className="fm-leise">{b.text === "" ? "Das Modell arbeitet …" : "Antwort läuft …"}</p>
      )}
      {b.stand === "abgebrochen" && (
        <p className="fm-chat__stand">Abgebrochen{b.meldung ? `: ${b.meldung}` : "."}</p>
      )}
      {b.stand === "fehlgeschlagen" && (
        <p className="fm-chat__stand">Fehlgeschlagen{b.meldung ? `: ${b.meldung}` : "."}</p>
      )}
      {b.stand === "vollstaendig" && b.meldung && <p className="fm-chat__stand">{b.meldung}</p>}
      {b.vorschlaege.length > 0 && (
        <p className="fm-chat__vorschlag">
          {b.vorschlaege.length === 1
            ? "Ein Vorschlag ist angelegt. Er wirkt erst, wenn du ihn übernimmst."
            : `${b.vorschlaege.length} Vorschläge sind angelegt. Sie wirken erst, wenn du sie übernimmst.`}{" "}
          <a className="kern-link" href="#/vorschlaege">
            {b.vorschlaege.length === 1 ? "Vorschlag ansehen" : "Vorschläge ansehen"}
          </a>
        </p>
      )}
      {(abfragen.length > 0 || token) && (
        <p className="fm-klein fm-leise">
          {abfragen.length > 0 && `Abgefragt: ${abfragen.join(", ")}`}
          {abfragen.length > 0 && token && <br />}
          {token}
        </p>
      )}
    </>
  );
}

function Verlaufswahl({
  gespraeche,
  gewaehlt,
  gesperrt,
  waehle,
  loesche,
}: {
  gespraeche: Schemas["GespraechAusgabe"][];
  gewaehlt: string | null;
  gesperrt: boolean;
  waehle: (id: string | null) => void;
  loesche: (id: string) => Promise<void>;
}) {
  const [frage, setFrage] = useState(false);
  if (gespraeche.length === 0) {
    return null;
  }
  if (frage && gewaehlt !== null) {
    return (
      <div className="fm-stapel-eng" role="group" aria-labelledby="chat-loeschen">
        <p id="chat-loeschen">Dieses Gespräch endgültig löschen?</p>
        <div className="fm-neben fm-neben--eng">
          <button
            type="button"
            className="kern-btn kern-btn--primary kern-btn--small"
            autoFocus
            onClick={() => void loesche(gewaehlt).then(() => setFrage(false))}
          >
            <span className="kern-label">Endgültig löschen</span>
          </button>
          <button
            type="button"
            className="kern-btn kern-btn--secondary kern-btn--small"
            onClick={() => setFrage(false)}
          >
            <span className="kern-label">Behalten</span>
          </button>
        </div>
      </div>
    );
  }
  return (
    <div className="fm-chat__wahl">
      <div className="kern-form-input">
        <label className="kern-label" htmlFor="chat-gespraech">
          Gespräch
        </label>
        <div className="kern-form-input__select-wrapper">
          <select
            id="chat-gespraech"
            className="kern-form-input__select"
            value={gewaehlt ?? ""}
            disabled={gesperrt}
            onChange={(e) => waehle(e.target.value === "" ? null : e.target.value)}
          >
            <option value="">Neues Gespräch</option>
            {gespraeche.map((g) => (
              <option key={g.id} value={g.id}>
                {`${formatiereZeitpunkt(g.begonnen_am)}: ${g.titel ?? "nicht lesbar"}`}
              </option>
            ))}
          </select>
        </div>
      </div>
      {gewaehlt !== null && (
        <button
          type="button"
          className="fm-textknopf"
          disabled={gesperrt}
          onClick={() => setFrage(true)}
        >
          Gespräch löschen
        </button>
      )}
    </div>
  );
}

/**
 * Der Chat reicht bis zum unteren Rand des Fensters, auch wenn Hinweise über der Akte stehen oder
 * die Seite gescrollt ist; so bleibt das Eingabefeld im Blick. schicht.css liest den Wert.
 */
function useOberkante(feld: RefObject<HTMLElement | null>) {
  useEffect(() => {
    function miss() {
      const oben = feld.current?.getBoundingClientRect().top ?? 0;
      feld.current?.style.setProperty("--fm-chat-oben", `${Math.max(0, Math.round(oben))}px`);
    }
    miss();
    window.addEventListener("scroll", miss, { passive: true });
    window.addEventListener("resize", miss);
    const beobachter = new ResizeObserver(miss);
    beobachter.observe(document.body);
    return () => {
      window.removeEventListener("scroll", miss);
      window.removeEventListener("resize", miss);
      beobachter.disconnect();
    };
  }, [feld]);
}

export function Chat({
  akteId,
  allein = false,
  schliessen,
}: {
  akteId: string;
  /** Eigene Ansicht auf schmalen Fenstern: Beim Öffnen rückt der Chat nach oben. */
  allein?: boolean;
  schliessen: () => void;
}) {
  const [stand, setStand] = useState<Schemas["ChatStand"] | null>(null);
  const [gespraech, setGespraech] = useState<string | null>(null);
  const [beitraege, setBeitraege] = useState<Beitrag[]>([]);
  const [entwurf, setEntwurf] = useState("");
  const [laeuft, setLaeuft] = useState(false);
  const [fehler, setFehler] = useState<string | null>(null);
  const [ansage, setAnsage] = useState("");
  const abbruch = useRef<AbortController | null>(null);
  const bereich = useRef<HTMLElement>(null);
  const titel = useRef<HTMLHeadingElement>(null);
  const eingabe = useRef<HTMLTextAreaElement>(null);
  const verlauf = useRef<HTMLDivElement>(null);
  const amEnde = useRef(true);

  useOberkante(bereich);

  // Auch nach dem Laden: Erst dann ist der Chat so hoch, dass die Seite weit genug scrollt.
  const geladen = stand !== null;
  useEffect(() => {
    if (allein) bereich.current?.scrollIntoView();
  }, [allein, geladen]);

  const ladeStand = useCallback(async () => {
    const { data, error } = await api.GET("/api/verbindlichkeiten/akten/{akte_id}/chat", {
      params: { path: { akte_id: akteId } },
    });
    if (error) {
      setFehler(fehlertext(error));
      return null;
    }
    setStand(data);
    return data;
  }, [akteId]);

  const oeffne = useCallback(
    async (id: string | null) => {
      setFehler(null);
      setGespraech(id);
      amEnde.current = true;
      if (id === null) {
        setBeitraege([]);
        return;
      }
      const { data, error } = await api.GET(
        "/api/verbindlichkeiten/akten/{akte_id}/chat/{gespraech_id}",
        { params: { path: { akte_id: akteId, gespraech_id: id } } },
      );
      setBeitraege((data ?? []).map(alsBeitrag));
      if (error) setFehler(fehlertext(error));
    },
    [akteId],
  );

  // Beim Öffnen: Stand laden und das jüngste Gespräch zeigen. Beim Schließen endet eine laufende
  // Antwort; der Server hebt auf, was bis dahin ankam.
  useEffect(() => {
    let aktiv = true;
    titel.current?.focus({ preventScroll: true });
    void ladeStand().then((neu) => {
      const juengstes = neu?.gespraeche[0];
      if (aktiv && juengstes) void oeffne(juengstes.id);
    });
    return () => {
      aktiv = false;
      abbruch.current?.abort();
    };
  }, [ladeStand, oeffne]);

  // Neuer Text bleibt im Blick, außer die Person hat nach oben gescrollt.
  // Auch wenn das Feld kleiner wird, etwa weil über der Akte ein Hinweis erscheint.
  const mitFeld = beitraege.length > 0;
  useEffect(() => {
    const feld = verlauf.current;
    if (feld && amEnde.current) feld.scrollTop = feld.scrollHeight;
  }, [beitraege]);
  useEffect(() => {
    const feld = verlauf.current;
    if (!feld || !mitFeld) return;
    const beobachter = new ResizeObserver(() => {
      if (amEnde.current) feld.scrollTop = feld.scrollHeight;
    });
    beobachter.observe(feld);
    return () => beobachter.disconnect();
  }, [mitFeld]);

  async function absenden() {
    const text = entwurf.trim();
    if (text === "" || laeuft) return;
    const steuerung = new AbortController();
    abbruch.current = steuerung;
    const vorher = beitraege;
    let angenommen = false;
    let ende: Beitrag["stand"] | null = null;
    amEnde.current = true;
    setFehler(null);
    setEntwurf("");
    setLaeuft(true);
    setAnsage("Nachricht gesendet. Das Modell arbeitet.");
    setBeitraege([
      ...vorher,
      { ...LEERE_ANTWORT, schluessel: "frage", rolle: "person", text, laeuft: false },
      { ...LEERE_ANTWORT, schluessel: "antwort" },
    ]);
    const aendere = (wie: (b: Beitrag) => Beitrag) =>
      setBeitraege((alt) => alt.map((b, i) => (i === alt.length - 1 ? wie(b) : b)));
    const meldung = await sende(akteId, text, gespraech, steuerung.signal, (e) => {
      if (e.art === "beginn") {
        angenommen = true;
        setGespraech(e.gespraech_id);
      } else {
        if (e.art === "werkzeug" && ABFRAGE[e.name]) setAnsage(`Abgefragt: ${ABFRAGE[e.name]}.`);
        if (e.art === "ende") ende = e.stand;
        aendere((b) => mitEreignis(b, e));
      }
    });
    abbruch.current = null;
    setLaeuft(false);
    if (!angenommen && !steuerung.signal.aborted) {
      // Nicht angenommen: Der Text kommt zurück ins Feld, der Verlauf bleibt, wie er war.
      setBeitraege(vorher);
      setEntwurf(text);
      setFehler(meldung);
      setAnsage("");
    } else {
      if (ende === null) {
        aendere((b) => ({ ...b, laeuft: false, stand: "abgebrochen", meldung }));
      }
      setAnsage(ende === "vollstaendig" ? "Die Antwort ist fertig." : "Die Antwort ist beendet.");
      // Schlüssel der neuen Beiträge eindeutig halten, auch bei der nächsten Nachricht.
      setBeitraege((alt) => alt.map((b, i) => ({ ...b, schluessel: `${i}` })));
    }
    void ladeStand();
    eingabe.current?.focus();
  }

  async function loesche(id: string) {
    const { error } = await api.DELETE(
      "/api/verbindlichkeiten/akten/{akte_id}/chat/{gespraech_id}",
      { params: { path: { akte_id: akteId, gespraech_id: id } } },
    );
    if (error) {
      setFehler(fehlertext(error));
      return;
    }
    await oeffne(null);
    await ladeStand();
    setAnsage("Das Gespräch ist gelöscht.");
    titel.current?.focus();
  }

  function taste(e: KeyboardEvent<HTMLTextAreaElement>) {
    if (e.key === "Enter" && (e.ctrlKey || e.metaKey)) {
      e.preventDefault();
      void absenden();
    }
  }

  const bereit = stand !== null && stand.erlaubt && stand.eingerichtet;
  const mitVerlauf = bereit || beitraege.length > 0;
  return (
    <section
      ref={bereich}
      className={`fm-chat${mitVerlauf ? " fm-chat--hoch" : ""}`}
      aria-labelledby="chat-titel"
    >
      <div className="fm-chat__kopf">
        <div>
          <h2 className="kern-heading-medium" id="chat-titel" tabIndex={-1} ref={titel}>
            Chat zur Akte
          </h2>
          {stand?.modell && <p className="fm-klein fm-leise">Modell: {stand.modell}</p>}
        </div>
        <button type="button" className="kern-btn kern-btn--tertiary" onClick={schliessen}>
          <X aria-hidden="true" className="fm-symbol" />
          <span className="kern-label">Schließen</span>
        </button>
      </div>
      {stand && (
        <Verlaufswahl
          gespraeche={stand.gespraeche}
          gewaehlt={gespraech}
          gesperrt={laeuft}
          waehle={(id) => void oeffne(id)}
          loesche={loesche}
        />
      )}
      {/* tabIndex: Der Bereich scrollt und muss mit der Tastatur erreichbar sein. */}
      {mitVerlauf && (
        <div
          ref={verlauf}
          className="fm-chat__verlauf"
          role="group"
          aria-label="Nachrichten"
          tabIndex={0}
          onScroll={(e) => {
            const f = e.currentTarget;
            amEnde.current = f.scrollHeight - f.scrollTop - f.clientHeight < 48;
          }}
        >
          {beitraege.length === 0 && bereit && (
            <p className="fm-leise">
              Frag etwas zu dieser Akte, zum Beispiel: „Wie setzt sich die Restschuld zusammen?“ oder
              „Welche Fristen stehen an?“
            </p>
          )}
          {beitraege.length > 0 && (
            <ol className="fm-chat__liste">
              {beitraege.map((b) => (
                <li key={b.schluessel} className={`fm-chat__beitrag fm-chat__beitrag--${b.rolle}`}>
                  <h3 className="fm-beschriftung">{b.rolle === "person" ? "Du" : "Sprachmodell"}</h3>
                  {b.rolle === "person" ? (
                    <p className="fm-mehrzeilig">
                      {b.text ?? "Diese Nachricht lässt sich nicht lesen."}
                    </p>
                  ) : (
                    <Antwort b={b} />
                  )}
                </li>
              ))}
            </ol>
          )}
        </div>
      )}
      <p className="kern-sr-only" role="status">
        {ansage}
      </p>
      {stand === null && !fehler && <p>Lädt …</p>}
      {fehler && <Meldung art="danger">{fehler}</Meldung>}
      {stand && !stand.erlaubt && (
        <Meldung art="info">
          Wem die Akte gehört, hat nicht erlaubt, dass andere sie mit einem Sprachmodell besprechen.
        </Meldung>
      )}
      {stand?.erlaubt && !stand.eingerichtet && (
        <Meldung art="info">
          Der Chat braucht einen eigenen Zugang zu einem Sprachmodell. Anbieter und Modell wählst du
          auf der Seite{" "}
          <a className="kern-link" href="#/zugang">
            Zugang
          </a>
          .
        </Meldung>
      )}
      {bereit && (
        <form
          className="fm-stapel-eng"
          onSubmit={(e: FormEvent) => {
            e.preventDefault();
            void absenden();
          }}
        >
          <div className="kern-form-input">
            <label className="kern-label" htmlFor="chat-nachricht">
              Nachricht
            </label>
            <textarea
              id="chat-nachricht"
              ref={eingabe}
              className="kern-form-input__input"
              rows={3}
              maxLength={HOECHSTLAENGE}
              value={entwurf}
              aria-describedby="chat-hinweis"
              onChange={(e) => setEntwurf(e.target.value)}
              onKeyDown={taste}
            />
          </div>
          <div className="fm-neben fm-zwischen">
            <p className="fm-klein fm-leise" id="chat-hinweis">
              Strg + Eingabetaste sendet.
            </p>
            {laeuft ? (
              <button
                type="button"
                className="kern-btn kern-btn--secondary"
                onClick={() => abbruch.current?.abort()}
              >
                <span className="kern-label">Abbrechen</span>
              </button>
            ) : (
              <button
                type="submit"
                className="kern-btn kern-btn--primary"
                disabled={entwurf.trim() === ""}
              >
                <span className="kern-label">Senden</span>
              </button>
            )}
          </div>
        </form>
      )}
      {stand && <p className="fm-klein fm-leise">{stand.abgrenzung}</p>}
    </section>
  );
}
