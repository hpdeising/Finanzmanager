// SPDX-License-Identifier: AGPL-3.0-or-later
// Rahmen jeder Seite im Layout „Haushaltsbuch“: Seitenleiste am linken Rand mit Navigation und
// unten den Angaben zu Version, Lizenz und dem Link auf den Quellcode der laufenden Version
// (AGPL-3.0 § 13). Dieser Link wird nicht entfernt. Auf schmalen Fenstern steht die Leiste
// über dem Inhalt (schicht.css).
// Ohne Anmeldung zeigt die Leiste nur den Namen; angemeldet die Navigation, „Haushalt“,
// „Zugang“ und „Abmelden“. Solange der Wiederherstellungsschlüssel nicht bestätigt ist, nur
// „Abmelden“ (E-42): Bis dahin gibt es kein normales Arbeiten.
import {
  ChartLine,
  FolderOpen,
  HandCoins,
  House,
  Inbox,
  Landmark,
  LogOut,
  PiggyBank,
  Settings,
  Upload,
  User,
  Wallet,
  type LucideIcon,
} from "lucide-react";
import { useEffect, useState, type MouseEvent, type ReactNode } from "react";

import { api, type Schemas } from "./api/client";

export interface Angemeldet {
  anmeldename: string;
  abmelden: () => void;
  /** Der Wiederherstellungsschlüssel ist noch nicht bestätigt (E-42). */
  eingeschraenkt?: boolean;
}

interface Eintrag {
  ziel: string;
  text: string;
  Symbol: LucideIcon;
}

const BEREICHE: Eintrag[] = [
  { ziel: "#/", text: "Übersicht", Symbol: House },
  { ziel: "#/akten", text: "Akten", Symbol: FolderOpen },
  { ziel: "#/konten", text: "Konten", Symbol: Landmark },
  { ziel: "#/importe", text: "Import", Symbol: Upload },
  { ziel: "#/forderungen", text: "Forderungen", Symbol: HandCoins },
  { ziel: "#/depot", text: "Depot", Symbol: ChartLine },
  { ziel: "#/liquiditaet", text: "Liquidität", Symbol: PiggyBank },
  { ziel: "#/vorschlaege", text: "Vorschläge", Symbol: Inbox },
];

const KONTO: Eintrag[] = [
  { ziel: "#/haushalt", text: "Haushalt", Symbol: Settings },
  { ziel: "#/zugang", text: "Zugang", Symbol: User },
];

/** Der Eintrag, zu dem die aktuelle Adresse gehört; die Übersicht nur bei „#/“ selbst. */
export function aktuellerEintrag(hash: string): string | null {
  const pfad = hash === "" || hash === "#" ? "#/" : hash.split("?")[0]!;
  for (const { ziel } of [...BEREICHE, ...KONTO]) {
    if (ziel === "#/" ? pfad === "#/" : pfad === ziel || pfad.startsWith(`${ziel}/`)) {
      return ziel;
    }
  }
  return null;
}

function useAktuell(): string | null {
  const [hash, setHash] = useState(() => window.location.hash);
  useEffect(() => {
    const neu = () => setHash(window.location.hash);
    window.addEventListener("hashchange", neu);
    return () => window.removeEventListener("hashchange", neu);
  }, []);
  return aktuellerEintrag(hash);
}

function Verweis({ eintrag, aktuell }: { eintrag: Eintrag; aktuell: string | null }) {
  const { ziel, text, Symbol } = eintrag;
  return (
    <a
      className="fm-leiste__eintrag"
      href={ziel}
      aria-current={aktuell === ziel ? "page" : undefined}
    >
      <Symbol aria-hidden="true" focusable="false" />
      <span>{text}</span>
    </a>
  );
}

/** Der Sprunglink setzt den Fokus auf den Inhalt, ohne die Adresse zu ändern: Die Adresse nach
 * „#“ ist hier die Seite, nicht ein Anker. */
function zumInhalt(ereignis: MouseEvent<HTMLAnchorElement>) {
  ereignis.preventDefault();
  document.getElementById("inhalt")?.focus();
}

export function Rahmen({
  children,
  angemeldet = null,
}: {
  children: ReactNode;
  angemeldet?: Angemeldet | null;
}) {
  const [info, setInfo] = useState<Schemas["Info"] | null>(null);
  const aktuell = useAktuell();

  useEffect(() => {
    void api.GET("/api/info").then(({ data }) => {
      if (data) {
        setInfo(data);
      }
    });
  }, []);

  const voll = angemeldet !== null && !angemeldet.eingeschraenkt;

  return (
    <>
      <a className="fm-sprunglink" href="#inhalt" onClick={zumInhalt}>
        Zum Inhalt
      </a>
      <div className="fm-app">
        <div className="fm-leiste">
          <nav aria-label="Hauptnavigation">
            <a className="fm-leiste__marke" href="#/">
              <span className="fm-leiste__zeichen">
                <Wallet aria-hidden="true" focusable="false" />
              </span>
              Finanzmanager
            </a>
            {voll && (
              <ul className="fm-leiste__liste">
                {BEREICHE.map((eintrag) => (
                  <li key={eintrag.ziel}>
                    <Verweis eintrag={eintrag} aktuell={aktuell} />
                  </li>
                ))}
              </ul>
            )}
          </nav>
          <div className="fm-leiste__fuss">
            {angemeldet && (
              <>
                <p className="kern-body kern-body--small fm-leiste__angemeldet">
                  Angemeldet als {angemeldet.anmeldename}
                </p>
                {voll && (
                  <ul className="fm-leiste__liste">
                    {KONTO.map((eintrag) => (
                      <li key={eintrag.ziel}>
                        <Verweis eintrag={eintrag} aktuell={aktuell} />
                      </li>
                    ))}
                  </ul>
                )}
                <button
                  type="button"
                  className="fm-leiste__eintrag fm-leiste__knopf"
                  onClick={angemeldet.abmelden}
                >
                  <LogOut aria-hidden="true" focusable="false" />
                  <span>Abmelden</span>
                </button>
              </>
            )}
            <footer className="fm-leiste__angaben kern-body kern-body--small">
              <p>
                Finanzmanager {info ? `Version ${info.version}` : ""} · Freie Software unter der
                Lizenz {info?.lizenz ?? "AGPL-3.0-or-later"}
              </p>
              <p>
                <a className="kern-link kern-link--small" href={info?.quellcode ?? "#/"}>
                  Quellcode dieser Version
                </a>{" "}
                ·{" "}
                <a className="kern-link kern-link--small" href="#/lizenzen">
                  Lizenzen
                </a>
              </p>
            </footer>
          </div>
        </div>
        <main className="kern-container fm-breite fm-inhalt" id="inhalt" tabIndex={-1}>
          {children}
        </main>
      </div>
    </>
  );
}
