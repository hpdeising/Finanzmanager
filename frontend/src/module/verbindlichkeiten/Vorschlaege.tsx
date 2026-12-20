// SPDX-License-Identifier: AGPL-3.0-or-later
// Vorschläge eines Sprachmodells (Fachkonzept 11.1, E-64; M9c): Die Seite zeigt der Person ihre
// offenen Vorschläge mit „Übernehmen“ und „Verwerfen“. Übernehmen erfasst den Eintrag über
// dieselbe Logik wie das Erfassen in der Oberfläche; scheitert es, bleibt der Vorschlag offen,
// mit der Meldung des Erfassens. Lässt sich ein Vorschlag nicht lesen, kann sie ihn nur
// verwerfen.
// Wortlaute dieser Seite und des Hinweises: Vorschlag (M9c), noch nicht entschieden.
import { useCallback, useEffect, useState } from "react";

import { api, fehlertext, type Schemas } from "../../kern/api/client";
import { formatiereDatum, formatiereZeitpunkt } from "../../kern/datum";
import { formatiereBetrag } from "../../kern/geld";
import { Meldung } from "../../kern/Meldung";
import { EREIGNISTYP, SCHRIFTRICHTUNG, WIEDERVORLAGEKATEGORIE } from "./texte";

type Vorschlag = Schemas["OffenerVorschlagAusgabe"];

/** Abstand zwischen zwei Abfragen des Hinweises, in Millisekunden. */
export const ABSTAND = 60_000;

export const VORSCHLAGSART: Record<string, string> = {
  zahlung: "Zahlung",
  ereignis: "Ereignis",
  bestandteil: "Bestandteil",
  wiedervorlage: "Wiedervorlage",
  schriftverkehr: "Schriftverkehr",
};

type Angabe = [string, string];

function text(wert: unknown): string | null {
  return typeof wert === "string" && wert !== "" ? wert : null;
}

/** Die Angaben eines Vorschlags als Paare aus Bezeichnung und Wert, ohne leere Felder. */
export function angaben(art: string, inhalt: Record<string, unknown>): Angabe[] {
  const liste: Angabe[] = [];
  const datum = (bezeichnung: string, schluessel: string) => {
    const wert = text(inhalt[schluessel]);
    if (wert) {
      liste.push([bezeichnung, formatiereDatum(wert)]);
    }
  };
  const betrag = (bezeichnung: string, schluessel: string) => {
    const wert = text(inhalt[schluessel]);
    if (wert) {
      liste.push([bezeichnung, formatiereBetrag(wert)]);
    }
  };
  const frei = (bezeichnung: string, schluessel: string) => {
    const wert = text(inhalt[schluessel]);
    if (wert) {
      liste.push([bezeichnung, wert]);
    }
  };
  if (art === "zahlung") {
    datum("Datum", "datum");
    betrag("Betrag", "betrag");
  } else if (art === "ereignis") {
    const typ = text(inhalt.typ);
    if (typ) {
      liste.push(["Typ", EREIGNISTYP[typ as Schemas["Ereignistyp"]] ?? typ]);
    }
    datum("Datum", "datum");
    frei("Uhrzeit", "uhrzeit");
    betrag("Betrag", "betrag");
    betrag("Rate", "rate");
    betrag("Bestrittener Betrag", "bestritten_betrag");
    datum("Zahlbar bis", "zahlbar_bis");
    datum("Gültig bis", "gueltig_bis");
    datum("Bekanntgabe am", "bekanntgabe_am");
    frei("Gerichtsvollzieher", "gerichtsvollzieher");
    frei("DR-Aktenzeichen", "dr_aktenzeichen");
    if (inhalt.versaeumnisurteil === true) {
      liste.push(["Versäumnisurteil", "ja"]);
    }
  } else if (art === "wiedervorlage") {
    const kategorie = text(inhalt.kategorie);
    if (kategorie) {
      liste.push([
        "Kategorie",
        WIEDERVORLAGEKATEGORIE[kategorie as Schemas["Wiedervorlagekategorie"]] ?? kategorie,
      ]);
    }
    frei("Betreff", "betreff");
    datum("Fällig am", "faellig_am");
    datum("Erledigt am", "erledigt_am");
    frei("Notiz", "notiz");
  } else if (art === "schriftverkehr") {
    const richtung = text(inhalt.richtung);
    if (richtung) {
      liste.push([
        "Richtung",
        SCHRIFTRICHTUNG[richtung as Schemas["Schriftrichtung"]] ?? richtung,
      ]);
    }
    datum("Datum", "datum");
    frei("Uhrzeit", "uhrzeit");
    frei("Art", "art");
    frei("Text", "text");
  }
  return liste;
}

function Bezug({ vorschlag }: { vorschlag: Vorschlag }) {
  if (vorschlag.akte_id) {
    return (
      <a className="kern-link" href={`#/akten/${vorschlag.akte_id}`}>
        Akte {vorschlag.glaeubiger_name ?? ""}
      </a>
    );
  }
  if (vorschlag.glaeubiger_id) {
    return (
      <a className="kern-link" href={`#/glaeubiger/${vorschlag.glaeubiger_id}`}>
        Gläubiger {vorschlag.glaeubiger_name ?? ""}
      </a>
    );
  }
  return null;
}

function Eintrag({ vorschlag, entschieden }: { vorschlag: Vorschlag; entschieden: () => void }) {
  const [fehler, setFehler] = useState<string | null>(null);
  const [laeuft, setLaeuft] = useState(false);
  const art = VORSCHLAGSART[vorschlag.art] ?? vorschlag.art;
  const pfad = { params: { path: { vorschlag_id: vorschlag.id } } };

  async function uebernehmen() {
    setLaeuft(true);
    setFehler(null);
    const { error } = await api.POST(
      "/api/verbindlichkeiten/vorschlaege/{vorschlag_id}/uebernehmen",
      pfad,
    );
    setLaeuft(false);
    if (error) {
      setFehler(fehlertext(error));
      return;
    }
    entschieden();
  }

  async function verwerfen() {
    setLaeuft(true);
    setFehler(null);
    const { error } = await api.POST(
      "/api/verbindlichkeiten/vorschlaege/{vorschlag_id}/verwerfen",
      pfad,
    );
    setLaeuft(false);
    if (error) {
      setFehler(fehlertext(error));
      return;
    }
    entschieden();
  }

  const titel = `${art}, vorgeschlagen am ${formatiereZeitpunkt(vorschlag.angelegt_am)}`;
  return (
    <li className="fm-vorschlag">
      <section aria-label={titel}>
        <h2 className="kern-heading-small">{titel}</h2>
        <p className="kern-body">
          <Bezug vorschlag={vorschlag} />
        </p>
        {vorschlag.inhalt ? (
          <dl className="kern-description-list">
            {angaben(vorschlag.art, vorschlag.inhalt).map(([bezeichnung, wert]) => (
              <div className="kern-description-list-item" key={bezeichnung}>
                <dt className="kern-description-list-item__key">{bezeichnung}</dt>
                <dd className="kern-description-list-item__value">{wert}</dd>
              </div>
            ))}
          </dl>
        ) : (
          <Meldung art="warning">
            Dieser Vorschlag lässt sich nicht lesen. Du kannst ihn nur verwerfen.
          </Meldung>
        )}
        {fehler && <Meldung art="danger">{fehler}</Meldung>}
        <div className="fm-aktionen">
          {vorschlag.inhalt && (
            <button
              type="button"
              className="kern-btn kern-btn--primary"
              disabled={laeuft}
              onClick={() => void uebernehmen()}
            >
              <span className="kern-label">Übernehmen</span>
            </button>
          )}
          <button
            type="button"
            className="kern-btn kern-btn--secondary"
            disabled={laeuft}
            onClick={() => void verwerfen()}
          >
            <span className="kern-label">Verwerfen</span>
          </button>
        </div>
      </section>
    </li>
  );
}

export function Vorschlaege() {
  const [liste, setListe] = useState<Vorschlag[] | null>(null);
  const [fehler, setFehler] = useState<string | null>(null);

  const laden = useCallback(async () => {
    const { data, error } = await api.GET("/api/verbindlichkeiten/vorschlaege");
    if (error) {
      setFehler(fehlertext(error));
      return;
    }
    setFehler(null);
    setListe(data);
  }, []);

  useEffect(() => {
    void laden();
  }, [laden]);

  return (
    <>
      <h1 className="kern-heading-large">Vorschläge</h1>
      <p className="kern-body">
        Diese Einträge hat eine App mit einem Sprachmodell über deinen Zugang für Sprachmodelle
        vorgeschlagen. Erfasst ist davon nichts, bis du einen Vorschlag übernimmst. Prüfe jeden
        Vorschlag vorher.
      </p>
      {fehler && <Meldung art="danger">{fehler}</Meldung>}
      {liste === null && !fehler && <p className="kern-body">Lädt …</p>}
      {liste?.length === 0 && <p className="kern-body">Es gibt keine offenen Vorschläge.</p>}
      {liste && liste.length > 0 && (
        <ul className="fm-vorschlaege">
          {liste.map((v) => (
            <Eintrag key={v.id} vorschlag={v} entschieden={() => void laden()} />
          ))}
        </ul>
      )}
    </>
  );
}

/** Hinweis über jeder Seite, solange es offene Vorschläge gibt; auf der Seite selbst nicht. */
export function VorschlaegeHinweis({ abstand = ABSTAND }: { abstand?: number }) {
  const [anzahl, setAnzahl] = useState(0);
  const [hash, setHash] = useState(() => window.location.hash);

  useEffect(() => {
    let aktiv = true;
    function frage() {
      setHash(window.location.hash);
      void api.GET("/api/verbindlichkeiten/vorschlaege").then(({ data }) => {
        if (aktiv) {
          setAnzahl(data?.length ?? 0);
        }
      });
    }
    frage();
    const zeitgeber = setInterval(frage, abstand);
    window.addEventListener("hashchange", frage);
    return () => {
      aktiv = false;
      clearInterval(zeitgeber);
      window.removeEventListener("hashchange", frage);
    };
  }, [abstand]);

  if (anzahl === 0 || hash === "#/vorschlaege") {
    return null;
  }
  return (
    <section aria-label="Offene Vorschläge" className="fm-vorschlaege-hinweis">
      <Meldung art="info">
        {anzahl === 1 ? "Ein Vorschlag" : `${anzahl} Vorschläge`} eines Sprachmodells{" "}
        {anzahl === 1 ? "wartet" : "warten"} auf deine Entscheidung. Erfasst ist davon nichts,
        bis du ihn auf der Seite{" "}
        <a className="kern-link" href="#/vorschlaege">
          Vorschläge
        </a>{" "}
        übernimmst.
      </Meldung>
    </section>
  );
}
