// SPDX-License-Identifier: AGPL-3.0-or-later
// Kontoauszug einlesen (Fachkonzept Kap. 8, E-68, E-76, E-78, E-79): Datei wählen, erkannte Konten und
// Änderungen ansehen, einlesen. Eine Datei kann mehrere Konten enthalten; geöffnet wird die Seite
// von einem Konto aus oder ohne. Die Datei bleibt im Browser, geht bei jedem Schritt mit und wird
// nicht aufbewahrt.
import { useEffect, useRef, useState, type FormEvent } from "react";

import { api, fehlertext, type Schemas } from "../../kern/api/client";
import { Arbeitsstand } from "../../kern/Arbeitsstand";
import { alsInhalt, type Dateiauswahl, type Dateiinhalt } from "../../kern/datei";
import { Absenden, Auswahl } from "../../kern/formular";
import { Blattwahl } from "../../kern/import/Blattwahl";
import { Meldung } from "../../kern/Meldung";
import { alsAnfrage, NICHTS_ENTSCHIEDEN, type Entscheidungen, type Vorschau } from "./auszug";
import { Auszugsvorschau } from "./Auszugsvorschau";
import { nochGefragt } from "./gegenseitenantwort";
import { Importliste } from "./Importliste";
import { Kontenkopf } from "./Kontenkopf";
import { kontoname, kontotitel, umsatzzahl, type Konto } from "./texte";
import { HinweisZuToepfen } from "./Toepfe";
import { useKonten } from "./useKonten";

type Auszugsformat = Schemas["Auszugsformat"];

const ERKANNT: Record<Exclude<Auszugsformat, "csv">, string> = {
  revolut: "Das ist ein Kontoauszug von Revolut. Du ordnest keine Spalten zu.",
  revolut_geldmarkt:
    "Das ist der Auszug eines Geldmarktfonds von Revolut. Du ordnest keine Spalten zu.",
  camt053: "Das ist ein Kontoauszug im Format CAMT.053. Du ordnest keine Spalten zu.",
};

interface Gewaehlt {
  inhalt: Dateiinhalt;
  format: Auszugsformat;
}

function Ergebnis({
  e,
  alle,
  geaendert,
}: {
  e: Schemas["KontoauszugEingelesen"];
  alle: Konto[];
  geaendert: () => void;
}) {
  const konten = [...new Set(e.konten.map((k) => k.konto_id))];
  return (
    <>
      <Meldung art="success">
        {`Der Auszug ist eingelesen, ${e.neu === 0 ? "neue Umsätze gab es nicht" : umsatzzahl(e.neu)}.`}
        {e.nachgetragen > 0 &&
          ` ${umsatzzahl(e.nachgetragen)} aus einem früheren Import ${e.nachgetragen === 1 ? "ist" : "sind"} jetzt der Datei zugeordnet.`}{" "}
        <a
          className="kern-link"
          href={konten.length === 1 ? `#/konten/umsaetze/${konten[0]}` : "#/konten"}
        >
          {konten.length === 1 ? "Umsätze ansehen" : "Konten ansehen"}
        </a>
      </Meldung>
      {alle
        .filter((k) => konten.includes(k.id))
        .map((k) => (
          <HinweisZuToepfen key={k.id} konto={k} konten={alle} geaendert={geaendert} mitNamen />
        ))}
    </>
  );
}

export function Kontoauszug({ kontoId = null }: { kontoId?: string | null }) {
  const { konten, fehler: ladefehler, lade } = useKonten();
  const [profile, setProfile] = useState<Schemas["CsvProfilAusgabe"][]>([]);
  const [datei, setDatei] = useState<Gewaehlt | null>(null);
  const [profilId, setProfilId] = useState("");
  const [vorschau, setVorschau] = useState<Vorschau | null>(null);
  const [entschieden, setEntschieden] = useState(NICHTS_ENTSCHIEDEN);
  const [ergebnis, setErgebnis] = useState<Schemas["KontoauszugEingelesen"] | null>(null);
  const [fehler, setFehler] = useState<string | null>(null);
  const [arbeit, setArbeit] = useState<string | null>(null);
  const [wahl, setWahl] = useState<Dateiauswahl | null>(null);
  const zuletzt = useRef<Dateiauswahl | null>(null);
  const konto = konten?.find((k) => k.id === kontoId);
  const passt = kontoId === null || (konto?.eigen === true && !konto.topf);

  useEffect(() => {
    void api.GET("/api/import/csv-profile").then(({ data }) => setProfile(data ?? []));
  }, []);

  async function waehle(neu: Dateiauswahl | null) {
    zuletzt.current = neu;
    setWahl(neu);
    setDatei(null);
    setErgebnis(null);
    setFehler(null);
    setArbeit(neu && "Die Datei wird gelesen.");
    if (neu === null) return;
    const inhalt = await alsInhalt(neu);
    const { data, error } = await api.POST("/api/konten/auszuege/erkennen", {
      body: inhalt,
    });
    if (zuletzt.current !== neu) return; // Inzwischen steht eine andere Datei da.
    setArbeit(null);
    if (data) setDatei({ inhalt, format: data.format });
    else setFehler(fehlertext(error));
  }

  const anfrage = (gewaehlt: Gewaehlt, e: Entscheidungen) => ({
    body: {
      ...gewaehlt.inhalt,
      profil_id: gewaehlt.format === "csv" ? profilId : null,
      konto_id: kontoId,
      ...alsAnfrage(e),
    },
  });

  /** Vorschau holen; schlägt es fehl, bleiben Vorschau und Entscheidungen, wie sie waren. */
  async function zeige(gewaehlt: Gewaehlt, neu: Entscheidungen) {
    setFehler(null);
    setArbeit("Die Datei wird geprüft. Bei vielen Umsätzen dauert das einen Moment.");
    const { data, error } = await api.POST(
      "/api/konten/auszuege/vorschau",
      anfrage(gewaehlt, neu),
    );
    setArbeit(null);
    if (error) return setFehler(fehlertext(error));
    setVorschau(data);
    setEntschieden({ ...neu, gegenseiten: nochGefragt(neu.gegenseiten, data.gegenseiten) });
  }

  function pruefe(ereignis: FormEvent) {
    ereignis.preventDefault();
    if (zuletzt.current === null) return setFehler("Wähle eine Datei.");
    if (datei === null) return; // Warum sie nicht lesbar ist, steht schon da.
    if (datei.format === "csv" && profilId === "") return setFehler("Wähle ein CSV-Profil.");
    void zeige(datei, NICHTS_ENTSCHIEDEN);
  }

  function schliesse() {
    zuletzt.current = null;
    setWahl(null);
    setDatei(null);
    setVorschau(null);
    setEntschieden(NICHTS_ENTSCHIEDEN);
    setFehler(null);
  }

  async function liesEin(gewaehlt: Gewaehlt) {
    setFehler(null);
    setArbeit("Die Umsätze werden gebucht. Lass die Seite so lange offen.");
    const { data, error } = await api.POST(
      "/api/konten/auszuege",
      anfrage(gewaehlt, entschieden),
    );
    setArbeit(null);
    if (error) return setFehler(fehlertext(error));
    schliesse();
    setErgebnis(data);
    lade();
  }

  return (
    <article className="kern-stack fm-reiterinhalt">
      <Kontenkopf aktiv="#/konten" />
      <h2 className="kern-heading-medium">
        Kontoauszug einlesen{konto && `: ${kontoname(konto)}`}
      </h2>
      {(fehler ?? ladefehler) && <Meldung art="danger">{fehler ?? ladefehler}</Meldung>}
      {konten !== null && !passt && (
        <Meldung art="danger">
          {konto?.eigen
            ? `Einen Auszug liest du beim Konto ein, nicht beim Topf „${kontotitel(konten, konto.id)}“.`
            : "Dieses Konto gibt es nicht, oder es gehört dir nicht."}
        </Meldung>
      )}
      {ergebnis && (
        <Ergebnis e={ergebnis} alle={konten ?? []} geaendert={lade} />
      )}
      {konten !== null && passt && datei !== null && vorschau !== null && (
        <Auszugsvorschau
          vorschau={vorschau}
          konten={konten}
          entschieden={entschieden}
          entscheide={(neu) => void zeige(datei, neu)}
          arbeit={arbeit}
          abbrechen={schliesse}
          einlesen={() => void liesEin(datei)}
          melde={setFehler}
        />
      )}
      {konten !== null && passt && vorschau === null && (
        <>
          <p className="kern-body">
            Das Programm erkennt, welche Konten die Datei enthält, und zeigt dir zuerst, was sich
            ändert. Auch ältere Umsätze sind jederzeit möglich. Die Datei selbst wird nicht
            aufbewahrt.
          </p>
          <form className="fm-formular" onSubmit={pruefe} aria-label="Datei wählen">
            <div className="kern-form-input fm-feld-datei">
              <label className="kern-label" htmlFor="a-datei">
                Datei
              </label>
              <div className="kern-hint" id="a-datei-hinweis">
                CAMT.053, CSV oder Excel (.xlsx), höchstens 10 MB und 25.000 Umsätze.
              </div>
              <input
                id="a-datei"
                type="file"
                className="kern-form-input__input"
                accept=".xml,.csv,.xlsx,.txt"
                aria-describedby="a-datei-hinweis"
                onChange={(e) => {
                  const neu = e.target.files?.[0];
                  void waehle(neu ? { datei: neu, blatt: null } : null);
                }}
              />
            </div>
            <Blattwahl
              id="a-blatt"
              datei={wahl?.datei ?? null}
              blatt={wahl?.blatt ?? null}
              setBlatt={(blatt) => wahl && void waehle({ ...wahl, blatt })}
            />
            {datei !== null && datei.format !== "csv" && (
              <Meldung art="info">{ERKANNT[datei.format]}</Meldung>
            )}
            {datei?.format === "csv" && (
              <Auswahl
                id="a-profil"
                label="CSV-Profil"
                hinweis="Für diese Datei gibt es keine Vorlage. Ein CSV-Profil sagt, welche Spalte was enthält."
                leer="Bitte wählen"
                werte={profile.map((p) => [p.id, p.name] as const)}
                wert={profilId}
                setWert={setProfilId}
              />
            )}
            {arbeit && <Arbeitsstand text={arbeit} />}
            <Absenden laeuft={arbeit !== null}>Weiter zur Vorschau</Absenden>
          </form>
          {datei?.format === "csv" && (
            <p className="kern-body">
              Ein CSV-Profil legst du auf der Seite{" "}
              <a className="kern-link" href="#/importe">
                Import
              </a>{" "}
              an.
            </p>
          )}
        </>
      )}
      {konto && passt && <Importliste key={ergebnis?.konten[0]?.import_id} konto={konto} geaendert={lade} />}
    </article>
  );
}
