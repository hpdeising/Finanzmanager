// SPDX-License-Identifier: AGPL-3.0-or-later
// Der Bestand als Tabelle zum Auswerten (Fachkonzept Kap. 5.7, E-82): Kennzahlen, sortieren,
// suchen, filtern, Einzelheiten unter der Zeile, als CSV speichern. Gerechnet wird im Backend.
import { Fragment, useEffect, useState } from "react";

import { api, fehlertext, type Schemas } from "../../kern/api/client";
import { speichereCsv, type Zelle } from "../../kern/csv";
import { formatiereDatum } from "../../kern/datum";
import { Dialogknopf } from "../../kern/Dialogknopf";
import { Knopf, Textfeld } from "../../kern/formular";
import { formatiereBetrag, formatiereZahl, istNull } from "../../kern/geld";
import { Meldung } from "../../kern/Meldung";
import { DepotFormular, KursFormular } from "./formulare";
import { Kurslinie } from "./Kurslinie";
import { angaben, Kennzahl, Postenliste, type Seite } from "./seite";
import { Kopfzelle, sortiere, Sortierwahl, useSortierung, type Spalte } from "./sortieren";
import {
  geltendeUmrechnung,
  gewinnbetrag,
  gewinnfarbe,
  gewinnprozent,
  KANN_ABWEICHEN,
  kurshinweise,
  kurstext,
  kurzzeichen,
  papiername,
  prozenttext,
  stuecktext,
  WERTPAPIERART,
  type Auswertung,
  type Auswertungszeile,
  type Depotposition,
  type Wertpapier,
  type Wertpapierart,
} from "./texte";
import { NeuerVorgang, Vorgangsliste } from "./Vorgaenge";

type Summe = Schemas["DepotsummeAusgabe"];

/** Position, Auswertung und Wertpapier einer Zeile der Tabelle. */
interface Zeile {
  p: Depotposition;
  a: Auswertungszeile;
  papier: Wertpapier | undefined;
  name: string;
}

/** Bis so viele Wertpapiere stehen alle da. */
const ERSTE = 25;
const VORGAENGE_JE_PAPIER = 5;
const STRICH = "–";
const NAME: Spalte<Zeile> = {
  name: "name",
  titel: "Wertpapier",
  wert: (z) => z.name,
  text: true,
};
const VOR_DER_LINIE: readonly Spalte<Zeile>[] = [
  { name: "stueck", titel: "Stück", wert: (z) => z.p.stueck },
  { name: "kurs", titel: "Kurs", wert: (z) => geltenderKurs(z)?.kurs ?? null },
];
const NACH_DER_LINIE: readonly Spalte<Zeile>[] = [
  { name: "kurswert", titel: "Kurswert", wert: (z) => z.p.kurswert },
  { name: "anteil", titel: "Anteil", wert: (z) => z.a.anteil?.genau ?? null },
  { name: "gewinn", titel: "Gewinn", wert: (z) => z.p.gewinn },
  { name: "prozent", titel: "Gewinn in %", wert: (z) => z.a.gewinn_prozent?.genau ?? null },
  { name: "aus", titel: "Ausschüttungen", wert: (z) => z.a.ausschuettungen.angekommen },
];
const SPALTEN = [NAME, ...VOR_DER_LINIE, ...NACH_DER_LINIE];

/** Der letzte Kurs, wenn er zählt: nie einer von vor einer Teilung. */
const geltenderKurs = ({ p, papier }: Zeile) =>
  p.kurs_vor_teilung === null ? (papier?.kurs ?? null) : null;

const klein = (text: string) => text.toLocaleLowerCase("de");
const zahl = (n: number) => formatiereZahl(String(n));
const wertpapiere = (n: number) => (n === 1 ? "1 Wertpapier" : `${zahl(n)} Wertpapiere`);

// --- Kennzahlen ---------------------------------------------------------------------------------

function Kennzahlen({ auswertung, seite }: { auswertung: Auswertung; seite: Seite }) {
  const { daten, papiere, mitSchluss } = seite;
  const { summe, ausschuettungen, im_monat, nicht_mehr, groesstes, zeilen } = auswertung;
  const ohneEinstand = daten.positionen.filter((p) => !istNull(p.stueck_ohne_einstand)).length;
  const groesste = zeilen.find((z) => z.wertpapier_id === groesstes);
  return (
    <section aria-labelledby="d-stand" className="kern-stack fm-dicht">
      <h2 className="kern-heading-medium" id="d-stand">
        Stand am {formatiereDatum(daten.stichtag)}
      </h2>
      {(daten.bank || daten.geschlossen_am) && (
        <p className="fm-klein fm-leise fm-umbruch">
          {angaben([
            daten.bank,
            daten.geschlossen_am && `Geschlossen am ${formatiereDatum(daten.geschlossen_am)}`,
          ])}
        </p>
      )}
      <dl className="fm-kennzahlen">
        <Kennzahl
          titel="Kurswert"
          wert={
            daten.wertpapiere > 0 && summe.kurswert === null
              ? "Kein Kurs"
              : formatiereBetrag(summe.kurswert ?? "0.00")
          }
        >
          {summe.einstand !== null && <span>Einstand {formatiereBetrag(summe.einstand)}</span>}
          {daten.ohne_kurs > 0 && daten.ohne_kurs < daten.wertpapiere && (
            <span>
              {daten.ohne_kurs === 1
                ? "Ein Wertpapier hat keinen Kurs und fehlt in der Summe."
                : `${zahl(daten.ohne_kurs)} Wertpapiere haben keinen Kurs und fehlen in der Summe.`}
            </span>
          )}
        </Kennzahl>
        <Kennzahl
          titel="Gewinn, nicht realisiert"
          wert={summe.gewinn === null ? STRICH : gewinnbetrag(summe.gewinn)}
          richtung={gewinnfarbe(summe.gewinn)}
        >
          {summe.gewinn_prozent && (
            <span>{gewinnprozent(summe.gewinn_prozent)} auf den Einstand</span>
          )}
          {ohneEinstand > 0 && (
            <span>
              Ohne die Stücke mit unbekanntem Einstand ({wertpapiere(ohneEinstand)})
            </span>
          )}
        </Kennzahl>
        <Kennzahl
          titel="Ausschüttungen, 12 Monate"
          wert={formatiereBetrag(ausschuettungen.angekommen)}
        >
          <span>{formatiereBetrag(im_monat.angekommen)} im Monat, nach Gebühr und Steuer</span>
          {nicht_mehr.anzahl > 0 && (
            <span>
              Davon {formatiereBetrag(nicht_mehr.ausschuettungen.angekommen)} von Wertpapieren, die
              nicht mehr im Bestand sind
            </span>
          )}
        </Kennzahl>
        <Kennzahl
          titel="Größter Anteil"
          wert={groesste?.anteil ? prozenttext(groesste.anteil) : STRICH}
        >
          {groesste && (
            <span className="fm-umbruch">{papiername(papiere.get(groesste.wertpapier_id))}</span>
          )}
        </Kennzahl>
      </dl>
      <div className="fm-aktionsleiste">
        <NeuerVorgang {...seite} />
        <Dialogknopf text="Depot ändern">
          {(schliessen) => <DepotFormular depot={daten} fertig={mitSchluss(schliessen)} />}
        </Dialogknopf>
      </div>
    </section>
  );
}

// --- Einzelheiten -------------------------------------------------------------------------------

function Einzelheiten({ z, seite }: { z: Zeile; seite: Seite }) {
  const { p, a, papier } = z;
  const kurs = geltenderKurs(z);
  const umrechnung = kurs && geltendeUmrechnung(kurs);
  const kurse = a.kurse.flat().reverse();
  const vorgaenge = seite.daten.vorgaenge.filter((v) => v.wertpapier_id === p.wertpapier_id);
  const felder: [string, string | null | false][] = [
    ["ISIN", papier?.isin ?? null],
    ["Bestand", stuecktext(p.stueck, papier?.art)],
    [
      "Kurs",
      kurs &&
        angaben([
          `${kurstext(kurs.kurs, papier?.art)} vom ${formatiereDatum(kurs.tag)}`,
          umrechnung,
        ]),
    ],
    ["Einstand", p.einstand === null ? "Unbekannt" : formatiereBetrag(p.einstand)],
    [
      "Einstand unbekannt für",
      !istNull(p.stueck_ohne_einstand) &&
        p.einstand !== null &&
        stuecktext(p.stueck_ohne_einstand, papier?.art),
    ],
    ["Schnitt je Stück", a.schnitt && kurstext(a.schnitt, papier?.art)],
    ["Gewinn in Prozent", a.gewinn_prozent && gewinnprozent(a.gewinn_prozent)],
    [
      "Ertrag",
      a.ertrag_kurswert &&
        `${prozenttext(a.ertrag_kurswert.angekommen)} des Kurswerts in 12 Monaten, nach Gebühr und Steuer`,
    ],
  ];
  return (
    <div className="fm-einzelheiten">
      <dl className="fm-angaben">
        {felder.map(
          ([titel, wert]) =>
            wert && (
              <div key={titel}>
                <dt>{titel}</dt>
                <dd>{wert}</dd>
              </div>
            ),
        )}
      </dl>
      {kurs && kurshinweise(kurs).map((h) => <p key={h}>{h}</p>)}
      {umrechnung && <p>{KANN_ABWEICHEN}</p>}
      {p.kurs_vor_teilung !== null && (
        <p>
          Der letzte Kurs ist von vor der Teilung am {formatiereDatum(p.kurs_vor_teilung)}. Trage
          einen neuen ein.
        </p>
      )}
      <details className="fm-aufklapper">
        <summary>Wann gekauft</summary>
        <Postenliste posten={p.posten} art={papier?.art} />
      </details>
      <details className="fm-aufklapper">
        <summary>Vorgänge dieses Wertpapiers ({zahl(vorgaenge.length)})</summary>
        <Vorgangsliste vorgaenge={vorgaenge} paket={VORGAENGE_JE_PAPIER} seite={seite} />
      </details>
      {kurse.length > 0 && (
        <details className="fm-aufklapper">
          <summary>Kurse der 12 Monate ({zahl(kurse.length)})</summary>
          <p>Frühere Kurse sind um Teilungen bereinigt.</p>
          <div className="fm-kurstabelle" role="region" aria-label="Kurse" tabIndex={0}>
            <table className="kern-table kern-table--small">
              <caption className="kern-sr-only">Kurse von {z.name}</caption>
              <thead className="kern-table__head">
                <tr className="kern-table__row">
                  <th scope="col" className="kern-table__header">
                    Tag
                  </th>
                  <th scope="col" className="kern-table__header">
                    Kurs
                  </th>
                </tr>
              </thead>
              <tbody className="kern-table__body">
                {kurse.map((k) => (
                  <tr key={k.tag} className="kern-table__row">
                    <th scope="row" className="kern-table__header">
                      {formatiereDatum(k.tag)}
                    </th>
                    <td className="kern-table__cell">{kurstext(k.kurs, papier?.art)}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </details>
      )}
      {papier && (
        <div className="fm-aktionen">
          <Dialogknopf text="Kurs eintragen" titel={`Kurs: ${z.name}`} klein>
            {(schliessen) => <KursFormular papier={papier} fertig={seite.mitSchluss(schliessen)} />}
          </Dialogknopf>
        </div>
      )}
    </div>
  );
}

// --- Tabelle ------------------------------------------------------------------------------------

function Tabellenzeile({
  z,
  breite,
  auswertung,
  seite,
}: {
  z: Zeile;
  /** Länge des Balkens in Prozent, bezogen auf den größten Anteil. */
  breite: number;
  auswertung: Auswertung;
  seite: Seite;
}) {
  const [offen, setOffen] = useState(false);
  const { p, a, papier } = z;
  const kurs = geltenderKurs(z);
  const kennung = `d-einzelheiten-${p.wertpapier_id}`;
  const farbe = gewinnfarbe(p.gewinn) ?? "";
  return (
    <Fragment>
      <tr className="kern-table__row" data-offen={offen}>
        <th scope="row" className="kern-table__header">
          <button
            type="button"
            className="fm-textknopf fm-umbruch"
            aria-expanded={offen}
            aria-controls={kennung}
            onClick={() => setOffen(!offen)}
          >
            {z.name}
          </button>
          <span className="fm-zeichen">
            {papier && <span>{WERTPAPIERART[papier.art]}</span>}
            {kurzzeichen(p, papier).map((text) => (
              <span key={text} className="fm-etikett">
                {text}
              </span>
            ))}
          </span>
        </th>
        <td className="kern-table__cell fm-nur-breit">
          {papier?.art === "anleihe" ? stuecktext(p.stueck, "anleihe") : formatiereZahl(p.stueck)}
        </td>
        <td className="kern-table__cell fm-nur-breit">
          {kurs ? kurstext(kurs.kurs, papier?.art) : STRICH}
        </td>
        <td className="kern-table__cell fm-nur-breit">
          <Kurslinie kurse={a.kurse} art={papier?.art} auswertung={auswertung} />
        </td>
        <td className="kern-table__cell fm-fett" data-feld="kurswert">
          {p.kurswert === null ? STRICH : formatiereBetrag(p.kurswert)}
        </td>
        <td className="kern-table__cell" data-feld="anteil" data-spalte="Anteil">
          {a.anteil ? (
            <span className="fm-anteil">
              <span className="fm-anteil__bahn" aria-hidden="true">
                <span style={{ width: `${breite}%` }} />
              </span>
              <span>{prozenttext(a.anteil)}</span>
            </span>
          ) : (
            STRICH
          )}
        </td>
        <td className={`kern-table__cell fm-fett ${farbe}`} data-spalte="Gewinn">
          {p.gewinn === null ? STRICH : gewinnbetrag(p.gewinn)}
        </td>
        <td className={`kern-table__cell fm-nur-breit ${farbe}`}>
          {a.gewinn_prozent ? gewinnprozent(a.gewinn_prozent) : STRICH}
        </td>
        <td className="kern-table__cell" data-spalte="Ausschüttungen">
          {formatiereBetrag(a.ausschuettungen.angekommen)}
        </td>
      </tr>
      <tr id={kennung} hidden={!offen} className="fm-auswertung__mehr">
        {offen && (
          <td colSpan={9}>
            <Einzelheiten z={z} seite={seite} />
          </td>
        )}
      </tr>
    </Fragment>
  );
}

function Summenzeile({ text, summe }: { text: string; summe: Summe | null }) {
  const feld = (wert: string | null | undefined) => (summe === null ? "…" : (wert ?? STRICH));
  const farbe = gewinnfarbe(summe?.gewinn) ?? "";
  return (
    <tfoot>
      <tr className="kern-table__row">
        <th scope="row" className="kern-table__header">
          {text}
        </th>
        <td className="kern-table__cell fm-nur-breit" />
        <td className="kern-table__cell fm-nur-breit" />
        <td className="kern-table__cell fm-nur-breit" />
        <td className="kern-table__cell" data-feld="kurswert">
          {feld(summe?.kurswert && formatiereBetrag(summe.kurswert))}
        </td>
        <td className="kern-table__cell" data-feld="anteil" data-spalte="Anteil">
          {feld(summe?.anteil && prozenttext(summe.anteil))}
        </td>
        <td className={`kern-table__cell ${farbe}`} data-spalte="Gewinn">
          {feld(summe?.gewinn && gewinnbetrag(summe.gewinn))}
        </td>
        <td className={`kern-table__cell fm-nur-breit ${farbe}`}>
          {feld(summe?.gewinn_prozent && gewinnprozent(summe.gewinn_prozent))}
        </td>
        <td className="kern-table__cell" data-spalte="Ausschüttungen">
          {feld(summe && formatiereBetrag(summe.ausschuettungen.angekommen))}
        </td>
      </tr>
    </tfoot>
  );
}

/** Summe der gezeigten Zeilen vom Server; ohne Filter steht sie schon in der Auswertung. */
function useSumme(auswertung: Auswertung, depotId: string, gezeigt: string[]) {
  const alle = gezeigt.length === auswertung.zeilen.length;
  const auswahl = [...gezeigt].sort().join();
  const [stand, setStand] = useState<{
    auswahl: string;
    auswertung: Auswertung;
    summe: Summe | null;
    fehler: string | null;
  } | null>(null);
  useEffect(() => {
    if (alle || auswahl === "") return;
    let gilt = true;
    const uhr = setTimeout(() => {
      void api
        .POST("/api/depot/depots/{depot_id}/auswertung/summe", {
          params: { path: { depot_id: depotId }, query: { stichtag: auswertung.stichtag } },
          body: { wertpapiere: auswahl.split(",") },
        })
        .then(({ data, error }) => {
          if (!gilt) return;
          const fehler = data ? null : fehlertext(error);
          setStand({ auswahl, auswertung, summe: data ?? null, fehler });
        });
    }, 200);
    return () => {
      gilt = false;
      clearTimeout(uhr);
    };
  }, [alle, auswahl, auswertung, depotId]);
  if (alle) return { summe: auswertung.summe, fehler: null };
  // Eine Summe zu einer früheren Auswahl wäre falsch; bis zur Antwort steht keine da.
  return stand?.auswahl === auswahl && stand.auswertung === auswertung
    ? stand
    : { summe: null, fehler: null };
}

/** Alle Zeilen, die zum Filter passen, in der gezeigten Reihenfolge. */
function speichere(zeilen: Zeile[], stichtag: string) {
  const n = (wert: string | null | undefined): Zelle => (wert == null ? null : { zahl: wert });
  speichereCsv(
    [
      [
        "Wertpapier",
        "ISIN",
        "Art",
        "Stück",
        "Kurs",
        "Kurs vom",
        "Kurswert",
        "Anteil in %",
        "Einstand",
        "Gewinn",
        "Gewinn in %",
        "Ausschüttungen 12 Monate",
      ],
      ...zeilen.map((z): Zelle[] => {
        const kurs = geltenderKurs(z);
        return [
          z.name,
          z.papier?.isin ?? null,
          z.papier ? WERTPAPIERART[z.papier.art] : null,
          n(z.p.stueck),
          n(kurs?.kurs),
          kurs && formatiereDatum(kurs.tag),
          n(z.p.kurswert),
          n(z.a.anteil?.genau),
          n(z.p.einstand),
          n(z.p.gewinn),
          n(z.a.gewinn_prozent?.genau),
          n(z.a.ausschuettungen.angekommen),
        ];
      }),
    ],
    `depot-${stichtag}.csv`,
  );
}

function Wertpapiertabelle({ auswertung, seite }: { auswertung: Auswertung; seite: Seite }) {
  const { daten, papiere } = seite;
  const [suche, setSuche] = useState("");
  const [art, setArt] = useState<Wertpapierart | null>(null);
  const [alleZeigen, setAlleZeigen] = useState(false);
  const sortierung = useSortierung(SPALTEN, "kurswert");

  const ausgewertet = new Map(auswertung.zeilen.map((a) => [a.wertpapier_id, a]));
  const alle = daten.positionen.flatMap((p): Zeile[] => {
    const [a, papier] = [ausgewertet.get(p.wertpapier_id), papiere.get(p.wertpapier_id)];
    return a ? [{ p, a, papier, name: papiername(papier) }] : [];
  });
  const arten = (Object.keys(WERTPAPIERART) as Wertpapierart[]).filter((wert) =>
    alle.some((z) => z.papier?.art === wert),
  );
  // Nach einem anderen Stichtag kann die gewählte Art fehlen; dann gilt der Filter nicht.
  const gewaehlt = art !== null && arten.includes(art) ? art : null;
  const wort = klein(suche.trim());
  const passend = alle.filter(
    (z) =>
      (gewaehlt === null || z.papier?.art === gewaehlt) &&
      (klein(z.name).includes(wort) || klein(z.papier?.isin ?? "").includes(wort)),
  );
  const zeilen = sortiere(passend, sortierung.spalte, sortierung.absteigend, (z) => z.name);
  const gezeigt = alleZeigen ? zeilen : zeilen.slice(0, ERSTE);
  const { summe, fehler } = useSumme(
    auswertung,
    daten.id,
    zeilen.map((z) => z.p.wertpapier_id),
  );
  const groesster = Math.max(...alle.map((z) => Number(z.a.anteil?.genau ?? 0)));
  const breite = (z: Zeile) =>
    groesster > 0 ? (Number(z.a.anteil?.genau ?? 0) / groesster) * 100 : 0;

  return (
    <>
      <div className="fm-tabellenkopf">
        <Textfeld
          id="d-suche"
          label="Name oder ISIN suchen"
          type="search"
          filter
          wert={suche}
          setWert={setSuche}
        />
        {arten.length > 1 && (
          <div className="fm-neben fm-neben--eng" role="group" aria-label="Art">
            {[null, ...arten].map((wert) => (
              <button
                key={wert ?? "alle"}
                type="button"
                className="fm-filter"
                aria-pressed={wert === gewaehlt}
                onClick={() => setArt(wert)}
              >
                {wert === null ? "Alle" : WERTPAPIERART[wert]}
              </button>
            ))}
          </div>
        )}
        <Knopf
          art="secondary"
          gesperrt={zeilen.length === 0}
          onClick={() => speichere(zeilen, daten.stichtag)}
        >
          Als CSV speichern
        </Knopf>
      </div>
      <p className="fm-klein fm-leise" role="status">
        {zeilen.length === 0
          ? "Kein Wertpapier passt dazu."
          : `${zahl(zeilen.length)} von ${zahl(alle.length)} ${alle.length === 1 ? "Wertpapier" : "Wertpapieren"}. Ausschüttungen: 12 Monate, nach Gebühr und Steuer.`}
      </p>
      {fehler && <Meldung art="danger">{fehler}</Meldung>}
      {zeilen.length > 0 && (
        <div className="fm-auswertung">
          <Sortierwahl id="d-sortieren" spalten={SPALTEN} sortierung={sortierung} />
          <table className="kern-table">
            <caption className="kern-sr-only">Wertpapiere im Depot</caption>
            <thead className="kern-table__head">
              <tr className="kern-table__row">
                {[NAME, ...VOR_DER_LINIE].map((s) => (
                  <Kopfzelle key={s.name} spalte={s} sortierung={sortierung} />
                ))}
                <th scope="col" className="kern-table__header">
                  12 Monate
                </th>
                {NACH_DER_LINIE.map((s) => (
                  <Kopfzelle key={s.name} spalte={s} sortierung={sortierung} />
                ))}
              </tr>
            </thead>
            <tbody className="kern-table__body">
              {gezeigt.map((z) => (
                <Tabellenzeile
                  key={z.p.wertpapier_id}
                  z={z}
                  breite={breite(z)}
                  auswertung={auswertung}
                  seite={seite}
                />
              ))}
            </tbody>
            <Summenzeile
              text={
                zeilen.length === alle.length ? "Summe" : `Summe, ${wertpapiere(zeilen.length)}`
              }
              summe={summe}
            />
          </table>
        </div>
      )}
      {zeilen.length > ERSTE && (
        <div>
          <Knopf art="secondary" onClick={() => setAlleZeigen(!alleZeigen)}>
            {alleZeigen
              ? `Nur die ersten ${ERSTE} zeigen`
              : `Die übrigen ${zahl(zeilen.length - ERSTE)} zeigen`}
          </Knopf>
        </div>
      )}
    </>
  );
}

export function Bestand({ auswertung, seite }: { auswertung: Auswertung; seite: Seite }) {
  const { daten } = seite;
  return (
    <>
      <Kennzahlen auswertung={auswertung} seite={seite} />
      <section aria-labelledby="d-bestand" className="kern-stack fm-dicht">
        <div className="fm-neben fm-zwischen">
          <h2 className="kern-heading-medium" id="d-bestand">
            Wertpapiere
          </h2>
          <a className="kern-link" href="#/depot/kursabruf">
            Kursabruf
          </a>
        </div>
        {daten.positionen.length === 0 ? (
          <p className="kern-body">
            Kein Bestand an diesem Tag. Erfasse zuerst einen Kauf oder eine Einbuchung.
          </p>
        ) : (
          <Wertpapiertabelle auswertung={auswertung} seite={seite} />
        )}
        {auswertung.aeltere_kurse_fehlen && (
          <p className="fm-klein fm-leise">
            Vielen Wertpapieren fehlen ältere Kurse. Unter{" "}
            <a className="kern-link" href="#/depot/kursabruf">
              Kursabruf
            </a>{" "}
            kannst du sie nachladen.
          </p>
        )}
      </section>
    </>
  );
}
