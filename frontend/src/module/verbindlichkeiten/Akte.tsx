// SPDX-License-Identifier: AGPL-3.0-or-later
// Eine Akte zum Stichtag: Restschuld, Status, Fristen, Verjährung, Bestandteile, Ereignisse,
// Dokumente und Rechenweg. Alles wird bei jeder Abfrage neu berechnet (Fachkonzept E-21).
// Die Seite bietet nur an, was die eigene Stufe erlaubt (Fachkonzept 11.1, Rechte; E-54): Mit
// „lesen“ nur Ansehen und Schreiben als Entwurf, mit „bearbeiten“ auch Erfassen und Entfernen;
// freigeben, übertragen, löschen und als irrtümlich schließen nur der Eigentümer.
// Schriftverkehr wirkt auf nichts (E-57); er steht mit seinem Text im Verlauf der Akte, zusammen
// mit Ereignissen und Zahlungen (Verlauf.tsx). Für Belege bleibt er in der Liste der Ereignisse.
// Umfang und Betrag eines Bestreitens sind Angaben am Merkmal, keine Rechengröße; eine ruhende
// Akte rechnet weiter, Fristen und Verjährung laufen (E-57). Ebenso ändern Angebot und
// Vereinbarung eines Vergleichs weder Restschuld noch Status (E-58). Ein Erlass dagegen wirkt wie
// eine Zahlung ohne Neubeginn der Verjährung; ist der Vergleichsbetrag bezahlt, schlägt die Seite
// vor, den Rest zu erlassen, und bucht ihn erst auf ausdrückliche Erfassung (E-58).
// Eine mit Stand übernommene Akte zeigt, was ihr fehlt; eine nicht aufgeteilte Nebenforderung
// lässt sich hier aufteilen (E-65). Die Ereignisse der Übernahme mit Stand bleiben; sie lassen
// sich nicht löschen. Festschreibungen stehen mit ihren Buchungen an der Akte; festschreiben
// lässt sich ab „bearbeiten“, eine mit Stand übernommene Akte erst, wenn sie vollständig ist.
// Der Chat (E-66) steht auf breiten Fenstern rechts neben der Akte und bleibt beim Wechsel der
// Reiter offen; auf schmalen ist er eine eigene Ansicht mit eigener Adresse. Er bleibt dasselbe
// Element, wenn sich die Breite ändert: Eine laufende Antwort bricht dabei nicht ab.
import { MessagesSquare } from "lucide-react";
import { useCallback, useEffect, useRef, useState } from "react";

import { api, fehlertext, type Schemas } from "../../kern/api/client";
import { formatiereDatum, heute } from "../../kern/datum";
import { formatiereBetrag } from "../../kern/geld";
import { Meldung } from "../../kern/Meldung";
import { AkteIrrtuemlich } from "./AkteIrrtuemlich";
import { Ampel, restTage } from "./Ampel";
import { Aktenkopf, type Reiter } from "./Aktenkopf";
import { AkteLoeschen } from "./AkteLoeschen";
import { Aktentexte } from "./Aktentexte";
import { Chat } from "./Chat";
import { VertreterUndAktenzeichen } from "./Aktenzeichen";
import { Dokumente } from "./Dokumente";
import { Festschreibungen } from "./Festschreibungen";
import { Aufteilung } from "./StandUebernommen";
import { Freigaben, FremdeAkte } from "./Freigaben";
import { OeffentlichRechtlich } from "./OeffentlichRechtlich";
import { BestandteilAktionen } from "./BestandteilBerichtigen";
import { BestandteilFormular } from "./formulare";
import { BESTANDTEILART, FEHLEND, FRISTART, gilt, ZINSREGELTYP } from "./texte";
import { SprachmodellErlaubnis } from "./SprachmodellErlaubnis";
import { Titel } from "./Titel";
import { Ueberblick } from "./Ueberblick";
import { Verlauf } from "./Verlauf";
import { Wiedervorlagen } from "./Wiedervorlagen";

type Detail = Schemas["AkteSeite"];

/**
 * Warum die Akte noch nicht festgeschrieben werden kann (E-65), sonst null. Die Schnittstelle
 * prüft dasselbe; hier steht der Grund, bevor jemand es versucht.
 */
export function festschreibungSperre(
  akte: Schemas["AkteSeite"],
  geltend: Schemas["BestandteilAusgabe"][],
): string | null {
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
    (t) => t.art === "nebenforderung_unaufgeteilt" && gilt(t),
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
              {bearbeiten && <th scope="col">Falsch erfasst?</th>}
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
                      : t.storniert_am
                        ? { zusatz: `storniert am ${formatiereDatum(t.storniert_am)}` }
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
                {bearbeiten && (
                  <td className="kern-table__cell">
                    {gilt(t) && <BestandteilAktionen akteId={akteId} teil={t} fertig={fertig} />}
                  </td>
                )}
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

/** Abschnitte der Aktenseite je Reiter (Entwurf vom 21.12.2026). */
/** Ab dieser Breite passt der Chat neben die Akte; wie in schicht.css (.fm-akte-rahmen). */
export const BREIT = "(min-width: 90em)";

function useBreit(): boolean {
  const [breit, setBreit] = useState(() => window.matchMedia(BREIT).matches);
  useEffect(() => {
    const abfrage = window.matchMedia(BREIT);
    const neu = () => setBreit(abfrage.matches);
    neu();
    abfrage.addEventListener("change", neu);
    return () => abfrage.removeEventListener("change", neu);
  }, []);
  return breit;
}

export function Akte({
  id,
  reiter = "ueberblick",
  chat = false,
  ziel,
}: {
  id: string;
  reiter?: Reiter;
  /** Die Adresse des Chats ist aufgerufen (#/akten/<id>/chat). */
  chat?: boolean;
  /** Kennung eines Elements, zu dem die Seite nach dem Laden springt, etwa „was-fehlt“. */
  ziel?: string | undefined;
}) {
  const [stichtag, setStichtag] = useState(heute());
  const [akte, setAkte] = useState<Detail | null>(null);
  const [fehler, setFehler] = useState<string | null>(null);
  const breit = useBreit();
  const [chatOffen, setChatOffen] = useState(chat);
  const chatknopf = useRef<HTMLButtonElement>(null);
  // Neben der Akte bleibt der Chat offen, auch wenn ein Reiter die Adresse ändert.
  useEffect(() => {
    if (chat && breit) setChatOffen(true);
  }, [chat, breit]);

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

  const geladen = akte !== null;
  useEffect(() => {
    if (!geladen || !ziel) return;
    const springe = (element: HTMLElement) => {
      // Ein Ziel in einem zugeklappten Teil, etwa eine erledigte Wiedervorlage: erst aufklappen.
      const zu = element.closest("details");
      if (zu !== null) zu.open = true;
      if (!element.matches("a[href], button, input, select, textarea, [tabindex]")) {
        element.setAttribute("tabindex", "-1");
      }
      element.scrollIntoView?.({ block: "start" });
      element.focus();
    };
    const sofort = document.getElementById(ziel);
    if (sofort !== null) {
      springe(sofort);
      return;
    }
    // Ein Ziel in einer Liste, die erst nach der Akte lädt, etwa eine Wiedervorlage: warten, bis
    // es da ist.
    const beobachter = new MutationObserver(() => {
      const element = document.getElementById(ziel);
      if (element === null) return;
      beobachter.disconnect();
      springe(element);
    });
    beobachter.observe(document.body, { childList: true, subtree: true });
    return () => beobachter.disconnect();
  }, [geladen, reiter, ziel]);

  if (akte === null) {
    return fehler ? <Meldung art="danger">{fehler}</Meldung> : <p className="kern-body">Lädt …</p>;
  }
  const b = akte.berechnung;
  // Als irrtümlich angelegt geschlossen: nimmt nichts mehr an (E-46).
  const gesperrt = akte.irrtuemlich.geschlossen;
  const eigentuemer = akte.stufe === "eigentuemer";
  const bearbeitbar = !gesperrt && akte.stufe !== "lesen";
  // Aufgeteilte und stornierte Teile stehen nur noch in der Tabelle der Bestandteile.
  const geltend = akte.bestandteile.filter(gilt);

  const chatSichtbar = chatOffen || chat;

  function schliesseChat() {
    setChatOffen(false);
    if (chat) window.location.hash = `#/akten/${id}`;
    // Der Knopf ist auf schmalen Fenstern erst nach dem Wechsel wieder da.
    requestAnimationFrame(() => chatknopf.current?.focus());
  }

  function oeffneChat() {
    if (breit) setChatOffen(true);
    else window.location.hash = `#/akten/${id}/chat`;
  }

  const seite = (
    <article className="kern-stack fm-akte">
      <Aktenkopf
        akte={akte}
        reiter={reiter}
        stichtag={stichtag}
        setStichtag={setStichtag}
        bearbeitbar={bearbeitbar}
        lade={lade}
        chatknopf={
          <button
            ref={chatknopf}
            type="button"
            className="kern-btn kern-btn--secondary"
            aria-expanded={chatSichtbar}
            onClick={chatSichtbar ? schliesseChat : oeffneChat}
          >
            <MessagesSquare aria-hidden="true" className="fm-symbol" />
            <span className="kern-label">Chat zur Akte</span>
          </button>
        }
      />
      {fehler && <Meldung art="danger">{fehler}</Meldung>}
      {gesperrt && (
        <Meldung art="info">
          Diese Akte ist als irrtümlich angelegt geschlossen. Alle ihre Buchungen sind storniert und
          bleiben sichtbar; sie nimmt keine Ereignisse, Zahlungen und Bestandteile mehr an.
          Dokumente lassen sich weiter ansehen und löschen.
        </Meldung>
      )}

      {reiter === "ueberblick" && (
        <div className="fm-reiterinhalt">
          {akte.stufe !== "eigentuemer" && <FremdeAkte stufe={akte.stufe} />}
          <Ueberblick akte={akte} bearbeitbar={bearbeitbar} geaendert={lade} />
        </div>
      )}

      {reiter === "verlauf" && (
        <div className="fm-reiterinhalt">
          <Verlauf akte={akte} bearbeitbar={bearbeitbar} geaendert={lade} />
        </div>
      )}

      {reiter === "wiedervorlagen" && (
        <div className="fm-reiterinhalt">
          <Wiedervorlagen akteId={id} bearbeiten={bearbeitbar} stand={akte} geaendert={lade} />
        </div>
      )}

      {reiter === "forderung" && (
        <div className="fm-kacheln">
          <section aria-labelledby="bestandteile" className="kern-stack fm-ganz">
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

          <section aria-labelledby="verjaehrung" className="kern-stack fm-breit">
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

          <Titel akte={akte} fertig={lade} />

          {/* Alle Fristen, auch abgelaufene; der Überblick zeigt nur die anstehenden (Kap. 10). */}
          <section aria-labelledby="fristen" className="kern-stack fm-breit">
            <h2 className="kern-heading-medium" id="fristen">
              Fristen
            </h2>
            {akte.hinweis_oeffentlich_rechtlich ? (
              <Meldung art="info">{akte.hinweis_oeffentlich_rechtlich}</Meldung>
            ) : akte.fristen && akte.fristen.length > 0 ? (
              <div className="kern-table-responsive">
                <table className="kern-table">
                  <caption className="kern-sr-only">Alle Fristen der Akte</caption>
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

          <VertreterUndAktenzeichen akte={akte} fertig={lade} />

          <Festschreibungen
            akteId={id}
            bearbeiten={bearbeitbar}
            sperre={festschreibungSperre(akte, geltend)}
            fertig={lade}
          />

          {b && b.abschnitte.length > 0 && (
            <details className="kern-details fm-ganz">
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
        </div>
      )}

      {reiter === "notizen" && (
        <div className="fm-reiterinhalt">
          <Aktentexte akteId={id} bearbeiten={akte.stufe !== "lesen"} />
        </div>
      )}

      {reiter === "dokumente" && (
        <div className="fm-reiterinhalt">
          <Dokumente
            akteId={id}
            ereignisse={akte.ereignisse}
            bearbeiten={akte.stufe !== "lesen"}
            hochladen={false}
          />
        </div>
      )}

      {reiter === "einstellungen" && (
        <div className="fm-kacheln">
          {akte.stufe !== "eigentuemer" && (
            <div className="fm-ganz">
              <FremdeAkte stufe={akte.stufe} />
            </div>
          )}
          <OeffentlichRechtlich
            akteId={id}
            wert={akte.oeffentlich_rechtlich}
            bearbeiten={akte.stufe !== "lesen"}
            fertig={lade}
          />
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
          {eigentuemer && (
            <SprachmodellErlaubnis akteId={id} wert={akte.sprachmodell_andere} fertig={lade} />
          )}
          {!gesperrt && eigentuemer && (
            <div className="fm-ganz fm-kacheln fm-gefahrzone">
              <AkteLoeschen
                akteId={id}
                glaeubigerName={akte.glaeubiger_name}
                loeschung={akte.loeschung}
              />
              {!akte.loeschung.moeglich && (
                <AkteIrrtuemlich
                  akteId={id}
                  glaeubigerName={akte.glaeubiger_name}
                  irrtuemlich={akte.irrtuemlich}
                  fertig={lade}
                />
              )}
            </div>
          )}
        </div>
      )}
    </article>
  );
  return (
    <div className={`fm-akte-rahmen${chatSichtbar ? " fm-akte-rahmen--chat" : ""}`}>
      {breit || !chatSichtbar ? (
        seite
      ) : (
        <h1 className="fm-titel-klein">
          <a className="kern-link" href={`#/akten/${id}`}>
            {akte.glaeubiger_name}
          </a>
        </h1>
      )}
      {chatSichtbar && (
        <Chat key={`chat-${id}`} akteId={id} allein={!breit} schliessen={schliesseChat} />
      )}
    </div>
  );
}
