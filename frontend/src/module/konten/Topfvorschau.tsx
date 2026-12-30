// SPDX-License-Identifier: AGPL-3.0-or-later
// Töpfe eines Kontos in der Vorschau (Fachkonzept Kap. 5.10 und 8, E-78): Name und Stand nach dem
// Einlesen, und Zeilen, zu denen die Datei keinen Topf nennt. Zusammen ergeben sie immer den
// Kontostand der Bank.
import { ChevronDown } from "lucide-react";
import { useState, type FormEvent } from "react";

import { formatiereDatum } from "../../kern/datum";
import { Dialogknopf } from "../../kern/Dialogknopf";
import { Absenden, Auswahl, Haken, Knopf, Textfeld } from "../../kern/formular";
import { formatiereBetrag } from "../../kern/geld";
import { Meldung } from "../../kern/Meldung";
import {
  alsTopfziel,
  topfschluessel,
  type Entscheidung,
  type Entscheidungen,
  type KontoVorschau,
  type Kontoplan,
  type Topfziel,
  type TopfVorschau,
} from "./auszug";
import {
  kontoname,
  NICHT_ZUGEORDNET,
  toepfeVon,
  umsatzzahl,
  type Konto,
} from "./texte";
import { fehltEntnahme, Standformular, Topfbetrag, Topfhinweis, Umsatzsumme } from "./Topfstaende";

const NEU = "neu";
const AUSLASSEN = "auslassen";
/** Vorsatz der Auswahl für einen anderen Topf der Datei. */
const MIT = "mit:";

function Topfwahl({
  t,
  andere,
  vorhandene,
  fertig,
}: {
  t: TopfVorschau;
  /** Weitere neue Töpfe der Datei, mit denen sich dieser zusammenlegen lässt. */
  andere: TopfVorschau[];
  vorhandene: Konto[];
  fertig: (entscheidung: Entscheidung) => void;
}) {
  const [ziel, setZiel] = useState(
    t.wahl === "vorhanden" ? t.topf_id! : t.wahl === "zusammen" ? `${MIT}${t.mit}` : t.wahl,
  );
  const [name, setName] = useState(t.name);
  const [fehler, setFehler] = useState<string | null>(null);
  function absenden(ereignis: FormEvent) {
    ereignis.preventDefault();
    const leer = { name: null, konto_id: null, mit: null };
    if (ziel === NEU) {
      if (name.trim() === "") return setFehler("Gib dem Topf einen Namen.");
      return fertig({ ...leer, wahl: "neu", name: name.trim() });
    }
    if (ziel === AUSLASSEN) return fertig({ ...leer, wahl: "auslassen" });
    if (ziel.startsWith(MIT)) {
      return fertig({ ...leer, wahl: "zusammen", mit: Number(ziel.slice(MIT.length)) });
    }
    fertig({ ...leer, wahl: "vorhanden", konto_id: ziel });
  }
  const id = `t-${t.nummer}`;
  return (
    <form className="kern-stack" onSubmit={absenden} aria-label={`Topf ${t.in_datei}`}>
      {fehler && <Meldung art="danger">{fehler}</Meldung>}
      <Auswahl
        id={`${id}-ziel`}
        label={`Umsätze für „${t.in_datei}“ gehören`}
        werte={[
          [NEU, "in einen neuen Topf"],
          ...vorhandene.map((k) => [k.id, `in den Topf „${kontoname(k)}“`] as [string, string]),
          ...andere.map(
            (a) => [`${MIT}${a.nummer}`, `zusammen mit „${a.in_datei}“`] as [string, string],
          ),
          [AUSLASSEN, "in keinen Topf"],
        ]}
        wert={ziel}
        setWert={setZiel}
      />
      {ziel === NEU && (
        <Textfeld id={`${id}-name`} label="Name" wert={name} setWert={setName} maxLength={200} />
      )}
      {ziel === AUSLASSEN && (
        <p className="fm-klein fm-leise">Sie stehen dann unter „{NICHT_ZUGEORDNET}“.</p>
      )}
      <Absenden>Übernehmen</Absenden>
    </form>
  );
}

function zeichen(t: TopfVorschau, alle: TopfVorschau[]): string | null {
  if (t.wahl === "neu") return "Neu";
  if (t.wahl === "auslassen") return "Kein Topf";
  if (t.wahl === "zusammen") {
    return `Zusammen mit „${alle.find((a) => a.nummer === t.mit)?.name ?? ""}“`;
  }
  return null;
}

type Topfstaende = Entscheidungen["topfstaende"];

/** Stände angeben, die mit dem Einlesen gespeichert werden. */
function Standknopf({
  k,
  p,
  staende,
  setStaende,
}: {
  k: KontoVorschau;
  p: Kontoplan;
  staende: Topfstaende;
  setStaende: (neu: Topfstaende) => void;
}) {
  const toepfe = new Map(
    p.toepfe.filter((t) => t.stand !== null).map((t) => [topfschluessel(t), t]),
  );
  return (
    <Dialogknopf text={`Stände angeben: ${k.name}`} titel="Stände angeben" kurz="Stände angeben">
      {(schliessen) => (
        <Standformular
          id={`v-${k.nummer}`}
          felder={[...toepfe].map(([schluessel, t]) => ({
            id: schluessel,
            name: t.name,
            stand: t.stand!,
            unklar: t.stand_unklar,
            ohneAngabe: t.ohne_angabe,
          }))}
          gesamt={p.nachher.stand_heute}
          waehrung={k.waehrung}
          einleitung={
            <>
              Wie viel liegt in jedem Topf, wenn alle Umsätze der Datei eingelesen sind? Gespeichert
              wird es erst mit „Einlesen“. Der Rest bleibt „{NICHT_ZUGEORDNET}“.
            </>
          }
          knopf="Übernehmen"
          ueberschrift={false}
          sende={(angaben) => {
            const neu = new Map(staende);
            for (const { topf, stand } of angaben) {
              if (stand === null) neu.delete(topf);
              else neu.set(topf, { ...alsTopfziel(toepfe.get(topf)!), stand });
            }
            schliessen();
            setStaende(neu);
            return Promise.resolve(null);
          }}
        />
      )}
    </Dialogknopf>
  );
}

/** So viele offene Zeilen stehen auf einmal da. */
const SEITE = 50;

function Offene({
  k,
  p,
  zugeordnet,
  ordneZu,
  gesperrt,
}: {
  k: KontoVorschau;
  p: Kontoplan;
  zugeordnet: ReadonlyMap<number, Topfziel>;
  ordneZu: (zeilen: number[], ziel: Topfziel | null) => void;
  gesperrt: boolean;
}) {
  const [auswahl, setAuswahl] = useState<ReadonlySet<number>>(new Set());
  const [platz, setPlatz] = useState("");
  const [gezeigt, setGezeigt] = useState(SEITE);
  const gewaehlt = p.offene.filter((o) => auswahl.has(o.zeile));
  const waehle = (zeile: number, ja: boolean) =>
    setAuswahl((alt) => {
      const neu = new Set(alt);
      if (ja) neu.add(zeile);
      else neu.delete(zeile);
      return neu;
    });
  function uebernimm(ereignis: FormEvent) {
    ereignis.preventDefault();
    const topf = p.toepfe[Number(platz)];
    if (platz === "" || !topf || gewaehlt.length === 0) return;
    ordneZu(
      gewaehlt.map((o) => o.zeile),
      topf.nummer === null ? { topf_id: topf.topf_id } : { topf_nummer: topf.nummer },
    );
    setAuswahl(new Set());
  }
  const meine = [...zugeordnet.keys()];
  return (
    <>
      {meine.length > 0 && (
        <div className="fm-neben">
          <p className="fm-klein">Du hast {umsatzzahl(meine.length)} einem Topf zugeordnet.</p>
          <Knopf gesperrt={gesperrt} onClick={() => ordneZu(meine, null)}>
            Zurücknehmen
          </Knopf>
        </div>
      )}
      {p.offene_gesamt > 0 && (
        <details className="fm-aufklapper">
          <summary>
            <ChevronDown aria-hidden="true" className="fm-symbol" />
            {p.offene_gesamt === 1
              ? "1 Umsatz passt zu keinem Topf eindeutig"
              : `${p.offene_gesamt.toLocaleString("de-DE")} Umsätze passen zu keinem Topf eindeutig`}
          </summary>
          <div className="kern-stack">
            <p className="kern-body">
              Die Datei nennt dafür keinen Topf. Du kannst sie hier zuordnen oder später beim Konto.
              Bis dahin stehen sie unter „{NICHT_ZUGEORDNET}“.
              {p.offene_gesamt > p.offene.length &&
                ` Hier siehst du die ersten ${p.offene.length}.`}
            </p>
            <Haken
              id={`o-alle-${k.nummer}`}
              label={p.offene.length === 1 ? "Auswählen" : `Alle ${p.offene.length} auswählen`}
              wert={gewaehlt.length === p.offene.length}
              setWert={(ja) => setAuswahl(new Set(ja ? p.offene.map((o) => o.zeile) : []))}
            />
            <ul className="fm-zeilen">
              {p.offene.slice(0, gezeigt).map((o) => {
                const tag = formatiereDatum(o.tag);
                const betrag = formatiereBetrag(o.betrag, k.waehrung);
                const moeglich = o.moeglich.map((i) => p.toepfe[i]?.name).join(", ");
                return (
                  <li className="fm-zeile" key={o.zeile}>
                    <div className="fm-zeile__kern">
                      <span className="fm-zeile__haken">
                        <input
                          type="checkbox"
                          className="kern-form-check__checkbox"
                          aria-label={`Auswählen: Zeile ${o.zeile}, ${tag}, ${betrag}`}
                          checked={auswahl.has(o.zeile)}
                          onChange={(e) => waehle(o.zeile, e.target.checked)}
                        />
                      </span>
                      <span className="fm-zeile__tag fm-klein">{tag}</span>
                      <span className="fm-zeile__titel fm-kurz-1">{o.text}</span>
                      <span className="fm-zeile__kategorie fm-klein fm-leise">
                        {moeglich ? `Möglich: ${moeglich}` : "Kein Topf deckt den Betrag"}
                      </span>
                      <span className="fm-zeile__betrag fm-betrag fm-fett">{betrag}</span>
                    </div>
                  </li>
                );
              })}
            </ul>
            {p.offene.length > gezeigt && (
              <Knopf onClick={() => setGezeigt((n) => n + SEITE)}>
                {`Weitere ${Math.min(SEITE, p.offene.length - gezeigt)} zeigen`}
              </Knopf>
            )}
            {gewaehlt.length > 0 && (
              <form
                className="fm-sammelwahl"
                onSubmit={uebernimm}
                aria-label={`Ausgewählte Umsätze aus ${k.name}`}
              >
                <p className="fm-fett" role="status">
                  {gewaehlt.length} ausgewählt
                </p>
                <select
                  className="fm-zeilenwahl"
                  aria-label="Topf für alle ausgewählten"
                  value={platz}
                  onChange={(e) => setPlatz(e.target.value)}
                >
                  <option value="">Topf wählen</option>
                  {p.toepfe.map(
                    (t, i) =>
                      (t.wahl === "neu" || t.wahl === "vorhanden") && (
                        <option key={t.nummer ?? t.topf_id} value={i}>
                          {t.name}
                        </option>
                      ),
                  )}
                </select>
                <button
                  type="submit"
                  className="kern-btn kern-btn--primary kern-btn--small"
                  disabled={gesperrt || platz === ""}
                >
                  <span className="kern-label">Übernehmen</span>
                </button>
              </form>
            )}
          </div>
        </details>
      )}
    </>
  );
}

export function Topfvorschau({
  k,
  p,
  konten,
  entscheide,
  zugeordnet,
  ordneZu,
  staende,
  setStaende,
  gesperrt,
}: {
  k: KontoVorschau;
  p: Kontoplan;
  konten: Konto[];
  entscheide: (nummer: number, neu: Entscheidung) => void;
  zugeordnet: ReadonlyMap<number, Topfziel>;
  ordneZu: (zeilen: number[], ziel: Topfziel | null) => void;
  staende: Topfstaende;
  setStaende: (neu: Topfstaende) => void;
  gesperrt: boolean;
}) {
  const betrag = (text: string) => formatiereBetrag(text, k.waehrung);
  const knopf = !gesperrt && (
    <Standknopf k={k} p={p} staende={staende} setStaende={setStaende} />
  );
  const vorhandene =
    k.konto_id === null
      ? []
      : toepfeVon(konten, k.konto_id).filter((t) => t.geschlossen_am === null);
  return (
    <div className="kern-stack">
      <Topfhinweis
        toepfe={p.toepfe.filter((t) => t.stand !== null)}
        rest={p.nicht_zugeordnet}
        waehrung={k.waehrung}
        standBekannt={p.stand_bekannt}
      >
        {knopf}
      </Topfhinweis>
      <ul className="fm-eintraege fm-eintraege--eng" aria-label={`Töpfe in ${k.name}`}>
        {p.toepfe.map((t) => {
          const hinweis = zeichen(t, p.toepfe);
          return (
            <li key={t.nummer ?? t.topf_id}>
              <div className="fm-stapel-eng">
                <div className="fm-umsatz">
                  <div className="fm-neben fm-neben--eng">
                    <span className="fm-umbruch">{t.name}</span>
                    {hinweis && <span className="fm-etikett fm-etikett--umbruch">{hinweis}</span>}
                    {t.ohne_angabe !== null && (
                      <span className="fm-etikett">Von dir angegeben</span>
                    )}
                    {t.nummer !== null && !gesperrt && (
                      <Dialogknopf
                        text={`Ändern: ${t.name}`}
                        titel={`Topf „${t.in_datei}“`}
                        kurz="Ändern"
                        klein
                      >
                        {(schliessen) => (
                          <Topfwahl
                            t={t}
                            andere={p.toepfe.filter(
                              (a) => a.nummer !== null && a.nummer !== t.nummer && a.wahl === "neu",
                            )}
                            vorhandene={vorhandene}
                            fertig={(neu) => {
                              schliessen();
                              entscheide(t.nummer!, neu);
                            }}
                          />
                        )}
                      </Dialogknopf>
                    )}
                  </div>
                  {t.stand !== null && (
                    <Topfbetrag stand={t.stand} unklar={t.stand_unklar} waehrung={k.waehrung} />
                  )}
                </div>
                {t.stand !== null && t.stand_unklar && (
                  <Umsatzsumme stand={t.stand} waehrung={k.waehrung} />
                )}
              </div>
            </li>
          );
        })}
        <li className="fm-umsatz">
          <span>{NICHT_ZUGEORDNET}</span>
          <span className="fm-betrag">{betrag(p.nicht_zugeordnet)}</span>
        </li>
        <li className="fm-umsatz fm-fett">
          <span>Zusammen, wie bei der Bank</span>
          <span className="fm-betrag">{betrag(p.nachher.stand_heute)}</span>
        </li>
      </ul>
      {/* Über dem Hinweis steht der Knopf nur, solange etwas fehlt; ändern geht auch danach. */}
      {knopf && !fehltEntnahme(p.nicht_zugeordnet) && p.toepfe.some((t) => t.ohne_angabe !== null) && (
        <div className="fm-aktionen">{knopf}</div>
      )}
      <Offene k={k} p={p} zugeordnet={zugeordnet} ordneZu={ordneZu} gesperrt={gesperrt} />
    </div>
  );
}
