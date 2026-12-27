// SPDX-License-Identifier: AGPL-3.0-or-later
// Kurse aus einer CSV- oder Excel-Datei einlesen (Fachkonzept E-71, E-79). Jeder Kurs hat ein
// Datum: aus einer Spalte oder eines für alle Zeilen.
import { useState, type FormEvent } from "react";

import { api, fehlertext, type Schemas } from "../../kern/api/client";
import { formatiereDatum, heute } from "../../kern/datum";
import { Absenden, Knopf, Textfeld } from "../../kern/formular";
import { formatiereZahl } from "../../kern/geld";
import { Meldung } from "../../kern/Meldung";
import { Dateiwahl, Spaltenwahl, vermutet, type Gelesen } from "./Datei";
import { Depotkopf } from "./Kopf";
import { NICHT_LESBAR } from "./texte";

type Zuordnung = Schemas["Kurszuordnung"];

function Zuordnen({
  gelesen,
  zugeordnet,
}: {
  gelesen: Gelesen;
  zugeordnet: (zuordnung: Zuordnung) => Promise<string | null>;
}) {
  const { spalten } = gelesen;
  const [isin, setIsin] = useState(vermutet(spalten, /isin/i));
  const [kurs, setKurs] = useState(vermutet(spalten, /kurs(?!wert)|preis/i));
  const [tag, setTag] = useState(vermutet(spalten, /datum|tag$/i));
  const [fest, setFest] = useState(heute());
  const [fehler, setFehler] = useState<string | null>(null);
  const [laeuft, setLaeuft] = useState(false);

  async function absenden(ereignis: FormEvent) {
    ereignis.preventDefault();
    if (!isin || !kurs) return setFehler("Wähle die Spalten für ISIN und Kurs.");
    setLaeuft(true);
    const meldung = await zugeordnet({ isin, kurs, ...(tag ? { tag } : { tag_fest: fest }) });
    setLaeuft(false);
    setFehler(meldung);
  }

  return (
    <form className="kern-stack" onSubmit={(e) => void absenden(e)} aria-label="Spalten zuordnen">
      <h2 className="kern-heading-medium">Welche Spalte enthält was?</h2>
      {fehler && <Meldung art="danger">{fehler}</Meldung>}
      <Spaltenwahl id="c-isin" label="ISIN" spalten={spalten} wert={isin} setWert={setIsin} />
      <Spaltenwahl
        id="c-kurs"
        label="Kurs"
        hinweis="In Euro je Stück, bei Anleihen in Prozent."
        spalten={spalten}
        wert={kurs}
        setWert={setKurs}
      />
      <Spaltenwahl
        id="c-tag"
        label="Tag des Kurses"
        optional
        spalten={spalten}
        wert={tag}
        setWert={setTag}
      />
      {tag === "" && (
        <Textfeld
          id="c-fest"
          label="Alle Kurse sind vom"
          type="date"
          bisHeute
          wert={fest}
          setWert={setFest}
        />
      )}
      <Absenden laeuft={laeuft}>Kurse ansehen</Absenden>
    </form>
  );
}

export function Kursdatei() {
  const [gelesen, setGelesen] = useState<Gelesen | null>(null);
  const [zuordnung, setZuordnung] = useState<Zuordnung | null>(null);
  const [vorschau, setVorschau] = useState<Schemas["KursdateiAusgabe"] | null>(null);
  const [fehler, setFehler] = useState<string | null>(null);
  const [anzahl, setAnzahl] = useState<number | null>(null);
  const [laeuft, setLaeuft] = useState(false);

  async function ansehen(neu: Zuordnung): Promise<string | null> {
    if (!gelesen) return null;
    const { data, error } = await api.POST("/api/depot/kurse/csv/vorschau", {
      body: { ...gelesen.datei, dateiformat: gelesen.dateiformat, spalten: neu },
    });
    if (!data) return fehlertext(error);
    setZuordnung(neu);
    setVorschau(data);
    return null;
  }

  async function uebernehmen() {
    if (!gelesen || !zuordnung) return;
    setLaeuft(true);
    const { data, error } = await api.POST("/api/depot/kurse/csv", {
      body: { ...gelesen.datei, dateiformat: gelesen.dateiformat, spalten: zuordnung },
    });
    setLaeuft(false);
    if (!data) return setFehler(fehlertext(error));
    setAnzahl(data.anzahl);
    setGelesen(null);
    setVorschau(null);
    setFehler(null);
  }

  const gute = vorschau?.zeilen.filter((z) => z.stand !== "fehler").length ?? 0;
  return (
    <article className="kern-stack fm-reiterinhalt">
      <Depotkopf aktiv="#/depot/kurse" />
      {gelesen && vorschau && (
        <section aria-labelledby="c-vorschau" className="kern-stack">
          <h2 className="kern-heading-medium" id="c-vorschau">
            Kurse in der Datei
          </h2>
          {fehler && <Meldung art="danger">{fehler}</Meldung>}
          <p className="kern-body">
            Einen Kurs, den es für denselben Tag schon gibt, ersetzt der neue.
            {vorschau.uebergangen > 0 &&
              ` Zeilen zu Wertpapieren, die du nicht führst: ${vorschau.uebergangen}.`}
          </p>
          <ul className="fm-eintraege">
            {vorschau.zeilen.map((z) => (
              <li key={z.nummer} className="fm-stapel-eng">
                {z.stand === "fehler" ? (
                  <p className="fm-fett">
                    Zeile {z.nummer}: {z.fehler}
                  </p>
                ) : (
                  <div className="fm-neben fm-zwischen">
                    <span className="fm-umbruch">
                      {z.name ?? NICHT_LESBAR}, {formatiereDatum(z.tag)}
                    </span>
                    <span className="fm-fett fm-betrag">{z.kurs && formatiereZahl(z.kurs)}</span>
                  </div>
                )}
              </li>
            ))}
          </ul>
          <div className="fm-aktionsleiste">
            <button
              type="button"
              className="kern-btn kern-btn--primary"
              disabled={laeuft || gute === 0}
              onClick={() => void uebernehmen()}
            >
              <span className="kern-label">
                {gute === 1 ? "1 Kurs übernehmen" : `${gute} Kurse übernehmen`}
              </span>
            </button>
            <Knopf onClick={() => setVorschau(null)}>Zurück zu den Spalten</Knopf>
          </div>
        </section>
      )}
      {/* Versteckt statt entfernt: Zurück zu den Spalten findet die Zuordnung noch vor. */}
      <div hidden={vorschau !== null}>
        <div className="kern-stack">
          <p className="kern-body">
            Übernommen werden nur Kurse zu Wertpapieren, die du schon angelegt hast.
          </p>
          {anzahl !== null && !gelesen && (
            <Meldung art="success">
              {anzahl === 1 ? "Ein Kurs ist" : `${anzahl} Kurse sind`} gespeichert.{" "}
              <a className="kern-link" href="#/depot/wertpapiere">
                Wertpapiere ansehen
              </a>
            </Meldung>
          )}
          <Dateiwahl gelesen={setGelesen} />
          {gelesen && <Zuordnen key={`${gelesen.datei.blatt} ${gelesen.datei.datei}`} gelesen={gelesen} zugeordnet={ansehen} />}
        </div>
      </div>
    </article>
  );
}
