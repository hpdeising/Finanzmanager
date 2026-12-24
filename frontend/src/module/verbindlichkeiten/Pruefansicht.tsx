// SPDX-License-Identifier: AGPL-3.0-or-later
// Prüfansicht eines ausgelesenen Schreibens (Fachkonzept 11.1, E-67; M9e): das Dokument links, die
// gefundenen Werte rechts, je Wert Seite, Fundstelle und was die Akte dazu enthält. Kein Wert ist
// vorausgewählt. Gewählte Werte lassen sich vor dem Übernehmen ändern; sie entstehen alle
// zusammen, und scheitert einer, entsteht keiner. Übernehmen berichtigt nichts: Kommt ein Wert zu
// etwas Vorhandenem hinzu, heißt die Auswahl „Zusätzlich anlegen“, und der Server sagt vorher, was
// danach in der Akte steht.
import { useCallback, useEffect, useMemo, useRef, useState } from "react";

import { api, fehlertext, type Schemas } from "../../kern/api/client";
import { betragAusEingabe, formatiereBetrag } from "../../kern/geld";
import { Meldung } from "../../kern/Meldung";
import { BerichtigenAusSchreiben } from "./BestandteilBerichtigen";
import { ZEILE } from "./Glaeubiger";
import { BESTANDTEILART, STELLE, WIEDERVORLAGEKATEGORIE, ZINSREGELTYP } from "./texte";
import {
  KEINE_WAHL,
  useVertreterliste,
  VertreterFelder,
  vertreterIdAus,
  type VertreterWahl,
} from "./Vertreter";

type Dokument = Schemas["DokumentAusgabe"];
type Ansicht = Schemas["Pruefansicht"];
type Wert = Schemas["PruefwertAusgabe"];
type Eintrag = Schemas["UebernahmeEingabe"]["eintraege"][number];

const GRUPPE: Record<Wert["gruppe"], string> = {
  absender: "Absender",
  aktenzeichen: "Aktenzeichen",
  datum: "Datum des Schreibens",
  hauptforderung: "Hauptforderung",
  kosten: "Kosten",
  zinsbetrag: "Zinsen (Betrag)",
  zinssatz: "Zinssatz",
  zahlung: "Zahlung",
  frist: "Im Schreiben genannte Frist",
  gesamtsumme: "Gesamtsumme",
};

const STAND: Record<Schemas["Stand"], string> = {
  neu: "Nicht in der Akte",
  gleich: "Stimmt mit der Akte überein",
  abweichend: "Weicht von der Akte ab",
  moegliche_dublette: "Vielleicht schon erfasst",
};

const BELEG: Partial<Record<Schemas["Beleg"], string>> = {
  nicht_gefunden: "Diese Stelle steht so nicht auf der genannten Seite. Prüfe den Wert am Dokument.",
  wert_fehlt: "Die Stelle gibt es, der Wert steht dort aber nicht. Prüfe ihn am Dokument.",
};

/** Was die Person zu einem Wert eingibt; Beträge und Sätze in deutscher Schreibweise. */
interface Felder {
  gewaehlt: boolean;
  kennung: string;
  bestandteilart: Schemas["Bestandteilart"] | "";
  betrag: string;
  tag: string;
  zinsregeltyp: Schemas["Zinsregeltyp"] | "";
  satz: string;
  ab: string;
  bis: string;
  stelle: Schemas["Stelle"] | "";
  vertreter: VertreterWahl;
  aktenzeichen: string;
  kategorie: Schemas["Wiedervorlagekategorie"] | "";
  betreff: string;
  notiz: string;
}

const komma = (text: string | null) => (text ?? "").replace(".", ",");

function felderAus(w: Wert): Felder {
  const v = w.vorbelegung;
  return {
    gewaehlt: false,
    kennung: v?.kennung ?? "",
    bestandteilart: v?.bestandteilart ?? "",
    betrag: komma(v?.betrag ?? null),
    tag: v?.tag ?? "",
    zinsregeltyp: v?.zinsregeltyp ?? "",
    satz: komma(v?.satz ?? null),
    ab: v?.ab ?? "",
    bis: v?.bis ?? "",
    stelle: v?.stelle ?? "",
    vertreter: KEINE_WAHL,
    aktenzeichen: v?.aktenzeichen ?? "",
    kategorie: v?.kategorie ?? "",
    betreff: v?.betreff ?? "",
    notiz: v?.notiz ?? "",
  };
}

const BRAUCHT_SATZ = new Set<string>(["fest", "basiszins_plus"]);

/** Bei diesem Stand kommt ein Wert der Art zu etwas Vorhandenem hinzu; der Server prüft es neu. */
const KOMMT_HINZU: Partial<Record<Art, Schemas["Stand"][]>> = {
  bestandteil: ["gleich", "abweichend", "moegliche_dublette"],
  zahlung: ["gleich", "moegliche_dublette"],
  zinsregel: ["gleich"],
};

/** So lange wartet die Abfrage der Folgen nach der letzten Eingabe, in Millisekunden. */
const RUHE = 300;

export const HINWEIS_NEU =
  "Bei den gewählten Werten steht ein neuer Hinweis. Lies ihn und übernimm dann noch einmal.";

type Art = NonNullable<Wert["vorbelegung"]>["art"];

/** Der Eintrag für die Schnittstelle oder, was daran noch fehlt. */
function eintragAus(art: Art, f: Felder, vertreterId: string | null): Eintrag | string {
  switch (art) {
    case "bestandteil": {
      const betrag = betragAusEingabe(f.betrag);
      if (f.bestandteilart === "") return "Wähle die Art des Bestandteils.";
      if (f.kennung.trim() === "") return "Gib eine Kennung an.";
      if (betrag === null) return "Der Betrag ist ungültig, etwa 1.234,56.";
      return { art, inhalt: { kennung: f.kennung, art: f.bestandteilart, betrag } };
    }
    case "zinsregel": {
      if (f.kennung === "") return "Wähle, welcher Bestandteil verzinst wird.";
      if (f.zinsregeltyp === "") return "Wähle die Art der Zinsregel.";
      if (f.ab === "") return "Gib an, ab wann die Zinsen laufen.";
      const satz = BRAUCHT_SATZ.has(f.zinsregeltyp) ? betragAusEingabe(f.satz) : null;
      if (BRAUCHT_SATZ.has(f.zinsregeltyp) && satz === null) {
        return "Der Satz ist ungültig, etwa 5 oder 4,5.";
      }
      return {
        art,
        inhalt: {
          bestandteil: f.kennung,
          regel: {
            typ: f.zinsregeltyp,
            ab: f.ab,
            bis: f.bis || null,
            satz: f.zinsregeltyp === "fest" ? satz : null,
            aufschlag: f.zinsregeltyp === "basiszins_plus" ? satz : null,
          },
        },
      };
    }
    case "aktenzeichen":
      if (f.stelle === "") return "Wähle, wessen Aktenzeichen das ist.";
      if (f.aktenzeichen.trim() === "") return "Gib das Aktenzeichen an.";
      return {
        art,
        inhalt: { stelle: f.stelle, aktenzeichen: f.aktenzeichen, vertreter_id: vertreterId },
      };
    case "zahlung": {
      const betrag = betragAusEingabe(f.betrag);
      if (f.tag === "") return "Gib das Datum der Zahlung an.";
      if (betrag === null) return "Der Betrag ist ungültig, etwa 1.234,56.";
      return { art, inhalt: { datum: f.tag, betrag } };
    }
    case "wiedervorlage":
      if (f.kategorie === "") return "Wähle eine Kategorie.";
      if (f.betreff.trim() === "") return "Gib einen Betreff an.";
      if (f.tag === "") return "Gib an, wann die Wiedervorlage fällig ist.";
      return {
        art,
        inhalt: {
          kategorie: f.kategorie,
          betreff: f.betreff,
          faellig_am: f.tag,
          notiz: f.notiz || null,
        },
      };
    case "datum_schreiben":
      return f.tag === "" ? "Gib das Datum an." : { art, inhalt: { tag: f.tag } };
  }
}

function Text({
  id,
  label,
  wert,
  setWert,
  ...rest
}: {
  id: string;
  label: string;
  wert: string;
  setWert: (wert: string) => void;
  type?: "text" | "date";
  inputMode?: "decimal";
  maxLength?: number;
}) {
  return (
    <div className="kern-form-input">
      <label className="kern-label" htmlFor={id}>
        {label}
      </label>
      <input
        id={id}
        className="kern-form-input__input"
        value={wert}
        onChange={(e) => setWert(e.target.value)}
        {...rest}
      />
    </div>
  );
}

function Auswahl<T extends string>({
  id,
  label,
  werte,
  wert,
  setWert,
}: {
  id: string;
  label: string;
  werte: [T, string][];
  wert: T | "";
  setWert: (wert: T | "") => void;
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
          onChange={(e) => setWert(e.target.value as T | "")}
        >
          <option value="">Bitte wählen</option>
          {werte.map(([schluessel, name]) => (
            <option key={schluessel} value={schluessel}>
              {name}
            </option>
          ))}
        </select>
      </div>
    </div>
  );
}

const paare = <T extends string>(texte: Record<T, string>) =>
  Object.entries(texte) as [T, string][];
const ZINSREGELN = paare(ZINSREGELTYP).filter(([typ]) => typ !== "keine");

function Eingaben({
  id,
  art,
  f,
  setze,
  bestandteile,
  vertreter,
}: {
  id: string;
  art: Art;
  f: Felder;
  setze: (teil: Partial<Felder>) => void;
  bestandteile: string[];
  vertreter: Parameters<typeof VertreterFelder>[0]["liste"];
}) {
  const betrag = (
    <Text
      id={`${id}-betrag`}
      label="Betrag in Euro"
      inputMode="decimal"
      wert={f.betrag}
      setWert={(wert) => setze({ betrag: wert })}
    />
  );
  const tag = (label: string) => (
    <Text
      id={`${id}-tag`}
      label={label}
      type="date"
      wert={f.tag}
      setWert={(wert) => setze({ tag: wert })}
    />
  );
  switch (art) {
    case "bestandteil":
      return (
        <>
          <Text
            id={`${id}-kennung`}
            label="Kennung"
            wert={f.kennung}
            setWert={(kennung) => setze({ kennung })}
          />
          <Auswahl
            id={`${id}-art`}
            label="Art"
            werte={paare(BESTANDTEILART)}
            wert={f.bestandteilart}
            setWert={(bestandteilart) => setze({ bestandteilart })}
          />
          {betrag}
        </>
      );
    case "zinsregel":
      return (
        <>
          <Auswahl
            id={`${id}-bestandteil`}
            label="Verzinster Bestandteil"
            werte={bestandteile.map((b) => [b, b])}
            wert={bestandteile.includes(f.kennung) ? f.kennung : ""}
            setWert={(kennung) => setze({ kennung })}
          />
          <Auswahl
            id={`${id}-typ`}
            label="Zinsen"
            werte={ZINSREGELN}
            wert={f.zinsregeltyp}
            setWert={(zinsregeltyp) => setze({ zinsregeltyp })}
          />
          {BRAUCHT_SATZ.has(f.zinsregeltyp) && (
            <Text
              id={`${id}-satz`}
              label={
                f.zinsregeltyp === "fest"
                  ? "Jahreszins in Prozent"
                  : "Aufschlag in Prozentpunkten"
              }
              inputMode="decimal"
              wert={f.satz}
              setWert={(satz) => setze({ satz })}
            />
          )}
          <Text
            id={`${id}-ab`}
            label="Zinsen ab"
            type="date"
            wert={f.ab}
            setWert={(ab) => setze({ ab })}
          />
          <Text
            id={`${id}-bis`}
            label="Zinsen bis (optional)"
            type="date"
            wert={f.bis}
            setWert={(bis) => setze({ bis })}
          />
        </>
      );
    case "aktenzeichen":
      return (
        <>
          <Auswahl
            id={`${id}-stelle`}
            label="Stelle"
            werte={paare(STELLE)}
            wert={f.stelle}
            setWert={(stelle) => setze({ stelle })}
          />
          {f.stelle === "vertreter" && (
            <VertreterFelder
              id={`${id}-vertreter`}
              leer="Bitte wählen"
              liste={vertreter}
              wert={f.vertreter}
              setWert={(wahl) => setze({ vertreter: wahl })}
            />
          )}
          <Text
            id={`${id}-zeichen`}
            label="Aktenzeichen"
            maxLength={ZEILE}
            wert={f.aktenzeichen}
            setWert={(aktenzeichen) => setze({ aktenzeichen })}
          />
        </>
      );
    case "zahlung":
      return (
        <>
          {tag("Datum der Zahlung")}
          {betrag}
        </>
      );
    case "wiedervorlage":
      return (
        <>
          <Auswahl
            id={`${id}-kategorie`}
            label="Kategorie"
            werte={paare(WIEDERVORLAGEKATEGORIE)}
            wert={f.kategorie}
            setWert={(kategorie) => setze({ kategorie })}
          />
          <Text
            id={`${id}-betreff`}
            label="Betreff"
            maxLength={ZEILE}
            wert={f.betreff}
            setWert={(betreff) => setze({ betreff })}
          />
          {tag("Fällig am")}
          <div className="kern-form-input">
            <label className="kern-label" htmlFor={`${id}-notiz`}>
              Notiz <span className="kern-label__optional">(optional)</span>
            </label>
            <textarea
              id={`${id}-notiz`}
              className="kern-form-input__input"
              rows={3}
              value={f.notiz}
              onChange={(e) => setze({ notiz: e.target.value })}
            />
          </div>
        </>
      );
    case "datum_schreiben":
      return tag("Datum des Schreibens");
  }
}

function Summe({ summe }: { summe: NonNullable<Ansicht["summe"]> }) {
  const zahlungen =
    summe.zahlungen === "0.00" ? "" : ` Genannte Zahlungen: ${formatiereBetrag(summe.zahlungen)}.`;
  return (
    <Meldung art={summe.stimmt ? "info" : "warning"}>
      {summe.stimmt
        ? `Die gefundenen Teile ergeben die genannte Gesamtsumme von ${formatiereBetrag(summe.genannt)}.`
        : `Die gefundenen Teile ergeben zusammen ${formatiereBetrag(summe.teile)}, das Schreiben nennt ${formatiereBetrag(summe.genannt)}. Vielleicht fehlt ein Teil, oder das Schreiben rechnet falsch.`}
      {zahlungen}
    </Meldung>
  );
}

const MIME: Record<Dokument["art"], string> = {
  pdf: "application/pdf",
  jpeg: "image/jpeg",
  png: "image/png",
};

/** Ab hier stehen Dokument und Werte nebeneinander, wie in schicht.css. */
const BREIT = "(min-width: 60em)";

/** Das Dokument zum Vergleichen; auf schmalen Fenstern zugeklappt über den Werten. */
function Dokumentansicht({ akteId, dokument }: { akteId: string; dokument: Dokument }) {
  const pfad = `/api/verbindlichkeiten/akten/${akteId}/dokumente/${dokument.id}/inhalt`;
  const [adresse, setAdresse] = useState<string | null>(null);
  const [offen] = useState(() => window.matchMedia(BREIT).matches);

  useEffect(() => {
    let aktiv = true;
    let neu: string | null = null;
    // Der Typ kommt aus der geprüften Art des Dokuments, nie aus der Datei: So öffnet der Browser
    // es nur als PDF oder Bild.
    void fetch(new Request(new URL(pfad, window.location.href)))
      .then(async (antwort) => (antwort.ok ? antwort.arrayBuffer() : null))
      .then((daten) => {
        if (!aktiv || daten === null) return;
        neu = URL.createObjectURL(new Blob([daten], { type: MIME[dokument.art] }));
        setAdresse(neu);
      })
      .catch(() => undefined);
    return () => {
      aktiv = false;
      if (neu !== null) URL.revokeObjectURL(neu);
    };
  }, [pfad, dokument.art]);

  return (
    <details className="fm-aufklapper fm-pruefen__dokument" open={offen}>
      <summary>Dokument ansehen</summary>
      <p>
        <a className="kern-link fm-umbruch" href={pfad} download={dokument.dateiname}>
          {dokument.dateiname} herunterladen
        </a>
      </p>
      {adresse !== null &&
        (dokument.art === "pdf" ? (
          <iframe src={adresse} title={`Dokument ${dokument.dateiname}`} />
        ) : (
          <img src={adresse} alt={`Dokument ${dokument.dateiname}`} />
        ))}
    </details>
  );
}

export function Pruefen({
  akteId,
  dokument,
  auslesungId,
  uebernommen,
  verworfen,
}: {
  akteId: string;
  dokument: Dokument;
  auslesungId: string;
  uebernommen: (anzahl: number) => void;
  verworfen: () => void;
}) {
  const [ansicht, setAnsicht] = useState<Ansicht | null>(null);
  const [felder, setFelder] = useState<Felder[]>([]);
  const [fehler, setFehler] = useState<string | null>(null);
  const [laeuft, setLaeuft] = useState(false);
  // Je Wert, was in der Akte schon steht und danach zusammenkommt; nur bei gewählten Werten.
  const [hinweise, setHinweise] = useState<Record<number, string>>({});
  const meldung = useRef<HTMLDivElement>(null);
  const [vertreter, vertreterNachladen] = useVertreterliste(
    felder.some((f) => f.gewaehlt && f.stelle === "vertreter"),
  );

  useEffect(() => {
    let aktiv = true;
    void api
      .GET("/api/verbindlichkeiten/akten/{akte_id}/auslesungen/{auslesung_id}", {
        params: { path: { akte_id: akteId, auslesung_id: auslesungId } },
      })
      .then(({ data, error }) => {
        if (!aktiv) return;
        if (error) {
          setFehler(fehlertext(error));
          return;
        }
        setAnsicht(data);
        setFelder(data.werte.map(felderAus));
      });
    return () => {
      aktiv = false;
    };
  }, [akteId, auslesungId]);

  useEffect(() => {
    if (fehler) meldung.current?.scrollIntoView?.({ block: "center" });
  }, [fehler]);

  /** Nach dem Berichtigen neu vergleichen; was schon gewählt und eingetippt ist, bleibt. */
  async function vergleicheNeu() {
    const { data, error } = await api.GET(
      "/api/verbindlichkeiten/akten/{akte_id}/auslesungen/{auslesung_id}",
      { params: { path: { akte_id: akteId, auslesung_id: auslesungId } } },
    );
    if (data) setAnsicht(data);
    else setFehler(fehlertext(error));
  }

  const setze = (i: number, teil: Partial<Felder>) =>
    setFelder((alt) => alt.map((f, j) => (i === j ? { ...f, ...teil } : f)));

  const werte = useMemo(() => ansicht?.werte ?? [], [ansicht]);
  const gewaehlt = useMemo(
    () =>
      werte.flatMap((w, i) => {
        const f = felder[i];
        return w.vorbelegung && f?.gewaehlt ? [{ i, f, art: w.vorbelegung.art, wert: w }] : [];
      }),
    [werte, felder],
  );
  const frageFolgen = useCallback(async () => {
    const fertige = gewaehlt.flatMap(({ i, art, f }) => {
      const eintrag = art in KOMMT_HINZU ? eintragAus(art, f, null) : "";
      return typeof eintrag === "string" ? [] : [{ i, eintrag }];
    });
    if (fertige.length === 0) return {};
    const { data, error } = await api.POST(
      "/api/verbindlichkeiten/akten/{akte_id}/auslesungen/{auslesung_id}/folgen",
      {
        params: { path: { akte_id: akteId, auslesung_id: auslesungId } },
        body: { eintraege: fertige.map((g) => g.eintrag) },
      },
    );
    if (error) return fehlertext(error);
    return Object.fromEntries(
      fertige.flatMap(({ i }, n) => {
        const text = data.hinweise[n];
        return text ? [[i, text] as const] : [];
      }),
    );
  }, [gewaehlt, akteId, auslesungId]);

  useEffect(() => {
    let aktiv = true;
    const wecker = setTimeout(() => {
      // Einen Fehler meldet erst das Übernehmen; hier ist die Eingabe vielleicht noch halb.
      void frageFolgen().then((neu) => {
        if (aktiv && typeof neu !== "string") setHinweise(neu);
      });
    }, RUHE);
    return () => {
      aktiv = false;
      clearTimeout(wecker);
    };
  }, [frageFolgen]);
  const neueBestandteile = gewaehlt
    .filter((g) => g.art === "bestandteil" && g.f.kennung.trim() !== "")
    .map((g) => g.f.kennung);
  const bestandteile = [...new Set([...(ansicht?.bestandteile ?? []), ...neueBestandteile])];
  const zinsenDoppelt =
    gewaehlt.some((g) => g.art === "bestandteil" && g.f.bestandteilart === "zinsen") &&
    gewaehlt.some((g) => g.art === "zinsregel");

  async function uebernehmen() {
    if (gewaehlt.length === 0) {
      setFehler("Wähle mindestens einen Wert, den du übernehmen willst.");
      return;
    }
    setFehler(null);
    // Erst alles prüfen, dann neue Vertreter anlegen: So entsteht nichts bei halben Angaben.
    for (const { art, f, wert } of gewaehlt) {
      const name = `${GRUPPE[wert.gruppe]} „${wert.wert}“`;
      const eintrag = eintragAus(art, f, null);
      if (typeof eintrag === "string") return setFehler(`${name}: ${eintrag}`);
      if (art === "aktenzeichen" && f.stelle === "vertreter" && f.vertreter.wahl === "") {
        return setFehler(`${name}: Wähle den Vertreter, zu dem das Aktenzeichen gehört.`);
      }
      if (art === "zinsregel" && !bestandteile.includes(f.kennung)) {
        return setFehler(`${name}: Wähle, welcher Bestandteil verzinst wird.`);
      }
    }
    setLaeuft(true);
    try {
      // Bestätigt ist nur, was die Person gelesen hat.
      const folgen = await frageFolgen();
      if (typeof folgen === "string") return setFehler(`${folgen} Übernommen ist noch nichts.`);
      setHinweise(folgen);
      if (Object.entries(folgen).some(([i, text]) => hinweise[Number(i)] !== text)) {
        return setFehler(HINWEIS_NEU);
      }
      const eintraege: Eintrag[] = [];
      for (const { i, art, f } of gewaehlt) {
        let vertreterId: string | null = null;
        if (art === "aktenzeichen" && f.stelle === "vertreter") {
          const id = await vertreterIdAus(
            f.vertreter,
            (wahl) => setze(i, { vertreter: wahl }),
            vertreterNachladen,
          );
          if ("fehler" in id) return setFehler(id.fehler);
          vertreterId = id.id;
        }
        const eintrag = eintragAus(art, f, vertreterId);
        if (typeof eintrag === "string") continue;
        eintraege.push(i in folgen ? ({ ...eintrag, zusaetzlich: true } as Eintrag) : eintrag);
      }
      const { data, error } = await api.POST(
        "/api/verbindlichkeiten/akten/{akte_id}/auslesungen/{auslesung_id}/uebernehmen",
        {
          params: { path: { akte_id: akteId, auslesung_id: auslesungId } },
          body: { eintraege },
        },
      );
      if (error) return setFehler(`${fehlertext(error)} Übernommen ist noch nichts.`);
      uebernommen(data.anzahl);
    } finally {
      setLaeuft(false);
    }
  }

  async function verwerfen() {
    setLaeuft(true);
    const { error } = await api.DELETE(
      "/api/verbindlichkeiten/akten/{akte_id}/auslesungen/{auslesung_id}",
      { params: { path: { akte_id: akteId, auslesung_id: auslesungId } } },
    );
    setLaeuft(false);
    if (error) setFehler(fehlertext(error));
    else verworfen();
  }

  const verwerfenKnopf = (
    <button
      type="button"
      className="kern-btn kern-btn--secondary"
      disabled={laeuft}
      onClick={() => void verwerfen()}
    >
      <span className="kern-label">Ergebnis verwerfen</span>
    </button>
  );
  const fehlerfeld = (
    <div ref={meldung}>{fehler && <Meldung art="danger">{fehler}</Meldung>}</div>
  );
  if (ansicht === null) {
    return fehler ? (
      <>
        {fehlerfeld}
        <div className="fm-aktionen">{verwerfenKnopf}</div>
      </>
    ) : (
      <p className="kern-body">Lädt …</p>
    );
  }
  return (
    <div className="fm-pruefen">
      <Dokumentansicht akteId={akteId} dokument={dokument} />
      <section className="kern-stack" aria-labelledby="gefunden">
        <h2 className="kern-heading-medium" id="gefunden">
          Gefundene Werte
        </h2>
        <p className="kern-body">
          Ein Sprachmodell kann sich irren. Vergleiche jeden Wert mit dem Dokument und wähle aus, was
          in die Akte kommt. Was du nicht wählst, wird nicht eingetragen.
        </p>
        {werte.some((w) => w.beleg === "ungeprueft") && (
          <p className="kern-body fm-fett">
            Bei einem Bild oder Scan kann das Programm die genannten Stellen nicht nachprüfen.
          </p>
        )}
        {ansicht.summe && <Summe summe={ansicht.summe} />}
        {werte.length === 0 && (
          <p className="kern-body">Das Modell hat in diesem Dokument keine Werte gefunden.</p>
        )}
        <ul className="fm-pruefwerte">
          {werte.map((w, i) => {
            const f = felder[i];
            const id = `p-${i}`;
            const beleg = BELEG[w.beleg];
            const art = w.vorbelegung?.art;
            const hinweis = f?.gewaehlt ? hinweise[i] : undefined;
            const zusaetzlich =
              hinweis !== undefined || (art !== undefined && KOMMT_HINZU[art]?.includes(w.stand));
            return (
              <li key={id} className="fm-pruefwert">
                <div className="fm-stapel-eng">
                  <p className="fm-klein fm-leise">{GRUPPE[w.gruppe]}</p>
                  <p className="fm-fett fm-umbruch" id={`${id}-wert`}>
                    {w.wert}
                  </p>
                  {w.zusatz && <p className="fm-umbruch">{w.zusatz}</p>}
                  <ul className="fm-etiketten" aria-label="Vergleich mit der Akte">
                    <li>
                      <span
                        className={`fm-etikett${
                          w.stand === "abweichend" || w.stand === "moegliche_dublette"
                            ? " fm-etikett--frist"
                            : ""
                        }`}
                      >
                        {STAND[w.stand]}
                      </span>
                    </li>
                  </ul>
                  {w.in_akte.length > 0 && (
                    <p className="fm-klein fm-umbruch">In der Akte: {w.in_akte.join("; ")}</p>
                  )}
                  <p className="fm-klein fm-leise fm-umbruch">
                    Seite {w.seite}: „{w.fundstelle}“
                  </p>
                  {beleg && <p className="fm-klein fm-fett">{beleg}</p>}
                </div>
                {w.berichtigen && w.vorbelegung?.betrag && (
                  <BerichtigenAusSchreiben
                    akteId={akteId}
                    kennung={w.berichtigen}
                    betrag={w.vorbelegung.betrag}
                    fertig={() => {
                      // Sonst legte „Übernehmen“ denselben Betrag noch einmal an.
                      setze(i, { gewaehlt: false });
                      void vergleicheNeu();
                    }}
                  />
                )}
                {w.vorbelegung && f && (
                  <>
                    <div className="kern-form-check">
                      <input
                        id={`${id}-wahl`}
                        type="checkbox"
                        className="kern-form-check__checkbox"
                        aria-describedby={`${id}-wert`}
                        checked={f.gewaehlt}
                        onChange={(e) => setze(i, { gewaehlt: e.target.checked })}
                      />
                      <label className="kern-label" htmlFor={`${id}-wahl`}>
                        {w.vorbelegung.art === "wiedervorlage"
                          ? "Als Wiedervorlage übernehmen"
                          : zusaetzlich
                            ? "Zusätzlich anlegen"
                            : "Übernehmen"}
                      </label>
                    </div>
                    {hinweis && <Meldung art="warning">{hinweis}</Meldung>}
                    {f.gewaehlt && (
                      <div className="fm-formular" role="group" aria-labelledby={`${id}-wert`}>
                        <Eingaben
                          id={id}
                          art={w.vorbelegung.art}
                          f={f}
                          setze={(teil) => setze(i, teil)}
                          bestandteile={bestandteile}
                          vertreter={vertreter}
                        />
                      </div>
                    )}
                  </>
                )}
              </li>
            );
          })}
        </ul>
        {zinsenDoppelt && (
          <Meldung art="warning">
            Du übernimmst einen festen Zinsbetrag und eine Zinsregel. Prüfe, dass die Regel erst nach
            dem Zeitraum beginnt, den der Betrag schon enthält, sonst zählen Zinsen doppelt.
          </Meldung>
        )}
        {fehlerfeld}
        <div className="fm-aktionen">
          {werte.some((w) => w.vorbelegung) && (
            <button
              type="button"
              className="kern-btn kern-btn--primary"
              disabled={laeuft}
              onClick={() => void uebernehmen()}
            >
              <span className="kern-label">
                {gewaehlt.length === 0
                  ? "Gewählte Werte übernehmen"
                  : gewaehlt.length === 1
                    ? "Einen Wert übernehmen"
                    : `${gewaehlt.length} Werte übernehmen`}
              </span>
            </button>
          )}
          {verwerfenKnopf}
        </div>
      </section>
    </div>
  );
}
