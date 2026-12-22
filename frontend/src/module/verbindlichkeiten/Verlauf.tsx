// SPDX-License-Identifier: AGPL-3.0-or-later
// Verlauf einer Akte (Entwurf der Aktenseite vom 21.12.2026; Fachkonzept Kap. 4.5, E-57, E-62):
// Zahlungen, Ereignisse und Schriftverkehr als ein Zeitstrahl, das Neueste oben. Er ersetzt die
// Seite „Chronik“ und die Tabelle der Ereignisse; die alte Adresse leitet hierher.
// Der Server liefert die Einträge nach Datum und Uhrzeit; die Seite kehrt die Folge nur um.
// Richtung und Suchbegriffe gehen im Rumpf einer POST-Anfrage an den Server, nie in die Adresse;
// der Server entschlüsselt die Texte nur im Speicher. Die Knöpfe „Alle“, „Schriftverkehr“,
// „Ereignisse“ und „Zahlungen“ wählen nur aus dem, was der Server geliefert hat.
// Schriftverkehr wirkt auf nichts, was das Programm berechnet; er lässt sich ändern und löschen.
// Eine Zahlung lässt sich nur stornieren, die Ereignisse der Übernahme mit Stand gar nicht
// (Kap. 4.1, E-65). Mit der Stufe „lesen“ und an einer als irrtümlich angelegt geschlossenen
// Akte gibt es keine Knöpfe (E-46, E-54).
import { Banknote, FileText, Flag, Mail, type LucideIcon } from "lucide-react";
import {
  useCallback,
  useEffect,
  useId,
  useLayoutEffect,
  useRef,
  useState,
  type FormEvent,
  type ReactNode,
  type Ref,
} from "react";

import { api, fehlertext, type Schemas } from "../../kern/api/client";
import { Dialogknopf } from "../../kern/Dialogknopf";
import { formatiereBetrag } from "../../kern/geld";
import { Meldung } from "../../kern/Meldung";
import { NICHT_LESBAR } from "./Aktentexte";
import { aktenablage } from "./Dokumente";
import { angabenText, UEBERNAHME_EREIGNISSE } from "./ereignistexte";
import {
  eingabe,
  entwurfAus,
  Formular,
  istGefiltert,
  OHNE_FILTER,
  Suche,
  zeitpunkt,
  type Abfrage,
  type Eintrag,
  type Entwurf,
} from "./Schriftverkehr";
import { EREIGNISTYP, SCHRIFTRICHTUNG } from "./texte";

type Detail = Schemas["AkteSeite"];
type Dokument = Schemas["DokumentAusgabe"];

/** Wie viele Einträge der Verlauf zuerst und mit jedem Klick auf „ältere“ mehr zeigt. */
export const PAKET = 20;

/** Die Auswahl über den Knöpfen des Verlaufs. */
export type Sorte = "alle" | "schriftverkehr" | "ereignis" | "zahlung";

const SORTEN: { sorte: Sorte; name: string }[] = [
  { sorte: "alle", name: "Alle" },
  { sorte: "schriftverkehr", name: "Schriftverkehr" },
  { sorte: "ereignis", name: "Ereignisse" },
  { sorte: "zahlung", name: "Zahlungen" },
];

export function sorteVon(e: Eintrag): Exclude<Sorte, "alle"> {
  return e.typ === "schriftverkehr" ? "schriftverkehr" : e.typ === "zahlung" ? "zahlung" : "ereignis";
}

const SYMBOL: Record<Exclude<Sorte, "alle">, LucideIcon> = {
  schriftverkehr: Mail,
  zahlung: Banknote,
  ereignis: Flag,
};

/**
 * Ein Text, gekürzt auf zwei oder sechs Zeilen. Ob er länger ist, misst der Browser; nur dann
 * steht „Ganzen Text anzeigen“ darunter. Gekürzt wird nur die Anzeige: Screenreader lesen den
 * ganzen Text.
 */
export function Kurztext({
  children,
  zeilen = 2,
  klasse = "",
}: {
  children: ReactNode;
  zeilen?: 2 | 6;
  klasse?: string;
}) {
  const [offen, setOffen] = useState(false);
  const [lang, setLang] = useState(false);
  const text = useRef<HTMLParagraphElement>(null);
  const id = useId();

  useLayoutEffect(() => {
    const element = text.current;
    if (element === null || offen) return;
    const miss = () => setLang(element.scrollHeight > element.clientHeight + 1);
    miss();
    if (typeof ResizeObserver === "undefined") return;
    const beobachter = new ResizeObserver(miss);
    beobachter.observe(element);
    return () => beobachter.disconnect();
  }, [offen, children]);

  return (
    <>
      <p
        ref={text}
        id={id}
        className={`fm-klein fm-mehrzeilig ${offen ? "" : `fm-kurz-${zeilen}`} ${klasse}`}
      >
        {children}
      </p>
      {(lang || offen) && (
        <button
          type="button"
          className="fm-textknopf"
          aria-expanded={offen}
          aria-controls={id}
          onClick={() => setOffen(!offen)}
        >
          {offen ? "Weniger anzeigen" : "Ganzen Text anzeigen"}
        </button>
      )}
    </>
  );
}

/** Was unter der Überschrift eines Eintrags steht: Text, Betrag oder Angaben. */
function inhalt(e: Eintrag, akte: Detail): ReactNode {
  if (e.typ === "schriftverkehr") {
    return e.nicht_lesbar ? <em>{NICHT_LESBAR}</em> : e.text;
  }
  const ereignis = akte.ereignisse.find((x) => x.id === e.id);
  const angaben = ereignis ? angabenText(ereignis, akte.titel, akte.bestandteile) : "";
  // Die Rate eines vereinbarten Vergleichs nennen schon die Angaben.
  const rate =
    ereignis?.rate && e.typ !== "vergleich_vereinbart" ? `Rate ${formatiereBetrag(ereignis.rate)}` : null;
  return [e.betrag ? formatiereBetrag(e.betrag) : null, rate, angaben || null]
    .filter(Boolean)
    .join(" · ");
}

/** Etikett neben der Überschrift: Richtung und Art beim Schriftverkehr, sonst „Ereignis“. */
function etikett(e: Eintrag): string {
  if (e.typ === "schriftverkehr") {
    return [e.richtung ? SCHRIFTRICHTUNG[e.richtung] : null, e.art].filter(Boolean).join(" · ");
  }
  // Bei einer Zahlung sagt die Überschrift schon alles.
  return e.typ === "zahlung" ? "" : "Ereignis";
}

/** Ein Punkt auf dem Zeitstrahl, im Verlauf und unter „Zuletzt passiert“. */
export function Verlaufspunkt({
  eintrag: e,
  akte,
  belege = [],
  ablage,
  aktionen,
  punkt,
}: {
  eintrag: Eintrag;
  akte: Detail;
  belege?: Dokument[];
  ablage?: (dokumentId: string) => string;
  aktionen?: ReactNode;
  punkt?: Ref<HTMLLIElement> | undefined;
}) {
  const Symbol = SYMBOL[sorteVon(e)];
  const text = inhalt(e, akte);
  return (
    <li className="fm-zeitstrahl__punkt" id={`eintrag-${e.id}`} ref={punkt} tabIndex={-1}>
      <span className="fm-zeitstrahl__tag">{zeitpunkt(e.datum, e.uhrzeit)}</span>
      <span className="fm-zeitstrahl__spur" aria-hidden="true">
        <span className="fm-zeitstrahl__knoten">
          <Symbol className="fm-symbol" />
        </span>
        <span className="fm-zeitstrahl__faden" />
      </span>
      <div className="fm-zeitstrahl__inhalt">
        <div className="fm-neben fm-neben--eng">
          <h3 className="fm-zeitstrahl__titel">{EREIGNISTYP[e.typ]}</h3>
          {etikett(e) && <span className="fm-etikett">{etikett(e)}</span>}
          {e.storniert && <span className="fm-etikett">storniert</span>}
        </div>
        {text !== "" && <Kurztext>{text}</Kurztext>}
        {belege.length > 0 && (
          <ul className="fm-etiketten" aria-label="Belege">
            {belege.map((d) => (
              <li key={d.id}>
                <a
                  className="fm-etikett fm-etikett--link"
                  href={ablage ? ablage(d.id) : undefined}
                  download={d.dateiname}
                >
                  <FileText aria-hidden="true" className="fm-symbol" />
                  {d.dateiname}
                </a>
              </li>
            ))}
          </ul>
        )}
        {aktionen}
      </div>
    </li>
  );
}

/** Schriftverkehr im Dialog ändern; der Text, der sich nicht öffnen lässt, wird ersetzt. */
function SchriftverkehrAendern({
  akteId,
  eintrag,
  gespeichert,
  schliessen,
}: {
  akteId: string;
  eintrag: Eintrag;
  gespeichert: () => void;
  schliessen: () => void;
}) {
  const [entwurf, setEntwurf] = useState<Entwurf>(() => entwurfAus(eintrag));
  const [fehler, setFehler] = useState<string | null>(null);

  async function speichere(ereignis: FormEvent) {
    ereignis.preventDefault();
    const { error } = await api.PUT(
      "/api/verbindlichkeiten/akten/{akte_id}/schriftverkehr/{ereignis_id}",
      { params: { path: { akte_id: akteId, ereignis_id: eintrag.id } }, body: eingabe(entwurf) },
    );
    if (error) {
      setFehler(fehlertext(error));
      return;
    }
    schliessen();
    gespeichert();
  }

  return (
    <div className="kern-stack">
      {fehler && <Meldung art="danger">{fehler}</Meldung>}
      {eintrag.nicht_lesbar && (
        <Meldung art="warning">
          Der bisherige Text lässt sich nicht öffnen; sein Feld ist leer. Speichern ersetzt ihn
          durch das, was im Feld steht.
        </Meldung>
      )}
      <Formular
        entwurf={entwurf}
        onEntwurf={setEntwurf}
        onSpeichern={(e) => void speichere(e)}
        onAbbrechen={schliessen}
      />
    </div>
  );
}

/** Die Einträge der Akte vom Server, mit Richtung und Suche; leer ohne Filter. */
export function useVerlauf(akteId: string, abfrage: Abfrage, stand: unknown) {
  const [eintraege, setEintraege] = useState<Eintrag[] | null>(null);
  const [fehler, setFehler] = useState<string | null>(null);
  const lade = useCallback(() => {
    void api
      .POST("/api/verbindlichkeiten/akten/{akte_id}/chronik", {
        params: { path: { akte_id: akteId } },
        body: abfrage,
      })
      .then(({ data, error }) => {
        if (error || !data) {
          setFehler(fehlertext(error));
          return;
        }
        setFehler(null);
        // Neueste oben: der Server liefert aufsteigend nach Datum und Uhrzeit (E-57).
        setEintraege([...data].reverse());
      });
  }, [akteId, abfrage]);
  useEffect(lade, [lade, stand]);
  return { eintraege, fehler };
}

export function Verlauf({
  akte,
  bearbeitbar,
  geaendert,
}: {
  akte: Detail;
  bearbeitbar: boolean;
  /** Nach einer Änderung: die Akte neu laden; der Verlauf lädt dann mit. */
  geaendert: () => void;
}) {
  const akteId = akte.id;
  const [abfrage, setAbfrage] = useState<Abfrage>(OHNE_FILTER);
  const [sorte, setSorte] = useState<Sorte>("alle");
  const [sichtbar, setSichtbar] = useState(PAKET);
  const [fehler, setFehler] = useState<string | null>(null);
  const [loeschen, setLoeschen] = useState<string | null>(null);
  const [dokumente, setDokumente] = useState<Dokument[]>([]);
  const { eintraege, fehler: ladefehler } = useVerlauf(akteId, abfrage, akte);
  const ersterNeuer = useRef<HTMLLIElement>(null);
  const [fokusNach, setFokusNach] = useState<number | null>(null);
  const ablage = aktenablage(akteId);

  useEffect(() => {
    void aktenablage(akteId)
      .liste()
      .then(({ data }) => setDokumente(data ?? []));
  }, [akteId, akte]);

  useEffect(() => {
    if (fokusNach !== null) {
      ersterNeuer.current?.focus();
      setFokusNach(null);
    }
  }, [fokusNach]);

  function waehle(neu: Abfrage) {
    setAbfrage(neu);
    setSichtbar(PAKET);
  }

  async function aendere(antwort: Promise<{ error?: unknown }>) {
    const { error } = await antwort;
    setLoeschen(null);
    if (error) {
      setFehler(fehlertext(error));
      return;
    }
    setFehler(null);
    geaendert();
  }

  function storniere(ereignisId: string) {
    void aendere(
      api.POST("/api/verbindlichkeiten/akten/{akte_id}/zahlungen/{ereignis_id}/storno", {
        params: { path: { akte_id: akteId, ereignis_id: ereignisId } },
      }),
    );
  }

  function loesche(ereignisId: string) {
    void aendere(
      api.DELETE("/api/verbindlichkeiten/akten/{akte_id}/ereignisse/{ereignis_id}", {
        params: { path: { akte_id: akteId, ereignis_id: ereignisId } },
      }),
    );
  }

  function knoepfe(e: Eintrag): ReactNode {
    if (!bearbeitbar) return null;
    if (e.typ === "zahlung") {
      return e.storniert ? null : (
        <div className="fm-aktionen">
          <button
            type="button"
            className="kern-btn kern-btn--tertiary kern-btn--small"
            onClick={() => storniere(e.id)}
          >
            <span className="kern-label">Stornieren</span>
          </button>
        </div>
      );
    }
    if (e.typ !== "schriftverkehr") {
      return UEBERNAHME_EREIGNISSE.has(e.typ) ? null : (
        <div className="fm-aktionen">
          <button
            type="button"
            className="kern-btn kern-btn--tertiary kern-btn--small"
            onClick={() => loesche(e.id)}
          >
            <span className="kern-label">Löschen</span>
          </button>
        </div>
      );
    }
    return loeschen === e.id ? (
      <div className="fm-aktionen">
        <button
          type="button"
          className="kern-btn kern-btn--secondary kern-btn--small"
          onClick={() => loesche(e.id)}
        >
          <span className="kern-label">Endgültig löschen</span>
        </button>
        <button
          type="button"
          className="kern-btn kern-btn--tertiary kern-btn--small"
          onClick={() => setLoeschen(null)}
        >
          <span className="kern-label">Behalten</span>
        </button>
      </div>
    ) : (
      <div className="fm-aktionen">
        <Dialogknopf text="Ändern" titel="Schriftverkehr ändern" klein>
          {(schliessen) => (
            <SchriftverkehrAendern
              akteId={akteId}
              eintrag={e}
              gespeichert={geaendert}
              schliessen={schliessen}
            />
          )}
        </Dialogknopf>
        <button
          type="button"
          className="kern-btn kern-btn--tertiary kern-btn--small"
          onClick={() => setLoeschen(e.id)}
        >
          <span className="kern-label">Löschen</span>
        </button>
      </div>
    );
  }

  const ausgewaehlt = (eintraege ?? []).filter((e) => sorte === "alle" || sorteVon(e) === sorte);
  const gezeigt = ausgewaehlt.slice(0, sichtbar);
  const rest = ausgewaehlt.length - gezeigt.length;
  const gefiltert = istGefiltert(abfrage) || sorte !== "alle";

  return (
    <div className="fm-seitenraster">
      <section aria-labelledby="verlauf-filter" className="kern-stack fm-seitenraster__neben">
        <h2 className="kern-heading-small" id="verlauf-filter">
          Suchen und filtern
        </h2>
        <div className="fm-neben fm-neben--eng" role="group" aria-label="Nach Art filtern">
          {SORTEN.map(({ sorte: s, name }) => (
            <button
              key={s}
              type="button"
              className="fm-filter"
              aria-pressed={sorte === s}
              onClick={() => {
                setSorte(s);
                setSichtbar(PAKET);
              }}
            >
              {name}{" "}
              <span className="fm-leise">
                {(eintraege ?? []).filter((e) => s === "alle" || sorteVon(e) === s).length}
              </span>
            </button>
          ))}
        </div>
        <Suche
          abfrage={abfrage}
          onAbfrage={waehle}
          legende="Nur Schriftverkehr dieser Richtung"
          ohneAuswahl="Ohne Auswahl erscheinen alle Ereignisse."
          bezeichnung="Verlauf durchsuchen"
        />
      </section>

      <section aria-labelledby="verlauf" className="kern-stack fm-seitenraster__haupt">
        <h2 className="kern-heading-medium" id="verlauf">
          Verlauf
        </h2>
        <p className="fm-klein fm-leise">
          Zahlungen, Ereignisse und Schriftverkehr in einer Folge, das Neueste oben. Was früher auf
          der Seite „Chronik“ stand, steht jetzt hier.
        </p>
        {(fehler ?? ladefehler) && <Meldung art="danger">{fehler ?? ladefehler}</Meldung>}
        {eintraege === null ? (
          !ladefehler && <p className="kern-body">Lädt …</p>
        ) : gezeigt.length === 0 ? (
          <p className="kern-body">
            {gefiltert ? "Keine Einträge zu dieser Auswahl." : "Noch keine Einträge."}
          </p>
        ) : (
          <ol className="fm-zeitstrahl">
            {gezeigt.map((e, i) => (
              <Verlaufspunkt
                key={e.id}
                eintrag={e}
                akte={akte}
                belege={dokumente.filter((d) => d.belegt.includes(e.id))}
                ablage={ablage.inhaltPfad}
                aktionen={knoepfe(e)}
                punkt={i === fokusNach ? ersterNeuer : undefined}
              />
            ))}
          </ol>
        )}
        {rest > 0 && (
          <div>
            <button
              type="button"
              className="kern-btn kern-btn--secondary"
              onClick={() => {
                setFokusNach(gezeigt.length);
                setSichtbar(sichtbar + PAKET);
              }}
            >
              <span className="kern-label">
                {rest === 1
                  ? "1 älteren Eintrag anzeigen"
                  : `${rest > PAKET ? PAKET : rest} ältere Einträge anzeigen`}
              </span>
            </button>
          </div>
        )}
      </section>
    </div>
  );
}
