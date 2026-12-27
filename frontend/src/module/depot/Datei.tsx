// SPDX-License-Identifier: AGPL-3.0-or-later
// CSV- oder Excel-Datei wählen und ihre Spalten lesen (Fachkonzept E-71, E-79). Das Programm speichert die Datei
// nicht; sie bleibt im Browser, bis alles übernommen ist, und geht bei jedem Schritt mit.
import { useState, type FormEvent } from "react";

import { api, fehlertext, type Schemas } from "../../kern/api/client";
import { alsInhalt, type Dateiauswahl, type Dateiinhalt } from "../../kern/datei";
import { Absenden, Auswahl, Textfeld } from "../../kern/formular";
import { Blattwahl } from "../../kern/import/Blattwahl";
import { Meldung } from "../../kern/Meldung";

type Spalten = Schemas["DepotDateispalten"];
export interface Gelesen {
  datei: Dateiinhalt;
  dateiformat: Schemas["DepotDateiformat"];
  spalten: Spalten["spalten"];
}

const TRENNZEICHEN = [
  [";", "Semikolon"],
  [",", "Komma"],
  ["\t", "Tabulator"],
] as const;
const ZEICHENSATZ = [
  ["utf-8", "UTF-8"],
  ["windows-1252", "Windows (älter)"],
] as const;
const DATUM = [
  ["%d.%m.%Y", "TT.MM.JJJJ"],
  ["%d.%m.%y", "TT.MM.JJ"],
  ["%Y-%m-%d", "JJJJ-MM-TT"],
] as const;
const ZAHLEN = [
  [",", "1.234,56"],
  [".", "1,234.56"],
] as const;

export function Dateifeld({
  wahl,
  setWahl,
}: {
  wahl: Dateiauswahl | null;
  setWahl: (wahl: Dateiauswahl | null) => void;
}) {
  return (
    <>
      <div className="kern-form-input fm-feld-datei">
        <label className="kern-label" htmlFor="c-datei">
          Datei
        </label>
        <div className="kern-hint" id="c-datei-hinweis">
          CSV oder Excel (.xlsx), höchstens 5 MB. Die Datei selbst wird nicht aufbewahrt.
        </div>
        <input
          id="c-datei"
          type="file"
          className="kern-form-input__input"
          accept=".csv,.xlsx,.txt"
          aria-describedby="c-datei-hinweis"
          onChange={(e) => {
            const datei = e.target.files?.[0];
            setWahl(datei ? { datei, blatt: null } : null);
          }}
        />
      </div>
      <Blattwahl
        id="c-blatt"
        datei={wahl?.datei ?? null}
        blatt={wahl?.blatt ?? null}
        setBlatt={(blatt) => wahl && setWahl({ ...wahl, blatt })}
      />
    </>
  );
}

export function Dateiwahl({
  gelesen,
  gewaehlt,
}: {
  gelesen: (ergebnis: Gelesen) => void;
  /** Schon beim Wählen, bevor etwas gelesen ist. */
  gewaehlt?: ((wahl: Dateiauswahl | null) => void) | undefined;
}) {
  const [wahl, setWahl] = useState<Dateiauswahl | null>(null);
  const [trennzeichen, setTrennzeichen] = useState<string>(";");
  const [kodierung, setKodierung] = useState<string>("utf-8");
  const [datumsformat, setDatumsformat] = useState<string>("%d.%m.%Y");
  const [zahlen, setZahlen] = useState<string>(",");
  const [kopfzeilen, setKopfzeilen] = useState("0");
  const [fehler, setFehler] = useState<string | null>(null);
  const [laeuft, setLaeuft] = useState(false);

  async function absenden(ereignis: FormEvent) {
    ereignis.preventDefault();
    if (wahl === null) return setFehler("Wähle eine Datei.");
    if (!/^\d{1,3}$/.test(kopfzeilen)) return setFehler("Zeilen vor den Überschriften: eine Zahl.");
    setLaeuft(true);
    const format = {
      trennzeichen,
      kodierung,
      datumsformat,
      dezimaltrennzeichen: zahlen,
      tausendertrennzeichen: zahlen === "," ? "." : ",",
      kopfzeilen_ueberspringen: Number(kopfzeilen),
    };
    const datei = await alsInhalt(wahl);
    const { data, error } = await api.POST("/api/depot/csv/spalten", {
      body: { ...datei, dateiformat: format },
    });
    setLaeuft(false);
    if (!data) return setFehler(fehlertext(error));
    setFehler(null);
    gelesen({ datei, dateiformat: format, spalten: data.spalten });
  }

  return (
    <form className="kern-stack" onSubmit={(e) => void absenden(e)} aria-label="Datei wählen">
      {fehler && <Meldung art="danger">{fehler}</Meldung>}
      <Dateifeld
        wahl={wahl}
        setWahl={(neu) => {
          setWahl(neu);
          gewaehlt?.(neu);
        }}
      />
      <details className="fm-aufklapper">
        <summary>Aufbau der Datei</summary>
        <div className="kern-stack">
          <Auswahl
            id="c-trennzeichen"
            label="Spalten getrennt durch"
            werte={TRENNZEICHEN}
            wert={trennzeichen}
            setWert={setTrennzeichen}
          />
          <Auswahl
            id="c-zahlen"
            label="Zahlen geschrieben wie"
            werte={ZAHLEN}
            wert={zahlen}
            setWert={setZahlen}
          />
          <Auswahl
            id="c-datum"
            label="Datum geschrieben wie"
            werte={DATUM}
            wert={datumsformat}
            setWert={setDatumsformat}
          />
          <Auswahl
            id="c-kodierung"
            label="Zeichensatz"
            hinweis="Wenn Umlaute falsch aussehen, wähle den anderen."
            werte={ZEICHENSATZ}
            wert={kodierung}
            setWert={setKodierung}
          />
          <Textfeld
            id="c-kopfzeilen"
            label="Zeilen vor den Überschriften"
            hinweis="Manche Banken schreiben erst Name und Depotnummer."
            type="number"
            wert={kopfzeilen}
            setWert={setKopfzeilen}
          />
        </div>
      </details>
      <Absenden laeuft={laeuft}>Spalten lesen</Absenden>
    </form>
  );
}

/** Die Spalte, deren Überschrift zum Muster passt; nur ein Vorschlag für die Auswahl. */
export const vermutet = (spalten: Gelesen["spalten"], muster: RegExp) =>
  spalten.find((s) => muster.test(s.name))?.name ?? "";

export function Spaltenwahl({
  id,
  label,
  hinweis,
  optional = false,
  spalten,
  wert,
  setWert,
}: {
  id: string;
  label: string;
  hinweis?: string;
  optional?: boolean;
  spalten: Gelesen["spalten"];
  wert: string;
  setWert: (wert: string) => void;
}) {
  return (
    <Auswahl
      id={id}
      label={label}
      hinweis={hinweis}
      optional={optional}
      leer={optional ? "Steht nicht in der Datei" : "Bitte wählen"}
      werte={spalten.map((s) => [s.name, s.name] as const)}
      wert={wert}
      setWert={setWert}
    />
  );
}
