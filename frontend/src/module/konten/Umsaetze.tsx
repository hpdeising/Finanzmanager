// SPDX-License-Identifier: AGPL-3.0-or-later
// Umsätze aller Konten, die die Person sieht, mit Suche und Filter (Fachkonzept Kap. 4.5, E-68).
// Summen stehen bei einem gewählten Konto in dessen Währung, sonst in Euro (Kap. 5.9, E-77).
// Der Suchtext geht im Körper der Anfrage zum Server und steht nie in der Adresse.
import { Plus, SlidersHorizontal } from "lucide-react";
import { useCallback, useEffect, useMemo, useState } from "react";

import { api, fehlertext, type Schemas } from "../../kern/api/client";
import { Dialogknopf } from "../../kern/Dialogknopf";
import { Auswahl, Haken, Knopf, Textfeld } from "../../kern/formular";
import { formatiereBetrag, istNull } from "../../kern/geld";
import { Meldung } from "../../kern/Meldung";
import { Kontenkopf } from "./Kontenkopf";
import { Sammelwahl } from "./Sammelwahl";
import {
  beschreibbar,
  kategorisierbar,
  kontotitel,
  nachMonaten,
  NICHT_LESBAR,
  RICHTUNG,
  verschiebbar,
  ZU_WECHSELKURSEN,
  type Umsatz,
} from "./texte";
import { UmsatzFormular } from "./UmsatzFormular";
import { Umsatzzeile } from "./Umsatzzeile";
import { useKategorien } from "./useKategorien";
import { useKonten } from "./useKonten";
import { Zinszeile } from "./Zinszeile";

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
  umschichtung: "Umschichtungen",
  verknuepft: "Zahlungen in anderen Bereichen",
} as const satisfies Record<Schemas["Zugehoerigkeit"], string>;

/** Was in den Summen fehlt, weil es keinen Wechselkurs gibt. */
function OhneKurs({ liste }: { liste: Liste }) {
  if (liste.ohne_kurs.length === 0) return null;
  const fehlt = liste.ohne_kurs.flatMap((o) => [
    !istNull(o.eingaenge) && `Eingänge ${formatiereBetrag(o.eingaenge, o.waehrung)}`,
    !istNull(o.ausgaenge) && `Ausgänge ${formatiereBetrag(o.ausgaenge, o.waehrung)}`,
  ]);
  return (
    <Meldung art="warning">
      In den Summen fehlen Beträge ohne Wechselkurs: {fehlt.filter(Boolean).join(" · ")}.{" "}
      <a className="kern-link" href={ZU_WECHSELKURSEN}>
        Kurs eintragen
      </a>
    </Meldung>
  );
}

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
  const [auswahl, setAuswahl] = useState<ReadonlySet<string>>(new Set());
  const [filterOffen, setFilterOffen] = useState(false);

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
    blaettere(1);
  };
  function blaettere(ziel: number) {
    setSeite(ziel);
    setAuswahl(new Set());
  }
  const geaendert = useCallback(() => {
    setStand((n) => n + 1);
    ladeKonten();
  }, [ladeKonten]);
  const ersetze = (neu: Umsatz) =>
    setListe(
      (alt) => alt && { ...alt, umsaetze: alt.umsaetze.map((u) => (u.id === neu.id ? neu : u)) },
    );
  const waehle = (ids: string[], gewaehlt: boolean) =>
    setAuswahl((alt) => {
      const neu = new Set(alt);
      for (const id of ids) {
        if (gewaehlt) neu.add(id);
        else neu.delete(id);
      }
      return neu;
    });

  const eigene = beschreibbar(konten ?? []);
  const seiten = liste ? Math.max(1, Math.ceil(liste.eintraege / liste.je_seite)) : 1;
  const aktive = [
    filter.konto,
    filter.von,
    filter.bis,
    filter.stand === "zaehlt" ? "" : filter.stand,
    filter.kategorie,
    filter.art,
  ].filter((wert) => wert !== "").length;
  const gefiltert = aktive > 0 || filter.suche.trim() !== "";
  const monate = useMemo(() => nachMonaten(liste?.umsaetze ?? [], (u) => u.buchungstag), [liste]);
  const waehlbar = (liste?.umsaetze ?? []).filter(
    (u) => kategorisierbar(u) || verschiebbar(konten ?? [], u),
  );
  const gewaehlte = waehlbar.filter((u) => auswahl.has(u.id));
  const zinsmonate = new Map(
    (liste?.zinsmonate ?? []).flatMap((z) => z.umsatz_ids.map((id) => [id, z] as const)),
  );
  // Was zugeklappt ist, wählt „Alle auf dieser Seite“ nicht mit aus.
  const alle = waehlbar.filter((u) => !zinsmonate.has(u.id));
  const mitKonto = filter.konto === "" && (konten ?? []).length > 1;
  const zeile = (u: Umsatz) => (
    <Umsatzzeile
      key={u.id}
      umsatz={u}
      konten={konten ?? []}
      kategorien={kategorien ?? []}
      mitKonto={mitKonto}
      ausgewaehlt={auswahl.has(u.id)}
      waehle={(ja) => waehle([u.id], ja)}
      ersetze={ersetze}
      geaendert={geaendert}
    />
  );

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
          <div className="fm-suchleiste" role="search" aria-label="Umsätze durchsuchen">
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
            <button
              type="button"
              className="kern-btn kern-btn--secondary fm-suchleiste__knopf"
              aria-expanded={filterOffen}
              aria-controls="f-felder"
              onClick={() => setFilterOffen((offen) => !offen)}
            >
              <SlidersHorizontal aria-hidden="true" className="fm-symbol" />
              <span className="kern-label">{aktive > 0 ? `Filter (${aktive})` : "Filter"}</span>
            </button>
            <div
              id="f-felder"
              className="fm-formular fm-suchleiste__felder"
              data-offen={filterOffen}
            >
              <Auswahl
                id="f-konto"
                label="Konto"
                leer="Alle Konten"
                werte={(konten ?? []).map((k) => [k.id, kontotitel(konten ?? [], k.id)] as const)}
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
                  {formatiereBetrag(liste.eingaenge, liste.waehrung)} · Ausgänge{" "}
                  {formatiereBetrag(liste.ausgaenge, liste.waehrung)}
                  {liste.umgerechnet && " · teils umgerechnet"}
                </p>
                <OhneKurs liste={liste} />
                {alle.length > 1 && (
                  <Haken
                    id="alle-waehlen"
                    label="Alle auf dieser Seite auswählen, die sich einordnen lassen"
                    wert={alle.every((u) => auswahl.has(u.id))}
                    setWert={(ja) =>
                      waehle(
                        alle.map((u) => u.id),
                        ja,
                      )
                    }
                  />
                )}
                {monate.map(({ monat, eintraege }) => (
                  <section key={monat} aria-label={monat}>
                    <h3 className="fm-monat">{monat}</h3>
                    <ul className="fm-zeilen">
                      {eintraege.map((u) => {
                        const zinsen = zinsmonate.get(u.id);
                        if (!zinsen) return zeile(u);
                        if (zinsen.umsatz_ids[0] !== u.id) return null;
                        return (
                          <Zinszeile
                            key={`zinsen-${u.id}`}
                            zinsen={zinsen}
                            waehrung={u.waehrung}
                            monat={monat}
                            konto={mitKonto ? kontotitel(konten ?? [], u.bankkonto_id) : null}
                          >
                            {eintraege.filter((e) => zinsen.umsatz_ids.includes(e.id)).map(zeile)}
                          </Zinszeile>
                        );
                      })}
                    </ul>
                  </section>
                ))}
                {gewaehlte.length > 0 && (
                  <Sammelwahl
                    umsaetze={gewaehlte}
                    konten={konten ?? []}
                    kategorien={kategorien ?? []}
                    aufheben={() => setAuswahl(new Set())}
                    verkleinere={(rest) => setAuswahl(new Set(rest.map((u) => u.id)))}
                    fertig={() => {
                      setAuswahl(new Set());
                      geaendert();
                    }}
                  />
                )}
                {seiten > 1 && (
                  <nav className="fm-neben" aria-label="Seiten">
                    <Knopf
                      art="secondary"
                      gesperrt={seite <= 1}
                      onClick={() => blaettere(seite - 1)}
                    >
                      Neuere
                    </Knopf>
                    <span className="kern-body">
                      Seite {seite} von {seiten}
                    </span>
                    <Knopf
                      art="secondary"
                      gesperrt={seite >= seiten}
                      onClick={() => blaettere(seite + 1)}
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
