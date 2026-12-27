// SPDX-License-Identifier: AGPL-3.0-or-later
// CSV-Profile je Bank (Fachkonzept Kap. 8): Spaltenüberschriften und Schreibweisen der Datei.
import { useState, type FormEvent } from "react";

import { api, fehlertext, type Schemas } from "../api/client";
import { Meldung } from "../Meldung";

const OPTIONAL = <span className="kern-label__optional">(optional)</span>;

// Auswahl im Formular (Entscheidung vom 06.12.2026); die Werte sind die der Schnittstelle.
const DATUMSFORMATE: ReadonlyArray<readonly [string, string]> = [
  ["%d.%m.%Y", "TT.MM.JJJJ"],
  ["%d.%m.%y", "TT.MM.JJ"],
  ["%Y-%m-%d", "JJJJ-MM-TT"],
];
const DEZIMALZEICHEN: ReadonlyArray<readonly [string, string]> = [
  [",", "Komma"],
  [".", "Punkt"],
];
const TAUSENDERZEICHEN: ReadonlyArray<readonly [string, string]> = [
  ["", "keins"],
  [".", "Punkt"],
  [",", "Komma"],
  [" ", "Leerzeichen"],
];

function Auswahl({
  id,
  label,
  werte,
  wert,
  setWert,
}: {
  id: string;
  label: string;
  werte: ReadonlyArray<readonly [string, string]>;
  wert: string;
  setWert: (wert: string) => void;
}) {
  return (
    <div className="kern-form-input">
      <label className="kern-label" htmlFor={id}>
        {label}
      </label>
      <div className="kern-form-input__select-wrapper">
        <select
          id={id}
          className="kern-form-input__select"
          value={wert}
          onChange={(e) => setWert(e.target.value)}
        >
          {werte.map(([w, name]) => (
            <option key={name} value={w}>
              {name}
            </option>
          ))}
        </select>
      </div>
    </div>
  );
}

function Textfeld({
  id,
  label,
  wert,
  setWert,
  pflicht = false,
}: {
  id: string;
  label: string;
  wert: string;
  setWert: (wert: string) => void;
  pflicht?: boolean;
}) {
  return (
    <div className="kern-form-input">
      <label className="kern-label" htmlFor={id}>
        {label} {!pflicht && OPTIONAL}
      </label>
      <input
        id={id}
        className="kern-form-input__input"
        required={pflicht}
        value={wert}
        onChange={(e) => setWert(e.target.value)}
      />
    </div>
  );
}

export function CsvProfile({
  profile,
  geaendert,
}: {
  profile: Schemas["CsvProfilAusgabe"][];
  geaendert: () => void;
}) {
  const [name, setName] = useState("");
  const [buchungstag, setBuchungstag] = useState("Buchungstag");
  const [valuta, setValuta] = useState("Valuta");
  const [betrag, setBetrag] = useState("Betrag");
  const [zweck, setZweck] = useState("Verwendungszweck");
  const [gegenName, setGegenName] = useState("");
  const [gegenIban, setGegenIban] = useState("");
  const [saldo, setSaldo] = useState("");
  const [waehrung, setWaehrung] = useState("");
  const [konto, setKonto] = useState("");
  const [trennzeichen, setTrennzeichen] = useState(";");
  const [kodierung, setKodierung] = useState("utf-8");
  const [kopfzeilen, setKopfzeilen] = useState("0");
  const [datumsformat, setDatumsformat] = useState("%d.%m.%Y");
  const [dezimal, setDezimal] = useState(",");
  const [tausender, setTausender] = useState(".");
  const [fehler, setFehler] = useState<string | null>(null);

  async function anlegen(ereignis: FormEvent) {
    ereignis.preventDefault();
    if (dezimal === tausender) {
      setFehler("Dezimal- und Tausenderzeichen müssen sich unterscheiden.");
      return;
    }
    const { error } = await api.POST("/api/import/csv-profile", {
      body: {
        name,
        spalte_buchungstag: buchungstag,
        spalte_valuta: valuta || null,
        spalte_betrag: betrag,
        spalten_verwendungszweck: zweck
          .split(",")
          .map((s) => s.trim())
          .filter(Boolean),
        spalte_gegen_name: gegenName || null,
        spalte_gegen_iban: gegenIban || null,
        spalte_saldo: saldo || null,
        spalte_waehrung: waehrung || null,
        spalte_konto: konto || null,
        trennzeichen,
        kodierung,
        datumsformat,
        dezimaltrennzeichen: dezimal,
        tausendertrennzeichen: tausender || null,
        kopfzeilen_ueberspringen: Number.parseInt(kopfzeilen, 10) || 0,
      },
    });
    if (error) {
      setFehler(fehlertext(error));
      return;
    }
    setFehler(null);
    setName("");
    geaendert();
  }

  async function entfernen(id: string) {
    const { error } = await api.DELETE("/api/import/csv-profile/{profil_id}", {
      params: { path: { profil_id: id } },
    });
    if (error) {
      setFehler(fehlertext(error));
      return;
    }
    geaendert();
  }

  return (
    <section className="kern-stack" aria-labelledby="csv-profile">
      <h2 className="kern-heading-medium" id="csv-profile">
        CSV-Profile
      </h2>
      {fehler && <Meldung art="danger">{fehler}</Meldung>}
      {profile.length === 0 ? (
        <p className="kern-body">Noch kein Profil. Für CAMT.053 braucht es keins.</p>
      ) : (
        <ul className="kern-list">
          {profile.map((profil) => (
            <li key={profil.id}>
              {profil.name}{" "}
              <button
                type="button"
                className="kern-btn kern-btn--tertiary"
                onClick={() => void entfernen(profil.id)}
              >
                <span className="kern-label">Profil {profil.name} löschen</span>
              </button>
            </li>
          ))}
        </ul>
      )}
      <form onSubmit={(e) => void anlegen(e)} className="kern-stack" aria-label="Neues CSV-Profil">
        <p className="kern-body">
          Spalten werden über ihre Überschrift in der Datei angesprochen. Mehrere Spalten für den
          Verwendungszweck trennst du mit Komma.
        </p>
        <div className="fm-formular">
          <Textfeld id="p-name" label="Name des Profils" wert={name} setWert={setName} pflicht />
          <Textfeld
            id="p-buchungstag"
            label="Spalte Buchungstag"
            wert={buchungstag}
            setWert={setBuchungstag}
            pflicht
          />
          <Textfeld id="p-valuta" label="Spalte Valuta" wert={valuta} setWert={setValuta} />
          <Textfeld
            id="p-betrag"
            label="Spalte Betrag"
            wert={betrag}
            setWert={setBetrag}
            pflicht
          />
          <Textfeld
            id="p-zweck"
            label="Spalten Verwendungszweck"
            wert={zweck}
            setWert={setZweck}
            pflicht
          />
          <Textfeld
            id="p-gegen-name"
            label="Spalte Empfänger"
            wert={gegenName}
            setWert={setGegenName}
          />
          <Textfeld
            id="p-gegen-iban"
            label="Spalte IBAN des Empfängers"
            wert={gegenIban}
            setWert={setGegenIban}
          />
          <Textfeld
            id="p-saldo"
            label="Spalte Saldo nach dem Umsatz"
            wert={saldo}
            setWert={setSaldo}
          />
          <Textfeld
            id="p-waehrung"
            label="Spalte Währung"
            wert={waehrung}
            setWert={setWaehrung}
          />
          <Textfeld
            id="p-konto"
            label="Spalte eigenes Konto (IBAN oder Name)"
            wert={konto}
            setWert={setKonto}
          />
          <Textfeld
            id="p-trennzeichen"
            label="Trennzeichen"
            wert={trennzeichen}
            setWert={setTrennzeichen}
            pflicht
          />
          <Textfeld
            id="p-kodierung"
            label="Kodierung"
            wert={kodierung}
            setWert={setKodierung}
            pflicht
          />
          <Auswahl
            id="p-datumsformat"
            label="Datumsformat"
            werte={DATUMSFORMATE}
            wert={datumsformat}
            setWert={setDatumsformat}
          />
          <Auswahl
            id="p-dezimal"
            label="Dezimalzeichen"
            werte={DEZIMALZEICHEN}
            wert={dezimal}
            setWert={setDezimal}
          />
          <Auswahl
            id="p-tausender"
            label="Tausenderzeichen"
            werte={TAUSENDERZEICHEN}
            wert={tausender}
            setWert={setTausender}
          />
          <div className="kern-form-input">
            <label className="kern-label" htmlFor="p-kopfzeilen">
              Zeilen vor der Überschrift
            </label>
            <input
              id="p-kopfzeilen"
              className="kern-form-input__input"
              inputMode="numeric"
              pattern="[0-9]*"
              value={kopfzeilen}
              onChange={(e) => setKopfzeilen(e.target.value)}
            />
          </div>
          <div className="fm-formular__absenden">
            <button type="submit" className="kern-btn kern-btn--secondary">
              <span className="kern-label">Profil speichern</span>
            </button>
          </div>
        </div>
      </form>
    </section>
  );
}
