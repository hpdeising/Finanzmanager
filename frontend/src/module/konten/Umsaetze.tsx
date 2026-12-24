// SPDX-License-Identifier: AGPL-3.0-or-later
// Umsätze aller Konten, die die Person sieht, mit Suche und Filter (Fachkonzept Kap. 4.5, E-68).
// Der Suchtext geht im Körper der Anfrage zum Server und steht nie in der Adresse.
import { Plus } from "lucide-react";
import { useCallback, useEffect, useState } from "react";

import { api, fehlertext, type Schemas } from "../../kern/api/client";
import { Dialogknopf } from "../../kern/Dialogknopf";
import { Auswahl, Knopf, Textfeld } from "../../kern/formular";
import { formatiereBetrag } from "../../kern/geld";
import { Meldung } from "../../kern/Meldung";
import { Kontenkopf } from "./Kontenkopf";
import { beschreibbar, kontoname, NICHT_LESBAR, RICHTUNG } from "./texte";
import { UmsatzFormular } from "./UmsatzFormular";
import { Umsatzzeile } from "./Umsatzzeile";
import { useKategorien } from "./useKategorien";
import { useKonten } from "./useKonten";

type Liste = Schemas["UmsatzlisteAusgabe"];
type Suche = Schemas["Umsatzsuche"];

const STAND = {
  zaehlt: "Gebucht oder offen",
  moegliche_dublette: "Vielleicht doppelt",
  dublette: "Dubletten",
  storniert: "Storniert",
} as const;

const ART = {
  haushalt: "Einnahmen und Ausgaben",
  umbuchung: "Umbuchungen",
  verknuepft: "Zahlungen in anderen Bereichen",
} as const satisfies Record<Schemas["Zugehoerigkeit"], string>;

/** Wert der Auswahl für Umsätze ohne Kategorie. */
const OHNE = "ohne";

/** So lange wartet die Suche nach der letzten Eingabe, in Millisekunden. */
const RUHE = 300;

interface Filter {
  konto: string;
  suche: string;
  von: string;
  bis: string;
  stand: keyof typeof STAND;
  art: keyof typeof ART | "";
  kategorie: string;
}

function abfrage(f: Filter, seite: number): Suche {
  return {
    seite,
    konto_id: f.konto || null,
    suche: f.suche.trim() || null,
    von: f.von || null,
    bis: f.bis || null,
    ohne_kategorie: f.kategorie === OHNE,
    kategorie_id: f.kategorie === OHNE ? null : f.kategorie || null,
    zugehoerigkeit: f.art || null,
    ...(f.stand === "zaehlt" ? {} : { staende: [f.stand] }),
  } as Suche;
}

export function Umsaetze({ kontoId = "" }: { kontoId?: string | undefined }) {
  const { konten, fehler: ladefehler, lade: ladeKonten } = useKonten();
  const { kategorien } = useKategorien();
  const [filter, setFilter] = useState<Filter>({
    konto: kontoId,
    suche: "",
    von: "",
    bis: "",
    stand: "zaehlt",
    art: "",
    kategorie: "",
  });
  const [seite, setSeite] = useState(1);
  const [liste, setListe] = useState<Liste | null>(null);
  const [fehler, setFehler] = useState<string | null>(null);
  const [stand, setStand] = useState(0);

  useEffect(() => {
    let aktiv = true;
    const wecker = setTimeout(
      () => {
        void api
          .POST("/api/konten/umsaetze/suche", { body: abfrage(filter, seite) })
          .then(({ data, error }) => {
            if (!aktiv) return;
            setFehler(data ? null : fehlertext(error));
            if (data) setListe(data);
          });
      },
      stand === 0 && filter.suche === "" ? 0 : RUHE,
    );
    return () => {
      aktiv = false;
      clearTimeout(wecker);
    };
  }, [filter, seite, stand]);

  const setze = (teil: Partial<Filter>) => {
    setFilter((alt) => ({ ...alt, ...teil }));
    setSeite(1);
  };
  const geaendert = useCallback(() => {
    setStand((n) => n + 1);
    ladeKonten();
  }, [ladeKonten]);

  const eigene = beschreibbar(konten ?? []);
  const seiten = liste ? Math.max(1, Math.ceil(liste.anzahl / liste.je_seite)) : 1;
  const gefiltert =
    filter.suche.trim() !== "" ||
    filter.von !== "" ||
    filter.bis !== "" ||
    filter.konto !== "" ||
    filter.stand !== "zaehlt" ||
    filter.art !== "" ||
    filter.kategorie !== "";

  return (
    <article className="kern-stack fm-reiterinhalt">
      <Kontenkopf aktiv="#/konten/umsaetze" />
      {(fehler ?? ladefehler) && <Meldung art="danger">{fehler ?? ladefehler}</Meldung>}
      {konten !== null && konten.length === 0 ? (
        <p className="kern-body">
          Umsätze gehören zu einem Konto.{" "}
          <a className="kern-link" href="#/konten">
            Lege zuerst ein Konto an.
          </a>
        </p>
      ) : (
        <>
          {eigene.length > 0 && (
            <div className="fm-aktionsleiste">
              <Dialogknopf text="Umsatz erfassen" Symbol={Plus} haupt>
                {(schliessen) => (
                  <UmsatzFormular
                    konten={eigene}
                    kontoId={eigene.some((k) => k.id === filter.konto) ? filter.konto : ""}
                    fertig={() => {
                      schliessen();
                      geaendert();
                    }}
                  />
                )}
              </Dialogknopf>
            </div>
          )}
          <div className="fm-formular" role="search" aria-label="Umsätze durchsuchen">
            <Textfeld
              id="f-suche"
              label="Suchen"
              hinweis="In Gegenüber, Zweck, IBAN und Notiz."
              type="search"
              filter
              wert={filter.suche}
              setWert={(suche) => setze({ suche })}
              maxLength={200}
            />
            <Auswahl
              id="f-konto"
              label="Konto"
              leer="Alle Konten"
              werte={(konten ?? []).map((k) => [k.id, kontoname(k)] as const)}
              wert={filter.konto}
              setWert={(konto) => setze({ konto })}
            />
            <Textfeld
              id="f-von"
              label="Von"
              type="date"
              filter
              wert={filter.von}
              setWert={(von) => setze({ von })}
            />
            <Textfeld
              id="f-bis"
              label="Bis"
              type="date"
              filter
              wert={filter.bis}
              setWert={(bis) => setze({ bis })}
            />
            <Auswahl
              id="f-stand"
              label="Stand"
              werte={Object.entries(STAND) as [keyof typeof STAND, string][]}
              wert={filter.stand}
              setWert={(s) => setze({ stand: s })}
            />
            <Auswahl
              id="f-kategorie"
              label="Kategorie"
              leer="Alle"
              werte={[
                [OHNE, "Ohne Kategorie"] as const,
                ...(kategorien ?? []).map(
                  (k) => [k.id, `${k.name ?? NICHT_LESBAR} (${RICHTUNG[k.richtung]})`] as const,
                ),
              ]}
              wert={filter.kategorie}
              setWert={(kategorie) => setze({ kategorie })}
            />
            <Auswahl<Filter["art"]>
              id="f-art"
              label="Zugehörigkeit"
              leer="Alle"
              werte={Object.entries(ART) as [keyof typeof ART, string][]}
              wert={filter.art}
              setWert={(art) => setze({ art })}
            />
          </div>
          <section className="kern-stack" aria-labelledby="umsatzliste">
            <h2 className="kern-heading-medium" id="umsatzliste">
              Umsätze
            </h2>
            {liste === null ? (
              !fehler && <p className="kern-body">Lädt …</p>
            ) : liste.anzahl === 0 ? (
              <p className="kern-body" role="status">
                {gefiltert
                  ? "Keine Umsätze zu dieser Auswahl."
                  : "Noch keine Umsätze. Erfasse einen oder lies auf der Seite Konten einen Kontoauszug ein."}
              </p>
            ) : (
              <>
                <p className="kern-body" role="status">
                  {liste.anzahl === 1 ? "1 Umsatz" : `${liste.anzahl} Umsätze`} · Eingänge{" "}
                  {formatiereBetrag(liste.eingaenge)} · Ausgänge {formatiereBetrag(liste.ausgaenge)}
                </p>
                <ul className="fm-eintraege">
                  {liste.umsaetze.map((u) => (
                    <Umsatzzeile
                      key={u.id}
                      umsatz={u}
                      konten={konten ?? []}
                      kategorien={kategorien ?? []}
                      geaendert={geaendert}
                    />
                  ))}
                </ul>
                {seiten > 1 && (
                  <nav className="fm-neben" aria-label="Seiten">
                    <Knopf
                      art="secondary"
                      gesperrt={seite <= 1}
                      onClick={() => setSeite((s) => s - 1)}
                    >
                      Neuere
                    </Knopf>
                    <span className="kern-body">
                      Seite {seite} von {seiten}
                    </span>
                    <Knopf
                      art="secondary"
                      gesperrt={seite >= seiten}
                      onClick={() => setSeite((s) => s + 1)}
                    >
                      Ältere
                    </Knopf>
                  </nav>
                )}
              </>
            )}
          </section>
        </>
      )}
    </article>
  );
}
