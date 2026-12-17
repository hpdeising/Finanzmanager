// SPDX-License-Identifier: AGPL-3.0-or-later
// Formulare einer Akte: Bestandteil, Ereignis, Zahlung. Beträge werden als Text gesendet.
import { useState, type FormEvent, type ReactNode } from "react";

import { api, fehlertext, type Schemas } from "../../kern/api/client";
import { betragAusEingabe } from "../../kern/geld";
import { Meldung } from "../../kern/Meldung";
import {
  BESTANDTEILART,
  BESTREITENSUMFANG,
  EREIGNISTYP,
  ERLASSUMFANG,
  VERGLEICHSPARTEI,
  ZINSREGELTYP,
} from "./texte";
import { TITEL_EREIGNISSE, titelText } from "./Titel";
import {
  KEINE_WAHL,
  VertreterFelder,
  vertreterIdAus,
  useVertreterliste,
  type VertreterWahl,
} from "./Vertreter";

type Fertig = () => void;

function Feld({ id, label, children }: { id: string; label: ReactNode; children: ReactNode }) {
  return (
    <div className="kern-form-input">
      <label className="kern-label" htmlFor={id}>
        {label}
      </label>
      {children}
    </div>
  );
}

function Auswahl<T extends string>({
  id,
  werte,
  wert,
  setWert,
}: {
  id: string;
  werte: Record<T, string>;
  wert: T;
  setWert: (wert: T) => void;
}) {
  return (
    <div className="kern-form-input__select-wrapper">
      <select
        id={id}
        className="kern-form-input__select"
        value={wert}
        onChange={(e) => setWert(e.target.value as T)}
      >
        {(Object.entries(werte) as [T, string][]).map(([schluessel, name]) => (
          <option key={schluessel} value={schluessel}>
            {name}
          </option>
        ))}
      </select>
    </div>
  );
}

function Absenden({ children }: { children: ReactNode }) {
  return (
    <div className="fm-formular__absenden">
      <button type="submit" className="kern-btn kern-btn--primary">
        <span className="kern-label">{children}</span>
      </button>
    </div>
  );
}

const OPTIONAL = <span className="kern-label__optional">(optional)</span>;

export function BestandteilFormular({ akteId, fertig }: { akteId: string; fertig: Fertig }) {
  const [kennung, setKennung] = useState("hauptforderung");
  const [art, setArt] = useState<Schemas["Bestandteilart"]>("hauptforderung");
  const [betrag, setBetrag] = useState("");
  const [entstanden, setEntstanden] = useState("");
  const [faellig, setFaellig] = useState("");
  const [zinsregel, setZinsregel] = useState<Schemas["Zinsregeltyp"]>("keine");
  const [zinsAb, setZinsAb] = useState("");
  const [satz, setSatz] = useState("");
  const [fehler, setFehler] = useState<string | null>(null);

  async function absenden(ereignis: FormEvent) {
    ereignis.preventDefault();
    const text = betragAusEingabe(betrag);
    if (text === null) {
      setFehler("Der Betrag ist ungültig, etwa 1.234,56.");
      return;
    }
    const brauchtSatz = zinsregel === "fest" || zinsregel === "basiszins_plus";
    const satzText = brauchtSatz ? betragAusEingabe(satz) : null;
    if (brauchtSatz && satzText === null) {
      setFehler("Der Satz ist ungültig, etwa 5 oder 4,5.");
      return;
    }
    const zinsregeln: Schemas["ZinsregelSchema"][] =
      zinsregel === "keine"
        ? []
        : [
            {
              typ: zinsregel,
              ab: zinsAb || null,
              satz: zinsregel === "fest" ? satzText : null,
              aufschlag: zinsregel === "basiszins_plus" ? satzText : null,
            },
          ];
    const { error } = await api.POST("/api/verbindlichkeiten/akten/{akte_id}/bestandteile", {
      params: { path: { akte_id: akteId } },
      body: {
        kennung,
        art,
        betrag: text,
        entstanden_am: entstanden || null,
        faellig_am: faellig || null,
        zinsregeln,
      },
    });
    if (error) {
      setFehler(fehlertext(error));
      return;
    }
    setFehler(null);
    setBetrag("");
    fertig();
  }

  return (
    <form onSubmit={(e) => void absenden(e)} className="kern-stack" aria-label="Bestandteil">
      {fehler && <Meldung art="danger">{fehler}</Meldung>}
      <div className="fm-formular">
        <Feld id="b-kennung" label="Kennung">
          <input
            id="b-kennung"
            className="kern-form-input__input"
            required
            value={kennung}
            onChange={(e) => setKennung(e.target.value)}
          />
        </Feld>
        <Feld id="b-art" label="Art">
          <Auswahl id="b-art" werte={BESTANDTEILART} wert={art} setWert={setArt} />
        </Feld>
        <Feld id="b-betrag" label="Betrag in Euro">
          <input
            id="b-betrag"
            className="kern-form-input__input"
            inputMode="decimal"
            required
            value={betrag}
            onChange={(e) => setBetrag(e.target.value)}
          />
        </Feld>
        <Feld id="b-entstanden" label={<>Entstanden am {OPTIONAL}</>}>
          <input
            id="b-entstanden"
            type="date"
            className="kern-form-input__input"
            value={entstanden}
            onChange={(e) => setEntstanden(e.target.value)}
          />
        </Feld>
        <Feld id="b-faellig" label={<>Fällig am {OPTIONAL}</>}>
          <input
            id="b-faellig"
            type="date"
            className="kern-form-input__input"
            value={faellig}
            onChange={(e) => setFaellig(e.target.value)}
          />
        </Feld>
        <Feld id="b-zinsregel" label="Zinsen">
          <Auswahl id="b-zinsregel" werte={ZINSREGELTYP} wert={zinsregel} setWert={setZinsregel} />
        </Feld>
        {zinsregel !== "keine" && (
          <Feld id="b-zins-ab" label="Zinsen ab">
            <input
              id="b-zins-ab"
              type="date"
              className="kern-form-input__input"
              required
              value={zinsAb}
              onChange={(e) => setZinsAb(e.target.value)}
            />
          </Feld>
        )}
        {(zinsregel === "fest" || zinsregel === "basiszins_plus") && (
          <Feld id="b-satz" label={zinsregel === "fest" ? "Jahreszins in Prozent" : "Aufschlag in Prozentpunkten"}>
            <input
              id="b-satz"
              className="kern-form-input__input"
              inputMode="decimal"
              required
              value={satz}
              onChange={(e) => setSatz(e.target.value)}
            />
          </Feld>
        )}
        <Absenden>Bestandteil hinzufügen</Absenden>
      </div>
    </form>
  );
}

// Eine Zahlung entsteht mit ihrer Buchung, „akte_irrtuemlich“ über die eigene Aktion (E-46),
// ein Schriftverkehr mit seinem Text in der Chronik (E-57).
type Eigen = "zahlung" | "akte_irrtuemlich" | "schriftverkehr";
type Erfassbar = Exclude<Schemas["Ereignistyp"], Eigen>;
const EIGEN: string[] = ["zahlung", "akte_irrtuemlich", "schriftverkehr"] satisfies Eigen[];
const ERFASSBAR = Object.fromEntries(
  Object.entries(EREIGNISTYP).filter(([typ]) => !EIGEN.includes(typ)),
) as Record<Erfassbar, string>;

const KEINE_TITEL: Schemas["TitelAusgabe"][] = [];

// Diese Ereignisse wirken erst mit ihrem Tag: auf Merkmale (Kap. 6, E-57, E-58) oder den
// Vertreter (E-59). Ohne Datum blieben sie ohne Wirkung, darum ist es hier Pflicht.
const MIT_DATUM = new Set<Erfassbar>([
  "vertreterwechsel",
  "akte_ruht",
  "akte_wieder_aufgenommen",
  "forderung_bestritten",
  "vergleich_angeboten",
  "vergleich_vereinbart",
  "vergleich_gescheitert",
  "erlass",
]);

const KEINE_BESTANDTEILE: Schemas["BestandteilAusgabe"][] = [];

/** Art des Bestandteils, mit der Kennung in Klammern, wenn sie mehr sagt als die Art. */
function bestandteilName(b: Schemas["BestandteilAusgabe"]): string {
  return b.kennung === b.art ? BESTANDTEILART[b.art] : `${BESTANDTEILART[b.art]} (${b.kennung})`;
}

export function EreignisFormular({
  akteId,
  titel = KEINE_TITEL,
  bestandteile = KEINE_BESTANDTEILE,
  fertig,
}: {
  akteId: string;
  titel?: Schemas["TitelAusgabe"][];
  bestandteile?: Schemas["BestandteilAusgabe"][];
  fertig: Fertig;
}) {
  const [typ, setTyp] = useState<Erfassbar>("zustellung_mahnbescheid");
  const [datum, setDatum] = useState("");
  const [rate, setRate] = useState("");
  const [bekanntgabe, setBekanntgabe] = useState("");
  const [drAktenzeichen, setDrAktenzeichen] = useState("");
  const [gerichtsvollzieher, setGerichtsvollzieher] = useState("");
  const [vertreter, setVertreter] = useState<VertreterWahl>(KEINE_WAHL);
  const [titelId, setTitelId] = useState("");
  const [umfang, setUmfang] = useState<Schemas["Bestreitensumfang"] | "">("");
  const [bestritten, setBestritten] = useState("");
  const [von, setVon] = useState<Schemas["Vergleichspartei"] | "">("");
  const [vergleichsbetrag, setVergleichsbetrag] = useState("");
  const [gueltigBis, setGueltigBis] = useState("");
  const [zahlbarBis, setZahlbarBis] = useState("");
  const [erlassumfang, setErlassumfang] = useState<Schemas["Erlassumfang"] | "">("");
  const [erlassbetrag, setErlassbetrag] = useState("");
  const [erlassauswahl, setErlassauswahl] = useState<string[]>([]);
  const [fehler, setFehler] = useState<string | null>(null);
  const angebot = typ === "vergleich_angeboten";
  const erlass = typ === "erlass";
  const teilerlass = erlass && erlassumfang === "betrag";
  const vereinbart = typ === "vergleich_vereinbart";
  const mitRate = typ === "ratenplan_vereinbart" || vereinbart;
  const bestreiten = typ === "forderung_bestritten";
  const mitDatum = MIT_DATUM.has(typ);
  const anordnung = typ === "eintragungsanordnung";
  const wechsel = typ === "vertreterwechsel";
  const [vertreterliste, nachladen] = useVertreterliste(wechsel);
  // Zustellung, Rechtskraft oder Errichtung nennen optional ihren Titel (E-59).
  const mitTitel = TITEL_EREIGNISSE.has(typ) && titel.length > 0;

  async function absenden(ereignis: FormEvent) {
    ereignis.preventDefault();
    // Die Rate eines Ratenplans dient der Zuordnung importierter Zahlungen (Fachkonzept Kap. 8),
    // die eines Vergleichs der Anzeige im Raten-Widget (Kap. 10, E-58).
    const rateText = mitRate && rate ? betragAusEingabe(rate) : null;
    if (mitRate && rate && rateText === null) {
      setFehler("Die Rate ist ungültig, etwa 50,00.");
      return;
    }
    // Umfang des Bestreitens, bei „teilweise“ optional der Betrag; beides ist Angabe (E-57).
    const teilweise = bestreiten && umfang === "teilweise";
    const bestrittenText = teilweise && bestritten ? betragAusEingabe(bestritten) : null;
    if (teilweise && bestritten && bestrittenText === null) {
      // Vorschlag für den Wortlaut, den Henry entscheidet (M9b).
      setFehler("Der bestrittene Betrag ist ungültig, etwa 250,00.");
      return;
    }
    // Angebot und Vereinbarung eines Vergleichs nennen ihren Betrag (E-58).
    const vergleichsText = angebot || vereinbart ? betragAusEingabe(vergleichsbetrag) : null;
    if ((angebot || vereinbart) && vergleichsText === null) {
      // Vorschlag für den Wortlaut, den Henry entscheidet (M9b).
      setFehler("Der Betrag des Vergleichs ist ungültig, etwa 500,00.");
      return;
    }
    // Erlass (E-58): der ganze Rest oder ein Betrag, dieser auf Wunsch nur auf die gewählten
    // Bestandteile in der Reihenfolge der Akte (P-27); sonst nach der Anrechnungsregel.
    const erlassText = teilerlass ? betragAusEingabe(erlassbetrag) : null;
    if (teilerlass && erlassText === null) {
      // Vorschlag für den Wortlaut, den Henry entscheidet (M9b).
      setFehler("Der erlassene Betrag ist ungültig, etwa 100,00.");
      return;
    }
    const zumErlass = erlass
      ? {
          ...(erlassumfang ? { umfang: erlassumfang } : {}),
          ...(erlassText ? { betrag: erlassText } : {}),
          ...(teilerlass && erlassauswahl.length > 0
            ? {
                bestandteile: bestandteile
                  .map((b) => b.kennung)
                  .filter((k) => erlassauswahl.includes(k)),
              }
            : {}),
        }
      : {};
    const zumVergleich = {
      ...(angebot && von ? { von } : {}),
      ...(vergleichsText ? { betrag: vergleichsText } : {}),
      ...(angebot && gueltigBis ? { gueltig_bis: gueltigBis } : {}),
      ...(vereinbart && zahlbarBis ? { zahlbar_bis: zahlbarBis } : {}),
    };
    // Angaben zur Eintragungsanordnung (Fachkonzept Kap. 4.5, 9); leere Felder entfallen.
    const zurAnordnung = anordnung
      ? {
          ...(bekanntgabe ? { bekanntgabe_am: bekanntgabe } : {}),
          ...(drAktenzeichen.trim() ? { dr_aktenzeichen: drAktenzeichen.trim() } : {}),
          ...(gerichtsvollzieher.trim() ? { gerichtsvollzieher: gerichtsvollzieher.trim() } : {}),
        }
      : {};
    // Vertreterwechsel (E-59): leer heißt, der Gläubiger schreibt ab dem Datum selbst.
    let zumWechsel = {};
    if (wechsel) {
      const gewaehlt = await vertreterIdAus(vertreter, setVertreter, nachladen);
      if ("fehler" in gewaehlt) {
        setFehler(gewaehlt.fehler);
        return;
      }
      zumWechsel = { vertreter_id: gewaehlt.id };
    }
    const { error } = await api.POST("/api/verbindlichkeiten/akten/{akte_id}/ereignisse", {
      params: { path: { akte_id: akteId } },
      body: {
        typ,
        datum: datum || null,
        ...(rateText ? { rate: rateText } : {}),
        ...zurAnordnung,
        ...zumWechsel,
        ...(mitTitel && titelId ? { titel_id: titelId } : {}),
        ...(bestreiten && umfang ? { umfang } : {}),
        ...(bestrittenText ? { bestritten_betrag: bestrittenText } : {}),
        ...zumVergleich,
        ...zumErlass,
      },
    });
    if (error) {
      setFehler(fehlertext(error));
      return;
    }
    setFehler(null);
    setRate("");
    setBekanntgabe("");
    setDrAktenzeichen("");
    setGerichtsvollzieher("");
    setVertreter(KEINE_WAHL);
    setTitelId("");
    setUmfang("");
    setBestritten("");
    setVon("");
    setVergleichsbetrag("");
    setGueltigBis("");
    setZahlbarBis("");
    setErlassumfang("");
    setErlassbetrag("");
    setErlassauswahl([]);
    fertig();
  }

  return (
    <form onSubmit={(e) => void absenden(e)} className="kern-stack" aria-label="Ereignis">
      {fehler && <Meldung art="danger">{fehler}</Meldung>}
      <div className="fm-formular">
        <Feld id="e-typ" label="Ereignis">
          <Auswahl id="e-typ" werte={ERFASSBAR} wert={typ} setWert={setTyp} />
        </Feld>
        <Feld id="e-datum" label={mitDatum ? "Datum" : <>Datum {OPTIONAL}</>}>
          <input
            id="e-datum"
            type="date"
            className="kern-form-input__input"
            required={mitDatum}
            value={datum}
            onChange={(e) => setDatum(e.target.value)}
          />
        </Feld>
        {angebot && (
          // Vorschlag für den Wortlaut, den Henry entscheidet (M9b).
          <Feld id="e-von" label="Angeboten von">
            <div className="kern-form-input__select-wrapper">
              <select
                id="e-von"
                className="kern-form-input__select"
                required
                value={von}
                onChange={(e) => setVon(e.target.value as Schemas["Vergleichspartei"] | "")}
              >
                {/* Vorschlag für den Wortlaut, den Henry entscheidet (M9b). */}
                <option value="">bitte wählen</option>
                {(Object.entries(VERGLEICHSPARTEI) as [Schemas["Vergleichspartei"], string][]).map(
                  ([wert, name]) => (
                    <option key={wert} value={wert}>
                      {name}
                    </option>
                  ),
                )}
              </select>
            </div>
          </Feld>
        )}
        {(angebot || vereinbart) && (
          // Vorschlag für den Wortlaut, den Henry entscheidet (M9b).
          <Feld id="e-vergleichsbetrag" label="Betrag des Vergleichs in Euro">
            <input
              id="e-vergleichsbetrag"
              className="kern-form-input__input"
              inputMode="decimal"
              required
              value={vergleichsbetrag}
              onChange={(e) => setVergleichsbetrag(e.target.value)}
            />
          </Feld>
        )}
        {angebot && (
          // Vorschlag für den Wortlaut, den Henry entscheidet (M9b).
          <Feld id="e-gueltig-bis" label={<>Gültig bis {OPTIONAL}</>}>
            <input
              id="e-gueltig-bis"
              type="date"
              className="kern-form-input__input"
              value={gueltigBis}
              onChange={(e) => setGueltigBis(e.target.value)}
            />
          </Feld>
        )}
        {vereinbart && (
          // Vorschlag für den Wortlaut, den Henry entscheidet (M9b).
          <Feld id="e-zahlbar-bis" label="Zahlbar bis">
            <input
              id="e-zahlbar-bis"
              type="date"
              className="kern-form-input__input"
              required
              value={zahlbarBis}
              onChange={(e) => setZahlbarBis(e.target.value)}
            />
          </Feld>
        )}
        {mitRate && (
          <Feld id="e-rate" label={<>Rate in Euro {OPTIONAL}</>}>
            <input
              id="e-rate"
              className="kern-form-input__input"
              inputMode="decimal"
              value={rate}
              onChange={(e) => setRate(e.target.value)}
            />
          </Feld>
        )}
        {bestreiten && (
          <Feld id="e-umfang" label="Umfang">
            <div className="kern-form-input__select-wrapper">
              <select
                id="e-umfang"
                className="kern-form-input__select"
                required
                value={umfang}
                onChange={(e) => setUmfang(e.target.value as Schemas["Bestreitensumfang"] | "")}
              >
                {/* Vorschlag für den Wortlaut, den Henry entscheidet (M9b). */}
                <option value="">bitte wählen</option>
                {(
                  Object.entries(BESTREITENSUMFANG) as [Schemas["Bestreitensumfang"], string][]
                ).map(([wert, name]) => (
                  <option key={wert} value={wert}>
                    {name}
                  </option>
                ))}
              </select>
            </div>
          </Feld>
        )}
        {bestreiten && umfang === "teilweise" && (
          // Vorschlag für den Wortlaut, den Henry entscheidet (M9b).
          <Feld id="e-bestritten" label={<>Bestrittener Betrag in Euro {OPTIONAL}</>}>
            <input
              id="e-bestritten"
              className="kern-form-input__input"
              inputMode="decimal"
              value={bestritten}
              onChange={(e) => setBestritten(e.target.value)}
            />
          </Feld>
        )}
        {erlass && (
          // Vorschlag für den Wortlaut, den Henry entscheidet (M9b).
          <Feld id="e-erlassumfang" label="Erlassen wird">
            <div className="kern-form-input__select-wrapper">
              <select
                id="e-erlassumfang"
                className="kern-form-input__select"
                required
                value={erlassumfang}
                onChange={(e) => setErlassumfang(e.target.value as Schemas["Erlassumfang"] | "")}
              >
                {/* Vorschlag für den Wortlaut, den Henry entscheidet (M9b). */}
                <option value="">bitte wählen</option>
                {(Object.entries(ERLASSUMFANG) as [Schemas["Erlassumfang"], string][]).map(
                  ([wert, name]) => (
                    <option key={wert} value={wert}>
                      {name}
                    </option>
                  ),
                )}
              </select>
            </div>
          </Feld>
        )}
        {teilerlass && (
          // Vorschlag für den Wortlaut, den Henry entscheidet (M9b).
          <Feld id="e-erlassbetrag" label="Erlassener Betrag in Euro">
            <input
              id="e-erlassbetrag"
              className="kern-form-input__input"
              inputMode="decimal"
              required
              value={erlassbetrag}
              onChange={(e) => setErlassbetrag(e.target.value)}
            />
          </Feld>
        )}
        {teilerlass && bestandteile.length > 0 && (
          <fieldset className="kern-fieldset">
            {/* Vorschlag für den Wortlaut, den Henry entscheidet (M9b). */}
            <legend className="kern-label">Nur auf diese Bestandteile {OPTIONAL}</legend>
            <div className="kern-fieldset__body">
              <div className="kern-hint" id="e-erlass-hinweis">
                Ohne Auswahl wird der Betrag wie eine Zahlung verteilt. Mit Auswahl nur auf die
                gewählten Bestandteile, in der Reihenfolge der Akte.
              </div>
              {bestandteile.map((b) => (
                <div className="kern-form-check" key={b.kennung}>
                  <input
                    id={`e-erlass-${b.kennung}`}
                    type="checkbox"
                    className="kern-form-check__checkbox"
                    aria-describedby="e-erlass-hinweis"
                    checked={erlassauswahl.includes(b.kennung)}
                    onChange={(e) =>
                      setErlassauswahl(
                        e.target.checked
                          ? [...erlassauswahl, b.kennung]
                          : erlassauswahl.filter((k) => k !== b.kennung),
                      )
                    }
                  />
                  <label className="kern-label" htmlFor={`e-erlass-${b.kennung}`}>
                    {bestandteilName(b)}
                  </label>
                </div>
              ))}
            </div>
          </fieldset>
        )}
        {anordnung && (
          <>
            <Feld id="e-bekanntgabe" label={<>Tag der Bekanntgabe {OPTIONAL}</>}>
              <input
                id="e-bekanntgabe"
                type="date"
                className="kern-form-input__input"
                value={bekanntgabe}
                onChange={(e) => setBekanntgabe(e.target.value)}
              />
            </Feld>
            <Feld id="e-dr" label={<>DR-Aktenzeichen {OPTIONAL}</>}>
              <input
                id="e-dr"
                className="kern-form-input__input"
                maxLength={300}
                value={drAktenzeichen}
                onChange={(e) => setDrAktenzeichen(e.target.value)}
              />
            </Feld>
            <Feld id="e-gv" label={<>Gerichtsvollzieher {OPTIONAL}</>}>
              <input
                id="e-gv"
                className="kern-form-input__input"
                maxLength={300}
                value={gerichtsvollzieher}
                onChange={(e) => setGerichtsvollzieher(e.target.value)}
              />
            </Feld>
          </>
        )}
        {wechsel && (
          <VertreterFelder
            id="e-vertreter"
            // Vorschlag für den Wortlaut, den Henry entscheidet (M9b).
            leer="kein Vertreter – der Gläubiger schreibt selbst"
            liste={vertreterliste}
            wert={vertreter}
            setWert={setVertreter}
          />
        )}
        {mitTitel && (
          <Feld id="e-titel" label={<>Titel {OPTIONAL}</>}>
            <div className="kern-form-input__select-wrapper">
              <select
                id="e-titel"
                className="kern-form-input__select"
                value={titelId}
                onChange={(e) => setTitelId(e.target.value)}
              >
                {/* Vorschlag für den Wortlaut, den Henry entscheidet (M9b). */}
                <option value="">kein bestimmter Titel</option>
                {titel.map((t) => (
                  <option key={t.id} value={t.id}>
                    {titelText(t)}
                  </option>
                ))}
              </select>
            </div>
          </Feld>
        )}
        <Absenden>Ereignis erfassen</Absenden>
      </div>
    </form>
  );
}

export function ZahlungFormular({ akteId, fertig }: { akteId: string; fertig: Fertig }) {
  const [datum, setDatum] = useState("");
  const [betrag, setBetrag] = useState("");
  const [fehler, setFehler] = useState<string | null>(null);

  async function absenden(ereignis: FormEvent) {
    ereignis.preventDefault();
    const text = betragAusEingabe(betrag);
    if (text === null) {
      setFehler("Der Betrag ist ungültig, etwa 150,00.");
      return;
    }
    const { error } = await api.POST("/api/verbindlichkeiten/akten/{akte_id}/zahlungen", {
      params: { path: { akte_id: akteId } },
      body: { datum, betrag: text },
    });
    if (error) {
      setFehler(fehlertext(error));
      return;
    }
    setFehler(null);
    setBetrag("");
    fertig();
  }

  return (
    <form onSubmit={(e) => void absenden(e)} className="kern-stack" aria-label="Zahlung">
      {fehler && <Meldung art="danger">{fehler}</Meldung>}
      <div className="fm-formular">
        <Feld id="z-datum" label="Wertstellung">
          <input
            id="z-datum"
            type="date"
            className="kern-form-input__input"
            required
            value={datum}
            onChange={(e) => setDatum(e.target.value)}
          />
        </Feld>
        <Feld id="z-betrag" label="Betrag in Euro">
          <input
            id="z-betrag"
            className="kern-form-input__input"
            inputMode="decimal"
            required
            value={betrag}
            onChange={(e) => setBetrag(e.target.value)}
          />
        </Feld>
        <Absenden>Zahlung erfassen</Absenden>
      </div>
    </form>
  );
}
