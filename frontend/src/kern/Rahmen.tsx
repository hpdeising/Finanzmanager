// SPDX-License-Identifier: AGPL-3.0-or-later
// Rahmen jeder Seite: Kopf mit Navigation und Fuß mit Version, Lizenz und Link auf den
// Quellcode der laufenden Version (AGPL-3.0 § 13). Dieser Link wird nicht entfernt.
// Ohne Anmeldung zeigt der Kopf nur den Namen; angemeldet die Navigation, „Haushalt“, „Zugang“
// und „Abmelden“. Solange der Wiederherstellungsschlüssel nicht bestätigt ist, nur „Abmelden“
// (E-42): Bis dahin gibt es kein normales Arbeiten.
import { useEffect, useState, type ReactNode } from "react";

import { api, type Schemas } from "./api/client";

export interface Angemeldet {
  anmeldename: string;
  abmelden: () => void;
  /** Der Wiederherstellungsschlüssel ist noch nicht bestätigt (E-42). */
  eingeschraenkt?: boolean;
}

export function Rahmen({
  children,
  angemeldet = null,
}: {
  children: ReactNode;
  angemeldet?: Angemeldet | null;
}) {
  const [info, setInfo] = useState<Schemas["Info"] | null>(null);

  useEffect(() => {
    void api.GET("/api/info").then(({ data }) => {
      if (data) {
        setInfo(data);
      }
    });
  }, []);

  return (
    <>
      <header className="fm-kopf">
        <div className="kern-container fm-breite">
          <nav aria-label="Hauptnavigation" className="fm-navigation">
            <a className="kern-link fm-marke" href="#/">
              Finanzmanager
            </a>
            {angemeldet && !angemeldet.eingeschraenkt && (
              <>
                <a className="kern-link" href="#/">
                  Übersicht
                </a>
                <a className="kern-link" href="#/akten">
                  Akten
                </a>
                <a className="kern-link" href="#/importe">
                  Import
                </a>
                {/* Vorschlag für den Wortlaut, den Henry entscheidet (M9b). */}
                <a className="kern-link" href="#/liquiditaet">
                  Liquidität
                </a>
              </>
            )}
            {angemeldet && (
              <span className="fm-benutzer">
                <span className="kern-body kern-body--small">
                  Angemeldet als {angemeldet.anmeldename}
                </span>
                {!angemeldet.eingeschraenkt && (
                  <>
                    <a className="kern-link" href="#/haushalt">
                      Haushalt
                    </a>
                    <a className="kern-link" href="#/zugang">
                      Zugang
                    </a>
                  </>
                )}
                <button
                  type="button"
                  className="kern-btn kern-btn--tertiary"
                  onClick={angemeldet.abmelden}
                >
                  <span className="kern-label">Abmelden</span>
                </button>
              </span>
            )}
          </nav>
        </div>
      </header>
      <main className="kern-container fm-breite fm-inhalt" id="inhalt">
        {children}
      </main>
      <footer className="kern-container fm-breite fm-fuss">
        <p className="kern-body kern-body--small">
          Finanzmanager {info ? `Version ${info.version}` : ""} · Freie Software unter der
          Lizenz {info?.lizenz ?? "AGPL-3.0-or-later"} ·{" "}
          <a className="kern-link kern-link--small" href={info?.quellcode ?? "#/"}>
            Quellcode dieser Version
          </a>{" "}
          ·{" "}
          <a className="kern-link kern-link--small" href="#/lizenzen">
            Lizenzen
          </a>
        </p>
      </footer>
    </>
  );
}
