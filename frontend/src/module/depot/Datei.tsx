// SPDX-License-Identifier: AGPL-3.0-or-later
// CSV-Datei wählen und ihre Spalten lesen (Fachkonzept E-71). Das Programm speichert die Datei
// nicht; sie bleibt im Browser, bis alles übernommen ist, und geht bei jedem Schritt mit.
import { useState, type FormEvent } from "react";

import { api, fehlertext, type Schemas } from "../../kern/api/client";
import { Absenden, Auswahl, Textfeld } from "../../kern/formular";
import { Meldung } from "../../kern/Meldung";

type Spalten = Schemas["DepotDateispalten"];
export interface Gelesen {
  datei: string;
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

/** Inhalt der Datei als Base64; der Teil vor dem Komma nennt nur ihre Art. */
export function alsBase64(datei: File): Promise<string> {
  return new Promise((fertig, fehler) => {
    const leser = new FileReader();
    leser.onload = () => fertig(String(leser.result).split(",")[1] ?? "");
    leser.onerror = () => fehler(leser.error);
    leser.readAsDataURL(datei);
  });
}

export function Dateifeld({ gewaehlt }: { gewaehlt: (datei: File | null) => void }) {
  return (
    <div className="kern-form-input fm-feld-datei">
      <label className="kern-label" htmlFor="c-datei">
        CSV-Datei
      </label>
      <div className="kern-hint" id="c-datei-hinweis">
        Höchstens 5 MB. Die Datei selbst wird nicht aufbewahrt.
      </div>
      <input
        id="c-datei"
        type="file"
        className="kern-form-input__input"
        accept=".csv,.txt"
        aria-describedby="c-datei-hinweis"
        onChange={(e) => gewaehlt(e.target.files?.[0] ?? null)}
      />
    </div>
  );
}

export function Dateiwahl({
  gelesen,
  gewaehlt,
}: {
  gelesen: (ergebnis: Gelesen) => void;
  /** Schon beim Wählen, bevor etwas gelesen ist. */
  gewaehlt?: ((datei: File | null) => void) | undefined;
}) {
  const [datei, setDatei] = useState<File | null>(null);
  const [trennzeichen, setTrennzeichen] = useState<string>(";");
  const [kodierung, setKodierung] = useState<string>("utf-8");
  const [datumsformat, setDatumsformat] = useState<string>("%d.%m.%Y");
  const [zahlen, setZahlen] = useState<string>(",");
  const [kopfzeilen, setKopfzeilen] = useState("0");
  const [fehler, setFehler] = useState<string | null>(null);
  const [laeuft, setLaeuft] = useState(false);

  async function absenden(ereignis: FormEvent) {
    ereignis.preventDefault();
    if (datei === null) return setFehler("Wähle eine Datei.");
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
    const inhalt = await alsBase64(datei).catch(() => "");
    const { data, error } = await api.POST("/api/depot/csv/spalten", {
      body: { datei: inhalt, dateiformat: format },
    });
    setLaeuft(false);
    if (!data) return setFehler(fehlertext(error));
    setFehler(null);
    gelesen({ datei: inhalt, dateiformat: format, spalten: data.spalten });
  }

  return (
    <form className="kern-stack" onSubmit={(e) => void absenden(e)} aria-label="Datei wählen">
      {fehler && <Meldung art="danger">{fehler}</Meldung>}
      <Dateifeld
        gewaehlt={(neu) => {
          setDatei(neu);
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
