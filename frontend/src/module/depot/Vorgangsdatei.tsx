// SPDX-License-Identifier: AGPL-3.0-or-later
// Vorgänge aus einer CSV- oder Excel-Datei: Spalten zuordnen, ansehen, übernehmen (Fachkonzept E-71,
// E-79).
import { useState, type FormEvent } from "react";

import { api, fehlertext, type Schemas } from "../../kern/api/client";
import type { Dateiauswahl } from "../../kern/datei";
import { formatiereDatum } from "../../kern/datum";
import { Absenden, Auswahl, Haken, Knopf, paare } from "../../kern/formular";
import { formatiereBetrag, istNull } from "../../kern/geld";
import { Meldung } from "../../kern/Meldung";
import { Dateiwahl, Spaltenwahl, vermutet, type Gelesen } from "./Datei";
import { stuecktext, VORGANGSART, WERTPAPIERART, type Vorgangsart } from "./texte";

type Zuordnung = Schemas["Vorgangszuordnung"];
type Zeile = Schemas["VorgangszeileAusgabe"];

// Eine Teilung hat keinen Betrag und keine Stückzahl; sie lässt sich nur von Hand erfassen.
const ARTEN = paare(VORGANGSART).filter(([art]) => art !== "teilung");
const MUSTER: [Vorgangsart, RegExp][] = [
  ["verkauf", /verkauf|sell/i],
  ["kauf", /kauf|buy|sparplan/i],
  ["ausschuettung", /aussch|dividende|ertr[aä]g/i],
];
const FELDER = [
  ["name", "Name des Wertpapiers", /name|bezeichnung|wertpapier/i],
  ["stueck", "Stückzahl", /st(ü|ue)ck|anzahl|nominal|menge/i],
  ["betrag", "Betrag", /betrag|kurswert/i],
  ["gebuehr", "Gebühr", /geb(ü|ue)hr|provision|entgelt/i],
  ["steuer", "Steuer", /steuer/i],
  ["einstand", "Einstand", /einstand/i],
] as const;
type Feld = (typeof FELDER)[number][0];

function Zuordnen({
  gelesen,
  zugeordnet,
}: {
  gelesen: Gelesen;
  zugeordnet: (zuordnung: Zuordnung) => Promise<string | null>;
}) {
  const { spalten } = gelesen;
  const [tag, setTag] = useState(vermutet(spalten, /datum|tag$/i));
  const [isin, setIsin] = useState(vermutet(spalten, /isin/i));
  const [art, setArt] = useState(vermutet(spalten, /^(art|typ|vorgang|transaktion)/i));
  const [fest, setFest] = useState<Vorgangsart>("kauf");
  const [arten, setArten] = useState<Record<string, Vorgangsart | "">>({});
  const [felder, setFelder] = useState(
    () =>
      Object.fromEntries(FELDER.map(([f, , m]) => [f, vermutet(spalten, m)])) as Record<
        Feld,
        string
      >,
  );
  const [neueArt, setNeueArt] = useState<Zuordnung["art_neuer_wertpapiere"]>("etf");
  const [fehler, setFehler] = useState<string | null>(null);
  const [laeuft, setLaeuft] = useState(false);

  const werte = spalten.find((s) => s.name === art)?.werte;
  const gewaehlt = (wert: string) =>
    arten[wert] ?? MUSTER.find(([, muster]) => muster.test(wert))?.[0] ?? "";

  async function absenden(ereignis: FormEvent) {
    ereignis.preventDefault();
    if (!tag || !isin) return setFehler("Wähle die Spalten für Tag und ISIN.");
    const uebersetzt = Object.fromEntries(
      (werte ?? []).map((w) => [w, gewaehlt(w)] as const).filter(([, a]) => a !== ""),
    ) as Record<string, Vorgangsart>;
    if (art && Object.keys(uebersetzt).length === 0) {
      return setFehler("Sage bei mindestens einem Wert, was er bedeutet.");
    }
    setLaeuft(true);
    const meldung = await zugeordnet({
      tag,
      isin,
      ...(art ? { art, arten: uebersetzt } : { art_fest: fest }),
      ...Object.fromEntries(Object.entries(felder).filter(([, spalte]) => spalte !== "")),
      art_neuer_wertpapiere: neueArt,
    } as Zuordnung);
    setLaeuft(false);
    setFehler(meldung);
  }

  return (
    <form className="kern-stack" onSubmit={(e) => void absenden(e)} aria-label="Spalten zuordnen">
      <h2 className="kern-heading-medium">Welche Spalte enthält was?</h2>
      {fehler && <Meldung art="danger">{fehler}</Meldung>}
      <Spaltenwahl id="c-tag" label="Tag" spalten={spalten} wert={tag} setWert={setTag} />
      <Spaltenwahl id="c-isin" label="ISIN" spalten={spalten} wert={isin} setWert={setIsin} />
      <Spaltenwahl
        id="c-art"
        label="Art des Vorgangs"
        optional
        spalten={spalten}
        wert={art}
        setWert={setArt}
      />
      {art === "" && (
        <Auswahl id="c-fest" label="Alle Zeilen sind" werte={ARTEN} wert={fest} setWert={setFest} />
      )}
      {art !== "" &&
        (werte ? (
          <fieldset className="kern-fieldset">
            <legend className="kern-label">Was bedeuten die Werte in „{art}“?</legend>
            <div className="kern-fieldset__body kern-stack">
              {werte.map((w, stelle) => (
                <Auswahl
                  key={w}
                  id={`c-wert-${stelle}`}
                  label={w || "(leer)"}
                  leer="Übergehen"
                  werte={ARTEN}
                  wert={gewaehlt(w)}
                  setWert={(a) => setArten({ ...arten, [w]: a })}
                />
              ))}
            </div>
          </fieldset>
        ) : (
          <Meldung art="warning">
            In dieser Spalte stehen zu viele verschiedene Werte. Wähle eine andere.
          </Meldung>
        ))}
      {FELDER.map(([feld, label]) => (
        <Spaltenwahl
          key={feld}
          id={`c-${feld}`}
          label={label}
          optional
          spalten={spalten}
          wert={felder[feld]}
          setWert={(spalte) => setFelder({ ...felder, [feld]: spalte })}
        />
      ))}
      <p className="kern-body">
        Eine Steuererstattung erkennt das Programm nicht. Berichtige den Vorgang danach und gib die
        Steuer mit Minus ein.
      </p>
      <Auswahl
        id="c-neueart"
        label="Neue Wertpapiere sind"
        hinweis="Wertpapiere, die es bei dir noch nicht gibt, legt das Programm damit an."
        werte={paare(WERTPAPIERART)}
        wert={neueArt ?? "etf"}
        setWert={setNeueArt}
      />
      <Absenden laeuft={laeuft}>Zeilen ansehen</Absenden>
    </form>
  );
}

function Vorschauzeile({
  z,
  gewaehlt,
  waehle,
}: {
  z: Zeile;
  gewaehlt: boolean;
  waehle: (an: boolean) => void;
}) {
  const was = `${z.art ? VORGANGSART[z.art] : "Vorgang"} ${z.name ?? z.isin ?? ""}`.trim();
  const geld = (name: string, wert: string | null) =>
    wert !== null && !istNull(wert) && `${name} ${formatiereBetrag(wert)}`;
  return (
    <li className="fm-stapel-eng">
      {z.stand === "fehler" ? (
        <p className="fm-fett">
          Zeile {z.nummer}: {z.fehler}
        </p>
      ) : (
        <>
          <Haken
            id={`c-zeile-${z.nummer}`}
            label={`${was}, Zeile ${z.nummer}`}
            wert={gewaehlt}
            setWert={waehle}
          />
          <p className="fm-klein fm-leise fm-umbruch">
            {[
              formatiereDatum(z.tag),
              z.stueck && stuecktext(z.stueck, undefined),
              geld("Betrag", z.betrag),
              geld("Gebühr", z.gebuehr),
              geld("Steuer", z.steuer),
              z.neues_wertpapier && "Neues Wertpapier",
            ]
              .filter(Boolean)
              .join(" · ")}
          </p>
          {z.stand === "moegliche_dublette" && (
            <p>
              <span className="fm-etikett">Gibt es vielleicht schon</span>
            </p>
          )}
        </>
      )}
    </li>
  );
}

export function Vorgangsdatei({
  depotId,
  uebernommen,
  gewaehlt,
}: {
  depotId: string;
  uebernommen: () => void;
  gewaehlt?: ((wahl: Dateiauswahl | null) => void) | undefined;
}) {
  const [gelesen, setGelesen] = useState<Gelesen | null>(null);
  const [zuordnung, setZuordnung] = useState<Zuordnung | null>(null);
  const [vorschau, setVorschau] = useState<Schemas["VorgangsdateiAusgabe"] | null>(null);
  const [wahl, setWahl] = useState<Set<number>>(new Set());
  const [fehler, setFehler] = useState<string | null>(null);
  const [anzahl, setAnzahl] = useState<number | null>(null);
  const [laeuft, setLaeuft] = useState(false);
  const pfad = { params: { path: { depot_id: depotId } } };

  async function ansehen(neu: Zuordnung): Promise<string | null> {
    if (!gelesen) return null;
    const { data, error } = await api.POST("/api/depot/depots/{depot_id}/csv/vorschau", {
      ...pfad,
      body: { ...gelesen.datei, dateiformat: gelesen.dateiformat, spalten: neu },
    });
    if (!data) return fehlertext(error);
    setZuordnung(neu);
    setVorschau(data);
    setWahl(new Set(data.zeilen.filter((z) => z.stand === "neu").map((z) => z.nummer)));
    return null;
  }

  async function uebernehmen() {
    if (!gelesen || !zuordnung) return;
    setLaeuft(true);
    const { data, error } = await api.POST("/api/depot/depots/{depot_id}/csv", {
      ...pfad,
      body: {
        ...gelesen.datei,
        dateiformat: gelesen.dateiformat,
        spalten: zuordnung,
        zeilen: [...wahl],
      },
    });
    setLaeuft(false);
    if (!data) return setFehler(fehlertext(error));
    setAnzahl(data.anzahl);
    setGelesen(null);
    setVorschau(null);
    setFehler(null);
    uebernommen();
  }

  const ansicht = gelesen && vorschau && (
    <section aria-labelledby="c-vorschau" className="kern-stack">
      <h2 className="kern-heading-medium" id="c-vorschau">
        Was in der Datei steht
      </h2>
      {fehler && <Meldung art="danger">{fehler}</Meldung>}
      <p className="kern-body">
        Übernommen wird, was angehakt ist.
        {vorschau.uebergangen > 0 && ` Übergangene Zeilen: ${vorschau.uebergangen}.`}
      </p>
      <ul className="fm-eintraege">
        {vorschau.zeilen.map((z) => (
          <Vorschauzeile
            key={z.nummer}
            z={z}
            gewaehlt={wahl.has(z.nummer)}
            waehle={(an) => {
              const neu = new Set(wahl);
              if (an) neu.add(z.nummer);
              else neu.delete(z.nummer);
              setWahl(neu);
            }}
          />
        ))}
      </ul>
      <div className="fm-aktionsleiste">
        <button
          type="button"
          className="kern-btn kern-btn--primary"
          disabled={laeuft || wahl.size === 0}
          onClick={() => void uebernehmen()}
        >
          <span className="kern-label">
            {wahl.size === 1 ? "1 Vorgang übernehmen" : `${wahl.size} Vorgänge übernehmen`}
          </span>
        </button>
        <Knopf onClick={() => setVorschau(null)}>Zurück zu den Spalten</Knopf>
      </div>
    </section>
  );
  return (
    <>
      {ansicht}
      {/* Versteckt statt entfernt: Zurück zu den Spalten findet die Zuordnung noch vor. */}
      <div hidden={vorschau !== null}>
        <div className="kern-stack">
          {anzahl !== null && !gelesen && (
            <Meldung art="success">
              {anzahl === 1 ? "Ein Vorgang ist" : `${anzahl} Vorgänge sind`} im Depot.
            </Meldung>
          )}
          <Dateiwahl gelesen={setGelesen} gewaehlt={gewaehlt} />
          {gelesen && <Zuordnen key={`${gelesen.datei.blatt} ${gelesen.datei.datei}`} gelesen={gelesen} zugeordnet={ansehen} />}
        </div>
      </div>
    </>
  );
}
