// SPDX-License-Identifier: AGPL-3.0-or-later
// Zugang eines Sprachmodells (Fachkonzept 11.1, technische Festlegungen im Rahmen von E-64; M9c):
// standardmäßig aus, jede Person schaltet ihn nur für sich frei, mit ihrem Passwort. Das
// Zugangstoken zeigt die Seite genau einmal; der Server kennt danach nur seinen Hash. Ein neues
// Freischalten ersetzt den Zugang, Widerrufen beendet ihn.
//
// Mit dem Token zeigt die Seite einen fertigen Eintrag für die Konfiguration einer MCP-App: Die
// App startet den MCP-Server über stdio im laufenden Backend-Container (docker compose exec). Das
// Token steht darin nur in "env"; docker compose reicht es mit "-e NAME" ohne Wert weiter, so
// erscheint es in keiner Befehlszeile und keiner Prozessliste. Für den Weg über SSH von einem
// anderen Rechner verweist die Seite auf die Anleitung in der README.
import { useEffect, useState, type FormEvent } from "react";

import { api, fehlertext, type Schemas } from "./api/client";
import { formatiereZeitpunkt } from "./datum";
import { Meldung } from "./Meldung";

type Stand = Schemas["SprachmodellAusgabe"];

export const TOKEN_VARIABLE = "FINANZMANAGER_MCP_TOKEN";
export const INSTALLATIONSVERZEICHNIS = "<Installationsverzeichnis>";

/** Eintrag „mcpServers“ im üblichen JSON-Format der MCP-Apps (Fachkonzept 11.1, Transport). */
export function konfigurationseintrag(token: string): string {
  const eintrag = {
    mcpServers: {
      finanzmanager: {
        command: "docker",
        args: [
          "compose",
          "-f",
          `${INSTALLATIONSVERZEICHNIS}/docker-compose.yml`,
          "exec",
          "-T",
          "-e",
          TOKEN_VARIABLE,
          "backend",
          "finanzmanager-mcp",
        ],
        env: { [TOKEN_VARIABLE]: token },
      },
    },
  };
  return JSON.stringify(eintrag, null, 2);
}

export function SprachmodellZugang() {
  const [stand, setStand] = useState<Stand | null>(null);
  const [passwort, setPasswort] = useState("");
  const [token, setToken] = useState<string | null>(null);
  const [fehler, setFehler] = useState<string | null>(null);
  const [widerrufen, setWiderrufen] = useState(false);
  const [sendet, setSendet] = useState(false);

  useEffect(() => {
    let aktiv = true;
    void api.GET("/api/zugang/sprachmodell").then(({ data, error }) => {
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

  async function freischalten(ereignis: FormEvent) {
    ereignis.preventDefault();
    setSendet(true);
    setWiderrufen(false);
    const { data, error } = await api.POST("/api/zugang/sprachmodell", { body: { passwort } });
    setSendet(false);
    setPasswort("");
    if (error || !data) {
      setFehler(fehlertext(error));
      return;
    }
    setFehler(null);
    setToken(data.zugangstoken);
    setStand({ freigeschaltet: true, seit: data.seit });
  }

  async function widerrufe() {
    setSendet(true);
    const { error, response } = await api.DELETE("/api/zugang/sprachmodell");
    setSendet(false);
    if (error || !response.ok) {
      setFehler(fehlertext(error));
      return;
    }
    setFehler(null);
    setToken(null);
    setWiderrufen(true);
    setStand({ freigeschaltet: false, seit: null });
  }

  const freigeschaltet = stand?.freigeschaltet === true;

  return (
    <section className="kern-stack" aria-labelledby="sprachmodell-titel">
      <h2 className="kern-heading-medium" id="sprachmodell-titel">
        Zugang für Sprachmodelle
      </h2>
      <p className="kern-body">
        Dieser Zugang ist für Apps außerhalb des Finanzmanagers; für den Chat in der Akte brauchst
        du ihn nicht. Mit ihm kann eine App mit einem Sprachmodell deine Daten im Finanzmanager lesen
        und Änderungen vorschlagen. Ändern kann sie nichts: Ein Vorschlag wirkt erst, wenn du ihn
        hier bestätigst. Nutzt die App ein Sprachmodell in der Cloud, gehen die Daten, die es liest,
        an dessen Anbieter. Willst du das nicht, nutze ein Sprachmodell, das auf deinem Rechner
        läuft.
      </p>
      {fehler && <Meldung art="danger">{fehler}</Meldung>}
      {widerrufen && (
        <Meldung art="success">
          Der Zugang ist widerrufen. Das Zugangstoken gilt nicht mehr.
        </Meldung>
      )}
      {stand && (
        <p className="kern-body">
          {freigeschaltet && stand.seit
            ? `Der Zugang ist freigeschaltet seit ${formatiereZeitpunkt(stand.seit)}.`
            : "Der Zugang ist aus."}
        </p>
      )}
      {token && (
        <div className="kern-stack">
          <p className="kern-body">Dein Zugangstoken:</p>
          <p className="fm-schluessel">
            <code>{token}</code>
          </p>
          <p className="kern-body">
            Trag es in der App ein, die das Sprachmodell nutzt. Es wird nur dieses eine Mal
            angezeigt. Wer es kennt, kann deine Daten lesen; geh damit um wie mit deinem Passwort.
          </p>
          <p className="kern-body" id="sprachmodell-konfiguration-hinweis">
            Eintrag für die Konfiguration der App, mit dem Token. Ersetze{" "}
            <code>{INSTALLATIONSVERZEICHNIS}</code> durch den Ordner, in dem der Finanzmanager
            installiert ist. So läuft die App auf diesem Rechner. Läuft der Finanzmanager auf
            einem anderen Rechner, etwa ohne Bildschirm im Heimnetz, startet die App den Befehl
            über SSH; wie das geht, ohne dass das Token in einer Befehlszeile steht, beschreibt die
            Anleitung im Abschnitt „Sprachmodelle anbinden (MCP)“.
          </p>
          <pre
            className="fm-konfiguration"
            aria-describedby="sprachmodell-konfiguration-hinweis"
            tabIndex={0}
          >
            <code>{konfigurationseintrag(token)}</code>
          </pre>
        </div>
      )}
      {stand && (
        <form onSubmit={(e) => void freischalten(e)} className="kern-stack">
          <div className="kern-form-input">
            <label className="kern-label" htmlFor="sprachmodell-passwort">
              Passwort zur Bestätigung
            </label>
            {freigeschaltet && (
              <div className="kern-hint" id="sprachmodell-hinweis">
                Ein neues Zugangstoken ersetzt das bisherige; das gilt dann sofort nicht mehr.
              </div>
            )}
            <input
              id="sprachmodell-passwort"
              type="password"
              className="kern-form-input__input"
              autoComplete="current-password"
              aria-describedby={freigeschaltet ? "sprachmodell-hinweis" : undefined}
              required
              value={passwort}
              onChange={(e) => setPasswort(e.target.value)}
            />
          </div>
          <div className="fm-aktionen">
            <button type="submit" className="kern-btn kern-btn--secondary" disabled={sendet}>
              <span className="kern-label">
                {freigeschaltet ? "Neues Zugangstoken erzeugen" : "Zugang freischalten"}
              </span>
            </button>
            {freigeschaltet && (
              <button
                type="button"
                className="kern-btn kern-btn--tertiary"
                disabled={sendet}
                onClick={() => void widerrufe()}
              >
                <span className="kern-label">Zugang widerrufen</span>
              </button>
            )}
          </div>
        </form>
      )}
    </section>
  );
}
