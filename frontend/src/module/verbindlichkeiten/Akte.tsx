// SPDX-License-Identifier: AGPL-3.0-or-later
// Eine Akte zum Stichtag: Restschuld, Status, Fristen, Verjährung, Bestandteile, Ereignisse,
// Dokumente und Rechenweg. Alles wird bei jeder Abfrage neu berechnet (Fachkonzept E-21).
// Die Seite bietet nur an, was die eigene Stufe erlaubt (Fachkonzept 11.1, Rechte; E-54): Mit
// „lesen“ nur Ansehen und Schreiben als Entwurf, mit „bearbeiten“ auch Erfassen und Entfernen;
// freigeben, übertragen, löschen und als irrtümlich schließen nur der Eigentümer.
// Schriftverkehr wirkt auf nichts (E-57); er steht mit seinem Text in der Chronik der Akte, nicht
// in der Tabelle der Ereignisse. Für Belege bleibt er in der Liste der Ereignisse.
// Umfang und Betrag eines Bestreitens sind Angaben am Merkmal, keine Rechengröße; eine ruhende
// Akte rechnet weiter, Fristen und Verjährung laufen (E-57). Ebenso ändern Angebot und
// Vereinbarung eines Vergleichs weder Restschuld noch Status (E-58). Ein Erlass dagegen wirkt wie
// eine Zahlung ohne Neubeginn der Verjährung; ist der Vergleichsbetrag bezahlt, schlägt die Seite
// vor, den Rest zu erlassen, und bucht ihn erst auf ausdrückliche Erfassung (E-58).
// Eine mit Stand übernommene Akte zeigt, was ihr fehlt; eine nicht aufgeteilte Nebenforderung
// lässt sich hier aufteilen (E-65). Die Ereignisse der Übernahme mit Stand bleiben; sie lassen
// sich nicht löschen. Festschreibungen stehen mit ihren Buchungen an der Akte; festschreiben
// lässt sich ab „bearbeiten“, eine mit Stand übernommene Akte erst, wenn sie vollständig ist.
import { useCallback, useEffect, useState } from "react";

import { api, fehlertext, type Schemas } from "../../kern/api/client";
import { formatiereDatum, heute } from "../../kern/datum";
import { formatiereBetrag } from "../../kern/geld";
import { Meldung } from "../../kern/Meldung";
import { AkteIrrtuemlich } from "./AkteIrrtuemlich";
import { Ampel, restTage } from "./Ampel";
import { AkteLoeschen } from "./AkteLoeschen";
import { Aktentexte } from "./Aktentexte";
import { VertreterUndAktenzeichen } from "./Aktenzeichen";
import { Dokumente } from "./Dokumente";
import { ErlassVorschlag } from "./Erlass";
import { Festschreibungen } from "./Festschreibungen";
import { Aufteilung, FehlendeAngaben } from "./StandUebernommen";
import { Freigaben, FremdeAkte } from "./Freigaben";
import { OeffentlichRechtlich } from "./OeffentlichRechtlich";
import { BestandteilFormular, EreignisFormular, ZahlungFormular } from "./formulare";
import {
  AUFGABE,
  BESTANDTEILART,
  BESTREITENSUMFANG,
  EREIGNISTYP,
  ERLASSUMFANG,
  FEHLEND,
  FRISTART,
  MERKMAL,
  STATUS,
  VERGLEICHSPARTEI,
  ZINSREGELTYP,
} from "./texte";
import { Titel, titelText } from "./Titel";
import { Wiedervorlagen } from "./Wiedervorlagen";

type Detail = Schemas["AkteDetail"];

/**
 * Angaben zur Eintragungsanordnung, zum Vertreterwechsel, zum Vergleich, zum Erlass oder der
 * Titel, auf den das Ereignis verweist, in einer Zeile (Fachkonzept Kap. 4.5, E-58, E-59); sonst
 * leer.
 */
function angabenText(
  e: Schemas["EreignisAusgabe"],
  titel: Schemas["TitelAusgabe"][],
  bestandteile: Schemas["BestandteilAusgabe"][],
): string {
  if (e.titel_id) {
    const genannt = titel.find((t) => t.id === e.titel_id);
    return genannt ? titelText(genannt) : "";
  }
  if (e.typ === "forderung_bestritten") {
    return bestreitenText(e.umfang, e.bestritten_betrag);
  }
  if (e.typ === "vergleich_angeboten") {
    return angebotText(e.von, e.gueltig_bis);
  }
  if (e.typ === "vergleich_vereinbart") {
    return vereinbarungText(e.zahlbar_bis, e.rate);
  }
  if (e.typ === "erlass") {
    return erlassText(e.umfang, e.bestandteile, bestandteile);
  }
  if (e.typ === "nebenforderung_aufgeteilt") {
    return e.bestandteile.join(", ");
  }
  if (e.typ === "vertreterwechsel") {
    return e.vertreter ? e.vertreter.name : "kein Vertreter";
  }
  if (e.typ !== "eintragungsanordnung") return "";
  return [
    e.bekanntgabe_am ? `Bekanntgabe ${formatiereDatum(e.bekanntgabe_am)}` : null,
    e.dr_aktenzeichen,
    e.gerichtsvollzieher,
  ]
    .filter(Boolean)
    .join(" · ");
}

/** Umfang und bestrittener Betrag in Worten, etwa „teilweise bestritten: 250,00 €“ (E-57). */
function bestreitenText(
  umfang: Schemas["EreignisAusgabe"]["umfang"],
  betrag: string | null,
): string {
  if (umfang !== "ganz" && umfang !== "teilweise") return "";
  return BESTREITENSUMFANG[umfang] + (betrag ? `: ${formatiereBetrag(betrag)}` : "");
}

// Angaben zum Erlass (E-58, P-27).
/** Umfang und gewählte Bestandteile, etwa „ein Betrag, nur auf: Vorgerichtliche Kosten“. */
function erlassText(
  umfang: Schemas["EreignisAusgabe"]["umfang"],
  gewaehlt: string[],
  bestandteile: Schemas["BestandteilAusgabe"][],
): string {
  if (umfang !== "rest" && umfang !== "betrag") return "";
  const namen = gewaehlt.map((kennung) => {
    const b = bestandteile.find((x) => x.kennung === kennung);
    return b ? BESTANDTEILART[b.art] : kennung;
  });
  return ERLASSUMFANG[umfang] + (namen.length > 0 ? `, nur auf: ${namen.join(", ")}` : "");
}

// Angaben zum Vergleich (E-58).
/** Wer den Vergleich anbietet und bis wann, etwa „vom Schuldner, gültig bis 31.01.2026“. */
function angebotText(von: Schemas["Vergleichspartei"] | null, gueltigBis: string | null): string {
  return [
    von ? `vom ${VERGLEICHSPARTEI[von]}` : null,
    gueltigBis ? `gültig bis ${formatiereDatum(gueltigBis)}` : null,
  ]
    .filter(Boolean)
    .join(", ");
}

/** Frist und Rate eines vereinbarten Vergleichs, etwa „zahlbar bis 31.12.2026, Rate 25,00 €“. */
function vereinbarungText(zahlbarBis: string | null, rate: string | null): string {
  return [
    zahlbarBis ? `zahlbar bis ${formatiereDatum(zahlbarBis)}` : null,
    rate ? `Rate ${formatiereBetrag(rate)}` : null,
  ]
    .filter(Boolean)
    .join(", ");
}

/**
 * Angaben, die die Oberfläche am Merkmal zeigt: Umfang, Betrag und Beginn des Bestreitens
 * (E-57), Angebot oder Vereinbarung eines Vergleichs (E-58); sonst keine.
 */
function merkmalsangaben(m: Schemas["Merkmal"], s: Schemas["StatusAusgabe"]): string[] {
  if (m === "bestritten" && s.bestreiten) {
    return [
      bestreitenText(s.bestreiten.umfang, s.bestreiten.betrag),
      `seit ${formatiereDatum(s.bestreiten.seit)}`,
    ];
  }
  if (m === "vergleich_offen" && s.vergleichsangebot) {
    const a = s.vergleichsangebot;
    return [
      formatiereBetrag(a.betrag),
      angebotText(a.von, a.gueltig_bis),
      `seit ${formatiereDatum(a.seit)}`,
    ];
  }
  if (m === "vergleich_vereinbart" && s.vergleich) {
    const v = s.vergleich;
    return [
      formatiereBetrag(v.betrag),
      vereinbarungText(v.zahlbar_bis, v.rate),
      `seit ${formatiereDatum(v.seit)}`,
    ];
  }
  return [];
}

/** Merkmale in Worten, mit ihren Angaben in Klammern (Kap. 6, E-57, E-58). */
/**
 * Warum die Akte noch nicht festgeschrieben werden kann (E-65), sonst null. Die Schnittstelle
 * prüft dasselbe; hier steht der Grund, bevor jemand es versucht.
 */
export function festschreibungSperre(
  akte: Schemas["AkteDetail"],
  geltend: Schemas["BestandteilAusgabe"][],
): string | null {
  // Vorschlag, noch nicht freigegeben.
  if (akte.status?.merkmale.includes("stand_uebernommen")) {
    return (
      "Diese Akte wurde mit ihrem Stand übernommen. Festschreiben kannst du sie, sobald sie als" +
      " vollständig markiert ist."
    );
  }
  if (geltend.some((t) => t.art === "nebenforderung_unaufgeteilt")) {
    return "Teile zuerst die Nebenforderung auf. Danach kannst du die Akte festschreiben.";
  }
  return null;
}

function merkmaleText(s: Schemas["StatusAusgabe"]): string {
  return s.merkmale
    .map((m) => {
      const angaben = merkmalsangaben(m, s).filter(Boolean);
      return angaben.length > 0 ? `${MERKMAL[m]} (${angaben.join(", ")})` : MERKMAL[m];
    })
    .join(", ");
}

function Zeile({ name, wert }: { name: string; wert: string }) {
  return (
    <div className="kern-description-list-item">
      <dt className="kern-description-list-item__key">{name}</dt>
      <dd className="kern-description-list-item__value">{wert}</dd>
    </div>
  );
}

/** Zinsregel in Worten mit Satz und Zeitraum; der Typ nennt die Norm (texte.ts). */
function zinsregelText(r: Schemas["ZinsregelSchema"]): string {
  const satz = r.typ === "fest" ? r.satz : r.typ === "basiszins_plus" ? r.aufschlag : null;
  const einheit = r.typ === "fest" ? "%" : "Prozentpunkte";
  return [
    ZINSREGELTYP[r.typ] + (satz ? `: ${satz.replace(".", ",")} ${einheit}` : ""),
    r.ab ? `ab ${formatiereDatum(r.ab)}` : null,
    r.bis ? `bis ${formatiereDatum(r.bis)}` : null,
  ]
    .filter(Boolean)
    .join(" ");
}

/** Bestandteile als Tabelle; die Kennung steht nur klein darunter, wenn sie mehr sagt als die Art. */
/** Art wie in der Tabelle der Bestandteile; die Kennung klein darunter, wenn sie abweicht. */
function Bezeichnung({ art, kennung, zusatz }: { art: string; kennung: string; zusatz?: string }) {
  return (
    <>
      {zusatz ? `${art}: ${zusatz}` : art}
      {kennung !== "" && (
        <>
          <br />
          <span className="kern-body kern-body--small">{kennung}</span>
        </>
      )}
    </>
  );
}

/**
 * Gegenstand einer Verjährungszeile wie in der Tabelle der Bestandteile.
 *
 * Das Backend setzt den Gegenstand aus der Kennung des Bestandteils und einem Zusatz zusammen,
 * etwa „hauptforderung: Zinsen 2024“. Angezeigt wird die Art des Bestandteils mit dem Zusatz.
 */
function gegenstandAnzeige(
  v: Pick<Schemas["VerjaehrungAusgabe"], "gegenstand" | "bestandteil">,
  bestandteile: Pick<Schemas["BestandteilAusgabe"], "kennung" | "art">[],
): { art: string; kennung: string; zusatz?: string } {
  const t = bestandteile.find((b) => b.kennung === v.bestandteil);
  if (!t) {
    return { art: v.gegenstand, kennung: "" };
  }
  const praefix = `${t.kennung}: `;
  const zusatz = v.gegenstand.startsWith(praefix) ? v.gegenstand.slice(praefix.length) : "";
  return {
    art: BESTANDTEILART[t.art],
    kennung: t.kennung !== t.art ? t.kennung : "",
    ...(zusatz ? { zusatz } : {}),
  };
}

function VerjaehrungTabelle({
  eintraege,
  bestandteile,
  beschriftung,
  gleich = new Set<string>(),
}: {
  eintraege: Schemas["VerjaehrungAusgabe"][];
  bestandteile: Schemas["BestandteilAusgabe"][];
  beschriftung: string;
  /** Gegenstände, deren Ende mit und ohne den behaupteten Titel dasselbe ist. */
  gleich?: Set<string>;
}) {
  return (
    <div className="kern-table-responsive">
      <table className="kern-table">
        <caption className="kern-sr-only">{beschriftung}</caption>
        <thead className="kern-table__header">
          <tr>
            <th scope="col">Ampel</th>
            <th scope="col">Gegenstand</th>
            <th scope="col">Ende</th>
            <th scope="col">Norm</th>
            <th scope="col">Hinweise</th>
          </tr>
        </thead>
        <tbody className="kern-table__body">
          {eintraege.map((v) => (
            <tr key={v.gegenstand}>
              <td className="kern-table__cell">{v.ampel ? <Ampel ampel={v.ampel} /> : "–"}</td>
              <th scope="row" className="kern-table__cell">
                <Bezeichnung {...gegenstandAnzeige(v, bestandteile)} />
              </th>
              <td className="kern-table__cell">
                {v.ende
                  ? formatiereDatum(v.ende) +
                    (v.tage_bis !== null ? `, ${restTage(v.tage_bis)}` : "")
                  : v.fehlt
                    ? FEHLEND[v.fehlt]
                    : "offen"}
                {gleich.has(v.gegenstand) && (
                  <>
                    <br />
                    <span className="kern-body kern-body--small">mit und ohne Titel gleich</span>
                  </>
                )}
              </td>
              <td className="kern-table__cell">{v.norm}</td>
              <td className="kern-table__cell">{v.hinweise.join(" ") || "–"}</td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}

/** Gegenstände mit demselben, bestimmten Ende in beiden Varianten. */
export function gleichesEnde(
  mit: Schemas["VerjaehrungAusgabe"][],
  ohne: Schemas["VerjaehrungAusgabe"][],
): Set<string> {
  const ende = new Map(ohne.map((v) => [v.gegenstand, v.ende]));
  return new Set(
    mit.filter((v) => v.ende !== null && ende.get(v.gegenstand) === v.ende).map((v) => v.gegenstand),
  );
}

/**
 * Verjährung bei einem Titel, den der Gläubiger nur behauptet: beide Varianten nebeneinander,
 * als ungeklärt markiert, mit dem Vorschlag, eine Kopie des Titels anzufordern. Ein Ende, das
 * mit und ohne den Titel dasselbe ist, steht nur einmal, mit Zusatz (Entscheidung vom
 * 18.12.2026); bleibt ohne den Titel nichts anderes, entfällt diese Variante.
 */
function UngeklaerteVerjaehrung({
  akteId,
  mit,
  ohne,
  bestandteile,
}: {
  akteId: string;
  mit: Schemas["VerjaehrungAusgabe"][];
  ohne: Schemas["VerjaehrungAusgabe"][];
  bestandteile: Schemas["BestandteilAusgabe"][];
}) {
  const gleich = gleichesEnde(mit, ohne);
  const nurOhne = ohne.filter((v) => !gleich.has(v.gegenstand));
  const varianten = [
    {
      id: "verjaehrung-mit-titel",
      titel: "Mit dem behaupteten Titel",
      beschriftung: "Verjährung mit dem behaupteten Titel",
      eintraege: mit,
    },
    ...(nurOhne.length > 0 || ohne.length === 0
      ? [
          {
            id: "verjaehrung-ohne-titel",
            titel: "Ohne den behaupteten Titel",
            beschriftung: "Verjährung ohne den behaupteten Titel",
            eintraege: nurOhne,
          },
        ]
      : []),
  ];
  return (
    <>
      <Meldung art="warning">
        Die Verjährung ist ungeklärt. Mindestens ein Titel ist nur vom Gläubiger behauptet. Deshalb
        stehen hier zwei Varianten: mit dem Titel und so, als gäbe es ihn nicht. Welche gilt, klärt
        erst eine Kopie des Titels. Fordere sie beim Gläubiger an, etwa mit dem Schreiben V-01
        (Anforderung einer Forderungsaufstellung), und bitte darin ausdrücklich um eine Kopie des
        Titels. Bis dahin zählt bei der Warnung vor einem Ratenangebot schon das frühere Ende.{" "}
        <a className="kern-link" href={`#/akten/${akteId}/schreiben`}>
          Schreiben entwerfen
        </a>
      </Meldung>
      {varianten.map((v) => (
        <div key={v.id} className="kern-stack">
          <h3 className="kern-heading-small" id={v.id}>
            {v.titel}{" "}
            <span className="kern-badge kern-badge--warning">
              <span className="kern-label">ungeklärt</span>
            </span>
          </h3>
          {v.eintraege.length > 0 ? (
            <VerjaehrungTabelle
              eintraege={v.eintraege}
              bestandteile={bestandteile}
              beschriftung={v.beschriftung}
              gleich={gleich}
            />
          ) : (
            <p className="kern-body">Keine Verjährung berechnet.</p>
          )}
        </div>
      ))}
    </>
  );
}

/** Ereignisse der Übernahme mit Stand: Sie bleiben und lassen sich nicht löschen (E-65). */
const UEBERNAHME_EREIGNISSE: ReadonlySet<Schemas["Ereignistyp"]> = new Set([
  "stand_uebernommen",
  "als_vollstaendig_markiert",
  "erledigt_uebernommen",
  "nebenforderung_aufgeteilt",
] as const);

/** Ein Betrag als Text ist null, etwa „0.00“. */
function istNull(betrag: string): boolean {
  return /^-?0*(\.0*)?$/.test(betrag);
}

function Bestandteile({
  akteId,
  bestandteile,
  bearbeiten,
  fertig,
}: {
  akteId: string;
  bestandteile: Schemas["BestandteilAusgabe"][];
  bearbeiten: boolean;
  fertig: () => void;
}) {
  const aufzuteilen = bestandteile.filter(
    (t) => t.art === "nebenforderung_unaufgeteilt" && !t.aufgeteilt_am,
  );
  return (
    <>
      <div className="kern-table-responsive">
        <table className="kern-table">
          <caption className="kern-sr-only">Bestandteile der Akte</caption>
          <thead className="kern-table__header">
            <tr>
              <th scope="col">Bezeichnung</th>
              <th scope="col" className="kern-table__header--numeric">
                Betrag
              </th>
              <th scope="col">Entstanden am</th>
              <th scope="col">Fällig am</th>
              <th scope="col">Zinsen</th>
            </tr>
          </thead>
          <tbody className="kern-table__body">
            {bestandteile.map((t) => (
              <tr key={t.kennung}>
                <th scope="row" className="kern-table__cell">
                  <Bezeichnung
                    art={BESTANDTEILART[t.art]}
                    kennung={t.kennung !== t.art ? t.kennung : ""}
                    {...(t.aufgeteilt_am
                      ? { zusatz: `aufgeteilt am ${formatiereDatum(t.aufgeteilt_am)}` }
                      : {})}
                  />
                </th>
                <td className="kern-table__cell kern-table__cell--numeric">
                  {formatiereBetrag(t.betrag)}
                </td>
                <td className="kern-table__cell">{formatiereDatum(t.entstanden_am)}</td>
                <td className="kern-table__cell">{formatiereDatum(t.faellig_am)}</td>
                <td className="kern-table__cell">
                  {t.zinsregeln.length === 0
                    ? "–"
                    : t.zinsregeln.map((r, i) => (
                        <span key={i} className="fm-zeile">
                          {zinsregelText(r)}
                        </span>
                      ))}
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      {bearbeiten &&
        aufzuteilen.map((t) => (
          <Aufteilung key={t.kennung} akteId={akteId} nebenforderung={t} fertig={fertig} />
        ))}
    </>
  );
}

export function Akte({ id }: { id: string }) {
  const [stichtag, setStichtag] = useState(heute());
  const [akte, setAkte] = useState<Detail | null>(null);
  const [fehler, setFehler] = useState<string | null>(null);

  const lade = useCallback(() => {
    void api
      .GET("/api/verbindlichkeiten/akten/{akte_id}", {
        params: { path: { akte_id: id }, query: { stichtag } },
      })
      .then(({ data, error }) => {
        if (error) {
          setFehler(fehlertext(error));
        } else {
          setFehler(null);
          setAkte(data);
        }
      });
  }, [id, stichtag]);
  useEffect(lade, [lade]);

  async function storniere(ereignisId: string) {
    const { error } = await api.POST(
      "/api/verbindlichkeiten/akten/{akte_id}/zahlungen/{ereignis_id}/storno",
      { params: { path: { akte_id: id, ereignis_id: ereignisId } } },
    );
    if (error) {
      setFehler(fehlertext(error));
    }
    lade();
  }

  async function loesche(ereignisId: string) {
    const { error } = await api.DELETE(
      "/api/verbindlichkeiten/akten/{akte_id}/ereignisse/{ereignis_id}",
      { params: { path: { akte_id: id, ereignis_id: ereignisId } } },
    );
    if (error) {
      setFehler(fehlertext(error));
    }
    lade();
  }

  if (akte === null) {
    return fehler ? <Meldung art="danger">{fehler}</Meldung> : <p className="kern-body">Lädt …</p>;
  }
  const b = akte.berechnung;
  const s = akte.status;
  // Als irrtümlich angelegt geschlossen: nimmt nichts mehr an (E-46).
  const gesperrt = akte.irrtuemlich.geschlossen;
  const eigentuemer = akte.stufe === "eigentuemer";
  const bearbeitbar = !gesperrt && akte.stufe !== "lesen";
  const wirksam = akte.ereignisse.filter((e) => e.typ !== "schriftverkehr");
  const schriftverkehr = akte.ereignisse.length - wirksam.length;
  // Aufgeteilte Nebenforderungen stehen nur noch in der Tabelle der Bestandteile.
  const geltend = akte.bestandteile.filter((t) => !t.aufgeteilt_am);

  return (
    <article className="kern-stack">
      <hgroup className="kern-hgroup">
        <h1 className="kern-heading-large">{akte.glaeubiger_name}</h1>
        <p className="kern-subline">
          Aktenzeichen{" "}
          {akte.aktenzeichen.find((z) => z.stelle === "glaeubiger")?.aktenzeichen ?? "–"}
          {` · eröffnet am ${formatiereDatum(akte.eroeffnet_am)}`}
          {akte.verbraucherdarlehen ? " · Verbraucherdarlehen" : ""}
          {akte.oeffentlich_rechtlich ? " · öffentlich-rechtlich" : ""}
        </p>
      </hgroup>
      <p className="kern-body">
        <a className="kern-link" href={`#/glaeubiger/${akte.glaeubiger_id}`}>
          Angaben zum Gläubiger
        </a>
      </p>
      <p className="kern-body">
        <a className="kern-link" href={`#/akten/${id}/schreiben`}>
          Schreiben entwerfen
        </a>{" "}
        (Forderungsaufstellung, Ratenangebot, Quittung, Löschung, Datenkopie, Verjährung)
      </p>
      <p className="kern-body">
        <a className="kern-link" href={`#/akten/${id}/chronik`}>
          Chronik und Schriftverkehr
        </a>{" "}
        (alle Ereignisse nach Datum, Briefe, Anrufe und Vermerke)
      </p>
      <OeffentlichRechtlich
        akteId={id}
        wert={akte.oeffentlich_rechtlich}
        bearbeiten={akte.stufe !== "lesen"}
        fertig={lade}
      />
      {akte.stufe !== "eigentuemer" && <FremdeAkte stufe={akte.stufe} />}
      {fehler && <Meldung art="danger">{fehler}</Meldung>}
      {gesperrt && (
        <Meldung art="info">
          Diese Akte ist als irrtümlich angelegt geschlossen. Alle ihre Buchungen sind storniert und
          bleiben sichtbar; sie nimmt keine Ereignisse, Zahlungen und Bestandteile mehr an.
          Dokumente lassen sich weiter ansehen und löschen.
        </Meldung>
      )}

      <div className="kern-form-input fm-feld-schmal">
        <label className="kern-label" htmlFor="stichtag">
          Stichtag
        </label>
        <input
          id="stichtag"
          type="date"
          className="kern-form-input__input"
          value={stichtag}
          onChange={(e) => e.target.value && setStichtag(e.target.value)}
        />
      </div>

      {akte.hinweise.map((hinweis) => (
        <Meldung art="warning" key={hinweis}>
          {hinweis}
        </Meldung>
      ))}

      <div className="fm-spalten">
        <div className="kern-stack">
          <section aria-labelledby="ueberblick" className="kern-stack">
            <h2 className="kern-heading-medium" id="ueberblick">
              Überblick zum {formatiereDatum(akte.stichtag)}
            </h2>
            <dl className="kern-description-list">
              <Zeile name="Status" wert={s ? STATUS[s.status] : "nicht berechenbar"} />
              {b && (
                <>
                  <Zeile name="Restschuld" wert={formatiereBetrag(b.restschuld)} />
                  <Zeile name="Hauptforderung" wert={formatiereBetrag(b.hauptforderung)} />
                  <Zeile name="Zinsen" wert={formatiereBetrag(b.zinsen)} />
                  <Zeile name="Kosten" wert={formatiereBetrag(b.kosten)} />
                  {b.nebenforderung && !istNull(b.nebenforderung) && (
                    <Zeile
                      name="Nebenforderung, noch nicht aufgeteilt"
                      wert={formatiereBetrag(b.nebenforderung)}
                    />
                  )}
                  <Zeile name="Überzahlung" wert={formatiereBetrag(b.ueberzahlung)} />
                </>
              )}
              {s && s.merkmale.length > 0 && <Zeile name="Merkmale" wert={merkmaleText(s)} />}
            </dl>
            {s?.vergleich?.rest_erlassen && (
              <ErlassVorschlag
                akteId={id}
                stichtag={akte.stichtag}
                bearbeiten={bearbeitbar}
                fertig={lade}
              />
            )}
            {s?.merkmale.includes("ruhend") && (
              <Meldung art="info">
                Die Akte ruht. Fristen und Verjährung laufen weiter, Warnungen bleiben; in Listen
                steht sie am Ende.
              </Meldung>
            )}
            {s?.hinweise.map((h) => (
              <Meldung art="warning" key={h}>
                {h}
              </Meldung>
            ))}
            {s?.warnungen.map((w) => (
              <Meldung art="warning" key={w}>
                {w}
              </Meldung>
            ))}
          </section>

          {akte.fehlende_angaben && (
            <FehlendeAngaben akte={akte} bearbeiten={bearbeitbar} fertig={lade} />
          )}

          <Aktentexte akteId={id} bearbeiten={akte.stufe !== "lesen"} />

          <VertreterUndAktenzeichen akte={akte} fertig={lade} />

          <Titel akte={akte} fertig={lade} />

          {s && s.aufgaben.length > 0 && (
            <section aria-labelledby="aufgaben" className="kern-stack">
              <h2 className="kern-heading-medium" id="aufgaben">
                Nachwirkungs-Aufgaben
              </h2>
              <ul className="kern-list">
                {s.aufgaben.map((a) => (
                  <li key={a.typ}>
                    {AUFGABE[a.typ]} ({a.norm}):{" "}
                    {a.information
                      ? "Information"
                      : a.erledigt_am
                        ? `erledigt am ${formatiereDatum(a.erledigt_am)}`
                        : `offen, fällig ab ${formatiereDatum(a.faellig_ab)}`}
                  </li>
                ))}
              </ul>
            </section>
          )}

          <section aria-labelledby="bestandteile" className="kern-stack">
            <h2 className="kern-heading-medium" id="bestandteile">
              Bestandteile
            </h2>
            {akte.bestandteile.length > 0 && (
              <Bestandteile
                akteId={id}
                bestandteile={akte.bestandteile}
                bearbeiten={bearbeitbar}
                fertig={lade}
              />
            )}
            {bearbeitbar && <BestandteilFormular akteId={id} fertig={lade} />}
          </section>
        </div>
        <div className="kern-stack">
          <section aria-labelledby="ereignisse" className="kern-stack">
            <h2 className="kern-heading-medium" id="ereignisse">
              Ereignisse und Zahlungen
            </h2>
            {schriftverkehr > 0 && (
              <p className="kern-body">
                {schriftverkehr === 1
                  ? "Ein Schriftverkehr steht"
                  : `${schriftverkehr} Einträge Schriftverkehr stehen`}{" "}
                in der{" "}
                <a className="kern-link" href={`#/akten/${id}/chronik`}>
                  Chronik
                </a>
                .
              </p>
            )}
            {wirksam.length > 0 && (
              <div className="kern-table-responsive">
                <table className="kern-table">
                  <thead className="kern-table__header">
                    <tr>
                      <th scope="col">Datum</th>
                      <th scope="col">Ereignis</th>
                      <th scope="col" className="kern-table__header--numeric">
                        Betrag
                      </th>
                      {bearbeitbar && (
                        <th scope="col" className="kern-table__header--action">
                          Korrektur
                        </th>
                      )}
                    </tr>
                  </thead>
                  <tbody className="kern-table__body">
                    {wirksam.map((e) => (
                      <tr key={e.id}>
                        <td className="kern-table__cell">
                          {formatiereDatum(e.datum)}
                          {e.uhrzeit ? `, ${e.uhrzeit} Uhr` : ""}
                        </td>
                        <td className="kern-table__cell">
                          {EREIGNISTYP[e.typ]}
                          {e.storniert ? " (storniert)" : ""}
                          {angabenText(e, akte.titel, akte.bestandteile) && (
                            <>
                              <br />
                              <span className="kern-body kern-body--small">
                                {angabenText(e, akte.titel, akte.bestandteile)}
                              </span>
                            </>
                          )}
                        </td>
                        <td className="kern-table__cell kern-table__cell--numeric">
                          {e.betrag
                            ? formatiereBetrag(e.betrag)
                            : e.rate
                              ? `Rate ${formatiereBetrag(e.rate)}`
                              : "–"}
                        </td>
                        {bearbeitbar && (
                          <td className="kern-table__cell kern-table__cell--action">
                            {e.typ === "zahlung" && !e.storniert && (
                              <button
                                type="button"
                                className="kern-btn kern-btn--tertiary kern-btn--small"
                                onClick={() => void storniere(e.id)}
                              >
                                <span className="kern-label">Stornieren</span>
                              </button>
                            )}
                            {e.typ !== "zahlung" && !UEBERNAHME_EREIGNISSE.has(e.typ) && (
                              <button
                                type="button"
                                className="kern-btn kern-btn--tertiary kern-btn--small"
                                onClick={() => void loesche(e.id)}
                              >
                                <span className="kern-label">Löschen</span>
                              </button>
                            )}
                          </td>
                        )}
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            )}
            {bearbeitbar && (
              <>
                <h3 className="kern-heading-small">Zahlung erfassen</h3>
                <ZahlungFormular akteId={id} fertig={lade} />
                <h3 className="kern-heading-small">Ereignis erfassen</h3>
                <EreignisFormular
                  akteId={id}
                  titel={akte.titel}
                  bestandteile={geltend}
                  fertig={lade}
                />
              </>
            )}
          </section>
        </div>
      </div>

      <section aria-labelledby="fristen" className="kern-stack">
        <h2 className="kern-heading-medium" id="fristen">
          Fristen
        </h2>
        {akte.hinweis_oeffentlich_rechtlich ? (
          <Meldung art="info">{akte.hinweis_oeffentlich_rechtlich}</Meldung>
        ) : akte.fristen && akte.fristen.length > 0 ? (
          <div className="kern-table-responsive">
            <table className="kern-table">
              <thead className="kern-table__header">
                <tr>
                  <th scope="col">Frist</th>
                  <th scope="col">Ende</th>
                  <th scope="col">Art</th>
                  <th scope="col">Norm</th>
                  <th scope="col">Hinweis</th>
                </tr>
              </thead>
              <tbody className="kern-table__body">
                {akte.fristen.map((f) => (
                  <tr key={`${f.name}-${f.ende}`}>
                    <td className="kern-table__cell">{f.name}</td>
                    <td className="kern-table__cell">{formatiereDatum(f.ende)}</td>
                    <td className="kern-table__cell">{FRISTART[f.art]}</td>
                    <td className="kern-table__cell">{f.norm}</td>
                    <td className="kern-table__cell">{f.hinweis ?? "–"}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        ) : (
          <p className="kern-body">Keine Fristen.</p>
        )}
      </section>

      <Wiedervorlagen akteId={id} bearbeiten={bearbeitbar} />

      <section aria-labelledby="verjaehrung" className="kern-stack">
        <h2 className="kern-heading-medium" id="verjaehrung">
          Verjährung
        </h2>
        <Meldung art="info">
          {akte.hinweis_oeffentlich_rechtlich ?? akte.verjaehrung_pflichthinweis}
        </Meldung>
        {akte.verjaehrung_ohne_behauptete_titel ? (
          <UngeklaerteVerjaehrung
            akteId={id}
            mit={akte.verjaehrung ?? []}
            ohne={akte.verjaehrung_ohne_behauptete_titel}
            bestandteile={akte.bestandteile}
          />
        ) : (
          akte.verjaehrung &&
          akte.verjaehrung.length > 0 && (
            <VerjaehrungTabelle
              eintraege={akte.verjaehrung}
              bestandteile={akte.bestandteile}
              beschriftung="Verjährung je Gegenstand"
            />
          )
        )}
      </section>

      <Festschreibungen
        akteId={id}
        bearbeiten={bearbeitbar}
        sperre={festschreibungSperre(akte, geltend)}
        fertig={lade}
      />

      <Dokumente akteId={id} ereignisse={akte.ereignisse} bearbeiten={akte.stufe !== "lesen"} />

      {eigentuemer && (
        <Freigaben
          akteId={id}
          uebertragen={(eigene) => {
            if (eigene === "keine") {
              window.location.hash = "#/akten";
            } else {
              lade();
            }
          }}
        />
      )}

      {!gesperrt && eigentuemer && (
        <AkteLoeschen
          akteId={id}
          glaeubigerName={akte.glaeubiger_name}
          loeschung={akte.loeschung}
        />
      )}
      {!gesperrt && eigentuemer && !akte.loeschung.moeglich && (
        <AkteIrrtuemlich
          akteId={id}
          glaeubigerName={akte.glaeubiger_name}
          irrtuemlich={akte.irrtuemlich}
          fertig={lade}
        />
      )}

      {b && b.abschnitte.length > 0 && (
        <details className="kern-details">
          <summary className="kern-details__header">
            <span className="kern-title">Rechenweg der Zinsen</span>
          </summary>
          <div className="kern-details__body kern-table-responsive">
            <table className="kern-table kern-table--small">
              <thead className="kern-table__header">
                <tr>
                  <th scope="col">Bestandteil</th>
                  <th scope="col">Von</th>
                  <th scope="col">Bis</th>
                  <th scope="col" className="kern-table__header--numeric">
                    Tage
                  </th>
                  <th scope="col" className="kern-table__header--numeric">
                    Basis
                  </th>
                  <th scope="col" className="kern-table__header--numeric">
                    Satz in %
                  </th>
                  <th scope="col" className="kern-table__header--numeric">
                    Zins
                  </th>
                </tr>
              </thead>
              <tbody className="kern-table__body">
                {b.abschnitte.map((a) => (
                  <tr key={`${a.bestandteil}-${a.von}`}>
                    <td className="kern-table__cell">{a.bestandteil}</td>
                    <td className="kern-table__cell">{formatiereDatum(a.von)}</td>
                    <td className="kern-table__cell">{formatiereDatum(a.bis)}</td>
                    <td className="kern-table__cell kern-table__cell--numeric">{a.tage}</td>
                    <td className="kern-table__cell kern-table__cell--numeric">
                      {formatiereBetrag(a.basis)}
                    </td>
                    <td className="kern-table__cell kern-table__cell--numeric">
                      {a.satz.replace(".", ",")}
                    </td>
                    <td className="kern-table__cell kern-table__cell--numeric">
                      {formatiereBetrag(a.zins)}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </details>
      )}
    </article>
  );
}
