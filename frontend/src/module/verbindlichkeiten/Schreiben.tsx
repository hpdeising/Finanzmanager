// SPDX-License-Identifier: AGPL-3.0-or-later
// Schreiben V-01 bis V-06 zu einer Akte entwerfen und herunterladen (Fachkonzept Kap. 9).
// Das Dokument wird nicht gespeichert und legt kein Ereignis an; nach dem Versand kann der
// Nutzer ihn selbst erfassen. Den Absender merkt sich das Programm nur auf Wunsch, am Benutzer
// und mit seinem DEK verschlüsselt; im Browser bleibt nichts (E-47).
import { useEffect, useRef, useState, type FormEvent, type ReactNode } from "react";

import { api, fehlertext, type Schemas } from "../../kern/api/client";
import { heute } from "../../kern/datum";
import { betragAusEingabe } from "../../kern/geld";
import { Meldung } from "../../kern/Meldung";

type Art = Schemas["SchreibenAusgabe"];
type Vorbelegung = Schemas["VorbelegungAusgabe"];
type Format = "pdf" | "docx";
type Heruntergeladen = { datei: string; abgelegt: boolean };

/** Anschrift im Formular; die Zeilen zwischen Name und Ort als ein Text, eine Zeile je Zeile. */
type Anschrift = { name: string; zeilen: string; plz: string; ort: string };

const LEER: Anschrift = { name: "", zeilen: "", plz: "", ort: "" };
/** Bis Migration 0015 lag ein gemerkter Absender im Speicher des Browsers (E-47). */
export const ALTER_ABSENDER_SCHLUESSEL = "finanzmanager.schreiben.absender";
const FREI = "frei";

function ausDaten(daten: Schemas["PostanschriftDaten"]): Anschrift {
  return {
    name: daten.name,
    zeilen: (daten.zeilen ?? []).join("\n"),
    plz: daten.plz ?? "",
    ort: daten.ort ?? "",
  };
}

function alsDaten(anschrift: Anschrift): Schemas["PostanschriftDaten"] {
  return {
    name: anschrift.name.trim(),
    zeilen: anschrift.zeilen
      .split("\n")
      .map((z) => z.trim())
      .filter(Boolean),
    plz: anschrift.plz.trim(),
    ort: anschrift.ort.trim(),
  };
}

/**
 * Einen Absender, den eine ältere Version im Browser gemerkt hat, löschen (E-47). Sperrt der
 * Browser den Speicher, liegt dort auch nichts.
 */
export function vergissAbsenderImBrowser(): void {
  try {
    window.localStorage.removeItem(ALTER_ABSENDER_SCHLUESSEL);
  } catch {
    // Ohne Speicher im Browser gibt es nichts zu löschen.
  }
}

function istLeer(a: Anschrift): boolean {
  return !a.name && !a.zeilen && !a.plz && !a.ort;
}

/** Datei aus dem Speicher des Browsers anbieten; sie verlässt den Rechner nicht. */
function bieteAn(datei: Blob, name: string): void {
  const url = URL.createObjectURL(datei);
  const link = document.createElement("a");
  link.href = url;
  link.download = name;
  document.body.append(link);
  link.click();
  link.remove();
  URL.revokeObjectURL(url);
}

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

const OPTIONAL = <span className="kern-label__optional">(optional)</span>;

function AnschriftFelder({
  id,
  titel,
  wert,
  setWert,
  ortPflicht,
}: {
  id: string;
  titel: string;
  wert: Anschrift;
  setWert: (wert: Anschrift) => void;
  ortPflicht: boolean;
}) {
  const teil = (name: keyof Anschrift) => ({
    id: `${id}-${name}`,
    className: "kern-form-input__input",
    value: wert[name],
    onChange: (e: { target: { value: string } }) => setWert({ ...wert, [name]: e.target.value }),
  });
  return (
    <fieldset className="kern-fieldset">
      <legend className="kern-label">{titel}</legend>
      <div className="kern-fieldset__body fm-formular">
        <Feld id={`${id}-name`} label="Name">
          <input {...teil("name")} required maxLength={300} autoComplete="off" />
        </Feld>
        <Feld id={`${id}-zeilen`} label={<>Straße, Postfach, Zusätze (eine Angabe je Zeile) {OPTIONAL}</>}>
          <textarea {...teil("zeilen")} rows={3} />
        </Feld>
        <Feld id={`${id}-plz`} label={ortPflicht ? "PLZ" : <>PLZ {OPTIONAL}</>}>
          <input {...teil("plz")} required={ortPflicht} maxLength={10} inputMode="numeric" />
        </Feld>
        <Feld id={`${id}-ort`} label={ortPflicht ? "Ort" : <>Ort {OPTIONAL}</>}>
          <input {...teil("ort")} required={ortPflicht} maxLength={300} />
        </Feld>
      </div>
    </fieldset>
  );
}

function empfaengerName(kennung: string, anschrift: Schemas["PostanschriftDaten"]): string {
  if (kennung === "glaeubiger") return `Gläubiger: ${anschrift.name}`;
  // Vorschlag für den Wortlaut, den Henry entscheidet (M9b): Vertreter in der Auswahl.
  if (kennung === "vertreter") return `Vertreter: ${anschrift.name}`;
  return anschrift.name;
}

/** Vorbelegte Werte für die Eingabefelder; Beträge in deutscher Schreibweise. */
function felderAusVorbelegung(art: Art, vorbelegung: Vorbelegung): Record<string, string | boolean> {
  const felder: Record<string, string | boolean> = {};
  for (const feld of art.felder) {
    const wert = vorbelegung.felder[feld.name];
    if (feld.typ === "ja_nein") {
      felder[feld.name] = wert === true;
    } else if (typeof wert === "string") {
      felder[feld.name] = feld.typ === "betrag" ? wert.replace(".", ",") : wert;
    } else {
      felder[feld.name] = "";
    }
  }
  return felder;
}

export function Schreiben({ akteId }: { akteId: string }) {
  const [katalog, setKatalog] = useState<Art[] | null>(null);
  const [nummer, setNummer] = useState("");
  const [vorbelegung, setVorbelegung] = useState<Vorbelegung | null>(null);
  const [absender, setAbsender] = useState<Anschrift>(LEER);
  // Opt-in: Das Kästchen ist nur an, wenn schon ein Absender gemerkt ist (Kap. 9).
  const [merken, setMerken] = useState(false);
  const [gemerkt, setGemerkt] = useState(false);
  const [wahl, setWahl] = useState(FREI);
  const [empfaenger, setEmpfaenger] = useState<Anschrift>(LEER);
  // „Ihr Zeichen“: das Aktenzeichen des gewählten Empfängers, änderbar (Fachkonzept Kap. 9, E-59).
  const [zeichen, setZeichen] = useState("");
  const [felder, setFelder] = useState<Record<string, string | boolean>>({});
  const [format, setFormat] = useState<Format>("pdf");
  const [ablegen, setAblegen] = useState(false);
  const [fehler, setFehler] = useState<string | null>(null);
  const [laedt, setLaedt] = useState(false);
  const [heruntergeladen, setHeruntergeladen] = useState<Heruntergeladen | null>(null);
  const [verjaehrt, setVerjaehrt] = useState<string[]>([]);
  const bestaetigung = useRef<HTMLDialogElement>(null);
  // Mit der Stufe „lesen“ entstehen nur Entwürfe zum Herunterladen; Ablegen und Erfassen setzen
  // „bearbeiten“ voraus (E-54). Ohne Antwort bietet die Seite alles an; der Server prüft ohnehin.
  const [nurLesen, setNurLesen] = useState(false);

  const art = katalog?.find((a) => a.nummer === nummer) ?? null;

  useEffect(() => {
    void api
      .GET("/api/verbindlichkeiten/akten/{akte_id}", { params: { path: { akte_id: akteId } } })
      .then(({ data }) => setNurLesen(data?.stufe === "lesen"));
  }, [akteId]);

  useEffect(() => {
    void api.GET("/api/verbindlichkeiten/schreiben").then(({ data, error }) => {
      if (error) {
        setFehler(fehlertext(error));
      } else {
        setKatalog(data);
      }
    });
  }, []);

  useEffect(() => {
    void api.GET("/api/verbindlichkeiten/absender").then(({ data }) => {
      const daten = data?.absender;
      if (daten) {
        // Wer schon tippt, behält seine Eingabe.
        setAbsender((bisher) => (istLeer(bisher) ? ausDaten(daten) : bisher));
        setMerken(true);
        setGemerkt(true);
      }
    });
  }, []);

  useEffect(() => {
    if (!art) {
      return;
    }
    setVorbelegung(null);
    setHeruntergeladen(null);
    void api
      .GET("/api/verbindlichkeiten/akten/{akte_id}/schreiben/{nummer}", {
        params: { path: { akte_id: akteId, nummer: art.nummer } },
      })
      .then(({ data, error }) => {
        if (error) {
          setFehler(fehlertext(error));
          return;
        }
        setFehler(null);
        setVorbelegung(data);
        setFelder(felderAusVorbelegung(art, data));
        const vorschlag = data.empfaenger.find((v) => v.vorausgewaehlt);
        setWahl(vorschlag?.kennung ?? FREI);
        setEmpfaenger(vorschlag ? ausDaten(vorschlag.anschrift) : LEER);
        setZeichen(vorschlag?.zeichen ?? "");
      });
  }, [akteId, art]);

  // V-02: Ist nach der Berechnung schon etwas verjährt, warnt die Seite vor dem Erzeugen
  // (Vorgabe vom 08.12.2026). Verjährt ist ein Gegenstand nach dem letzten Tag seiner Frist.
  // Bei einem nur behaupteten Titel zählt auch die Variante ohne ihn: Gewarnt wird nach dem
  // früheren Ende.
  useEffect(() => {
    setVerjaehrt([]);
    if (art?.nummer !== "V-02") {
      return;
    }
    void api
      .GET("/api/verbindlichkeiten/akten/{akte_id}", {
        params: { path: { akte_id: akteId }, query: { stichtag: heute() } },
      })
      .then(({ data }) => {
        const stichtag = data?.stichtag;
        const eintraege = [
          ...(data?.verjaehrung ?? []),
          ...(data?.verjaehrung_ohne_behauptete_titel ?? []),
        ];
        setVerjaehrt([
          ...new Set(
            eintraege
              .filter((v) => v.ende !== null && stichtag !== undefined && v.ende < stichtag)
              .map((v) => v.gegenstand),
          ),
        ]);
      });
  }, [akteId, art]);

  function waehleEmpfaenger(kennung: string) {
    setWahl(kennung);
    const vorschlag = vorbelegung?.empfaenger.find((v) => v.kennung === kennung);
    setEmpfaenger(vorschlag ? ausDaten(vorschlag.anschrift) : LEER);
    setZeichen(vorschlag?.zeichen ?? "");
  }

  /** Eingaben für die Schnittstelle; null bei einem ungültigen Betrag. */
  function felderFuerAnfrage(): Record<string, string | boolean> | null {
    const ergebnis: Record<string, string | boolean> = {};
    for (const feld of art?.felder ?? []) {
      const wert = felder[feld.name] ?? (feld.typ === "ja_nein" ? false : "");
      if (feld.typ === "betrag" && typeof wert === "string" && wert.trim()) {
        const text = betragAusEingabe(wert);
        if (text === null) {
          setFehler(`${feld.beschriftung}: Der Betrag ist ungültig, etwa 50,00.`);
          return null;
        }
        ergebnis[feld.name] = text;
      } else {
        ergebnis[feld.name] = typeof wert === "string" ? wert.trim() : wert;
      }
    }
    return ergebnis;
  }

  async function erzeuge(bestaetigt: boolean) {
    if (!art) {
      return;
    }
    const werte = felderFuerAnfrage();
    if (werte === null) {
      return;
    }
    setLaedt(true);
    // Abgelegt wird nur das PDF, als Entwurf und ohne Ereignis (Kap. 9).
    const ablage = ablegen && format === "pdf";
    const { data, error, response } = await api.POST(
      "/api/verbindlichkeiten/akten/{akte_id}/schreiben/{nummer}",
      {
        params: {
          path: { akte_id: akteId, nummer: art.nummer },
          query: { format, ablegen: ablage },
        },
        body: {
          absender: alsDaten(absender),
          empfaenger: alsDaten(empfaenger),
          felder: werte,
          bestaetigt,
          // Nur Schreiben an den Gläubiger nennen „Ihr Zeichen“; leer heißt keines.
          zeichen: art.empfaenger === "glaeubiger" ? zeichen.trim() : "",
        },
        parseAs: "blob",
      },
    );
    setLaedt(false);
    if (error || !(data instanceof Blob)) {
      if (response.status === 503 && format === "pdf") {
        // Ohne Gotenberg gibt es das Schreiben als Word-Dokument (Kap. 9).
        setFormat("docx");
        setAblegen(false);
        setFehler(`${fehlertext(error)} „Word“ ist jetzt ausgewählt.`);
      } else {
        setFehler(fehlertext(error));
      }
      return;
    }
    setFehler(null);
    const name = `${art.nummer}.${format}`;
    bieteAn(data, name);
    setHeruntergeladen({ datei: name, abgelegt: ablage });
    await merkeOderVergiss();
  }

  /** Nach dem Erzeugen: Absender merken oder einen gemerkten vergessen, wie gewünscht (E-47). */
  async function merkeOderVergiss() {
    if (merken) {
      const { error } = await api.PUT("/api/verbindlichkeiten/absender", {
        body: alsDaten(absender),
      });
      if (error) {
        setFehler(`Der Absender ließ sich nicht merken. ${fehlertext(error)}`);
      } else {
        setGemerkt(true);
      }
    } else if (gemerkt) {
      const { error } = await api.DELETE("/api/verbindlichkeiten/absender");
      if (error) {
        setFehler(`Der gemerkte Absender ließ sich nicht löschen. ${fehlertext(error)}`);
      } else {
        setGemerkt(false);
      }
    }
  }

  function absenden(ereignis: FormEvent) {
    ereignis.preventDefault();
    if (art?.bestaetigung) {
      const dialog = bestaetigung.current;
      if (dialog && typeof dialog.showModal === "function") {
        dialog.showModal();
      } else {
        dialog?.setAttribute("open", "");
      }
      return;
    }
    void erzeuge(false);
  }

  function schliesseBestaetigung() {
    const dialog = bestaetigung.current;
    if (dialog && typeof dialog.close === "function") {
      dialog.close();
    } else {
      dialog?.removeAttribute("open");
    }
  }

  return (
    <article className="kern-stack">
      <hgroup className="kern-hgroup">
        <h1 className="kern-heading-large">Schreiben entwerfen</h1>
        <p className="kern-subline">
          <a className="kern-link" href={`#/akten/${akteId}`}>
            Zurück zur Akte
          </a>
        </p>
      </hgroup>
      <Meldung art="info">
        Jedes Schreiben ist ein Entwurf. Prüfen Sie es vor dem Versand. Das Programm speichert
        das Schreiben nur auf Wunsch und erfasst keinen Versand.
      </Meldung>
      {fehler && <Meldung art="danger">{fehler}</Meldung>}

      {katalog && (
        <div className="kern-form-input">
          <label className="kern-label" htmlFor="s-nummer">
            Schreiben
          </label>
          <div className="kern-form-input__select-wrapper">
            <select
              id="s-nummer"
              className="kern-form-input__select"
              value={nummer}
              onChange={(e) => setNummer(e.target.value)}
            >
              <option value="">Bitte wählen</option>
              {katalog.map((a) => (
                <option key={a.nummer} value={a.nummer}>
                  {a.nummer}: {a.titel}
                </option>
              ))}
            </select>
          </div>
        </div>
      )}

      {art && vorbelegung && (
        <form onSubmit={absenden} className="kern-stack" aria-label={art.titel}>
          {art.grundlage && <p className="kern-body">Grundlage: {art.grundlage}</p>}
          {verjaehrt.length > 0 && (
            <div className="kern-stack">
              <Meldung art="warning">
                Nach der Berechnung ist die Verjährung schon eingetreten für: {verjaehrt.join(", ")}
                . Ein Ratenangebot und jede gezahlte Rate erkennen die Forderung an. Was Sie auf
                eine verjährte Forderung zahlen, bekommen Sie in der Regel nicht zurück. Prüfen Sie,
                ob stattdessen V-06 (Einrede der Verjährung) passt. Sie können das Ratenangebot
                trotzdem erzeugen.
              </Meldung>
              <div>
                <button
                  type="button"
                  className="kern-btn kern-btn--secondary"
                  onClick={() => setNummer("V-06")}
                >
                  <span className="kern-label">Stattdessen V-06 entwerfen</span>
                </button>
              </div>
            </div>
          )}

          <AnschriftFelder
            id="s-absender"
            titel="Absender (Sie)"
            wert={absender}
            setWert={setAbsender}
            ortPflicht
          />
          <div className="kern-form-check">
            <input
              id="s-merken"
              type="checkbox"
              className="kern-form-check__checkbox"
              checked={merken}
              onChange={(e) => setMerken(e.target.checked)}
            />
            <label className="kern-label" htmlFor="s-merken">
              Absender für die nächsten Schreiben merken (verschlüsselt gespeichert)
            </label>
          </div>

          <div className="kern-form-input">
            <label className="kern-label" htmlFor="s-empfaenger">
              Empfänger
            </label>
            <div className="kern-form-input__select-wrapper">
              <select
                id="s-empfaenger"
                className="kern-form-input__select"
                value={wahl}
                onChange={(e) => waehleEmpfaenger(e.target.value)}
              >
                {vorbelegung.empfaenger.map((v) => (
                  <option key={v.kennung} value={v.kennung}>
                    {empfaengerName(v.kennung, v.anschrift)}
                  </option>
                ))}
                <option value={FREI}>Anderer Empfänger</option>
              </select>
            </div>
          </div>
          <AnschriftFelder
            id="s-empfaenger-anschrift"
            titel="Anschrift des Empfängers (änderbar)"
            wert={empfaenger}
            setWert={setEmpfaenger}
            ortPflicht={false}
          />
          {art.empfaenger === "glaeubiger" && (
            // Vorschlag für den Wortlaut, den Henry entscheidet (M9b): Beschriftung.
            <Feld id="s-zeichen" label={<>Ihr Zeichen (Aktenzeichen des Empfängers) {OPTIONAL}</>}>
              <input
                id="s-zeichen"
                className="kern-form-input__input"
                maxLength={300}
                value={zeichen}
                onChange={(e) => setZeichen(e.target.value)}
              />
            </Feld>
          )}

          {art.felder.length > 0 && (
            <fieldset className="kern-fieldset">
              <legend className="kern-label">Angaben im Schreiben</legend>
              <div className="kern-fieldset__body kern-stack">
                {art.mindestens_eins.length > 0 && (
                  <p className="kern-body">Mindestens einen Nachweis ankreuzen.</p>
                )}
                {art.felder.map((feld) => {
                  const id = `s-feld-${feld.name}`;
                  const wert = felder[feld.name];
                  const setze = (neu: string | boolean) =>
                    setFelder({ ...felder, [feld.name]: neu });
                  if (feld.typ === "ja_nein") {
                    return (
                      <div className="kern-form-check" key={feld.name}>
                        <input
                          id={id}
                          type="checkbox"
                          className="kern-form-check__checkbox"
                          checked={wert === true}
                          onChange={(e) => setze(e.target.checked)}
                        />
                        <label className="kern-label" htmlFor={id}>
                          {feld.beschriftung}
                        </label>
                      </div>
                    );
                  }
                  const text = typeof wert === "string" ? wert : "";
                  const label = feld.pflicht ? (
                    feld.beschriftung
                  ) : (
                    <>
                      {feld.beschriftung} {OPTIONAL}
                    </>
                  );
                  return (
                    <Feld id={id} label={label} key={feld.name}>
                      {feld.typ === "mehrzeilig" ? (
                        <textarea
                          id={id}
                          className="kern-form-input__input"
                          rows={3}
                          required={feld.pflicht}
                          value={text}
                          onChange={(e) => setze(e.target.value)}
                        />
                      ) : (
                        <input
                          id={id}
                          className="kern-form-input__input"
                          type={feld.typ === "datum" ? "date" : "text"}
                          inputMode={feld.typ === "betrag" ? "decimal" : undefined}
                          required={feld.pflicht}
                          value={text}
                          onChange={(e) => setze(e.target.value)}
                        />
                      )}
                    </Feld>
                  );
                })}
              </div>
            </fieldset>
          )}

          <fieldset className="kern-fieldset">
            <legend className="kern-label">Format</legend>
            <div className="kern-fieldset__body kern-fieldset__body--horizontal">
              {(
                [
                  ["pdf", "PDF"],
                  ["docx", "Word (zum Bearbeiten)"],
                ] as const
              ).map(([wert, name]) => (
                <div className="kern-form-check" key={wert}>
                  <input
                    id={`s-format-${wert}`}
                    type="radio"
                    name="format"
                    className="kern-form-check__radio"
                    checked={format === wert}
                    onChange={() => {
                      setFormat(wert);
                      if (wert !== "pdf") setAblegen(false);
                    }}
                  />
                  <label className="kern-label" htmlFor={`s-format-${wert}`}>
                    {name}
                  </label>
                </div>
              ))}
            </div>
          </fieldset>

          {!nurLesen && (
            <>
              <div className="kern-form-check">
                <input
                  id="s-ablegen"
                  type="checkbox"
                  className="kern-form-check__checkbox"
                  checked={ablegen}
                  disabled={format !== "pdf"}
                  aria-describedby="s-ablegen-hinweis"
                  onChange={(e) => setAblegen(e.target.checked)}
                />
                <label className="kern-label" htmlFor="s-ablegen">
                  Als Entwurf bei den Dokumenten der Akte ablegen
                </label>
              </div>
              <div className="kern-hint" id="s-ablegen-hinweis">
                Abgelegt wird nur das PDF, verschlüsselt wie jedes Dokument. Ein Ereignis entsteht
                nicht; den Versand erfassen Sie selbst.
              </div>
            </>
          )}

          <div>
            <button type="submit" className="kern-btn kern-btn--primary" disabled={laedt}>
              <span className="kern-label">Entwurf herunterladen</span>
            </button>
          </div>

          {art.bestaetigung && (
            <dialog
              ref={bestaetigung}
              className="kern-dialog"
              aria-labelledby="s-bestaetigung-titel"
              aria-describedby="s-bestaetigung-text"
            >
              <header className="kern-dialog__header">
                <h2 className="kern-title kern-title--large" id="s-bestaetigung-titel">
                  Bitte vor dem Erzeugen lesen
                </h2>
              </header>
              <section className="kern-dialog__body">
                <p className="kern-body" id="s-bestaetigung-text">
                  {art.bestaetigung}
                </p>
              </section>
              <footer className="kern-dialog__footer">
                <button
                  type="button"
                  className="kern-btn kern-btn--secondary"
                  onClick={schliesseBestaetigung}
                >
                  <span className="kern-label">Abbrechen</span>
                </button>
                <button
                  type="button"
                  className="kern-btn kern-btn--primary"
                  onClick={() => {
                    schliesseBestaetigung();
                    void erzeuge(true);
                  }}
                >
                  <span className="kern-label">Gelesen, Entwurf erzeugen</span>
                </button>
              </footer>
            </dialog>
          )}
        </form>
      )}

      {art && heruntergeladen && (
        <Nachher
          akteId={akteId}
          nummer={art.nummer}
          datei={heruntergeladen.datei}
          abgelegt={heruntergeladen.abgelegt}
          erfassen={!nurLesen}
        />
      )}
    </article>
  );
}

/**
 * Nach dem Herunterladen: Hinweis, und bei V-06 das Angebot, die erhobene Einrede nach dem
 * Versand als Ereignis zu erfassen (Kap. 9: kein Ereignis beim Erzeugen).
 */
function Nachher({
  akteId,
  nummer,
  datei,
  abgelegt,
  erfassen,
}: Heruntergeladen & { akteId: string; nummer: string; erfassen: boolean }) {
  const [datum, setDatum] = useState(heute());
  const [erfasst, setErfasst] = useState(false);
  const [fehler, setFehler] = useState<string | null>(null);

  async function erfasse(ereignis: FormEvent) {
    ereignis.preventDefault();
    const { error } = await api.POST("/api/verbindlichkeiten/akten/{akte_id}/ereignisse", {
      params: { path: { akte_id: akteId } },
      body: { typ: "verjaehrung_eingewandt", datum },
    });
    if (error) {
      setFehler(fehlertext(error));
      return;
    }
    setFehler(null);
    setErfasst(true);
  }

  return (
    <section aria-labelledby="s-nachher" className="kern-stack">
      <h2 className="kern-heading-medium" id="s-nachher">
        Nach dem Versand
      </h2>
      <Meldung art="success">
        {datei} ist heruntergeladen.
        {abgelegt && " Es liegt als Entwurf bei den Dokumenten der Akte."} Antworten des
        Empfängers, etwa eine Quittung, erfassen Sie als Ereignis in der Akte.
      </Meldung>
      {nummer === "V-06" &&
        erfassen &&
        (erfasst ? (
          <Meldung art="success">„Verjährung eingewandt“ ist in der Akte erfasst.</Meldung>
        ) : (
          <form onSubmit={(e) => void erfasse(e)} className="kern-stack" aria-label="Versand erfassen">
            {fehler && <Meldung art="danger">{fehler}</Meldung>}
            <p className="kern-body">
              Haben Sie das Schreiben abgeschickt? Dann können Sie die Einrede als Ereignis
              „Verjährung eingewandt“ erfassen.
            </p>
            <Feld id="s-versand" label="Abgeschickt am">
              <input
                id="s-versand"
                type="date"
                className="kern-form-input__input"
                required
                value={datum}
                onChange={(e) => setDatum(e.target.value)}
              />
            </Feld>
            <div>
              <button type="submit" className="kern-btn kern-btn--secondary">
                <span className="kern-label">Als Ereignis erfassen</span>
              </button>
            </div>
          </form>
        ))}
      <p className="kern-body">
        <a className="kern-link" href={`#/akten/${akteId}`}>
          Zurück zur Akte
        </a>
      </p>
    </section>
  );
}
