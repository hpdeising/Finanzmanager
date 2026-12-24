// SPDX-License-Identifier: AGPL-3.0-or-later
// Kopf der Aktenseite nach dem Entwurf vom 21.12.2026: Pfad, Gläubiger als Titel, Aktenzeichen,
// eröffnet am, Etiketten für Status, Merkmale und einen nur behaupteten Titel, die Restschuld
// als Kennzahl mit „Anderen Stichtag wählen“, drei Kurzangaben (Wiedervorlagen, Verjährung, was
// fehlt) mit den Hinweisen der Akte, die Knopfleiste zum Erfassen und die Reiter. Alle Werte
// kommen aus der Schnittstelle (Feld ``kopf``); hier wird nichts berechnet. Die Knopfleiste
// steht nur da, wenn die eigene Stufe das Bearbeiten erlaubt (E-54) und die Akte nicht als
// irrtümlich angelegt geschlossen ist (E-46). „Schreiben entwerfen“ führt auf die Seite der
// Schreiben, die kein Formular eines Dialogs ist.
import {
  Banknote,
  CalendarClock,
  Clock,
  FilePen,
  FileUp,
  Flag,
  Mail,
  TriangleAlert,
} from "lucide-react";
import { useEffect, useRef, useState, type FormEvent, type ReactNode } from "react";

import { api, fehlertext, type Schemas } from "../../kern/api/client";
import { formatiereDatum } from "../../kern/datum";
import { Dialogknopf } from "../../kern/Dialogknopf";
import { formatiereBetrag } from "../../kern/geld";
import { Meldung } from "../../kern/Meldung";
import { Ampel, restTage } from "./Ampel";
import { DokumentHochladen } from "./Dokumente";
import { EreignisFormular, ZahlungFormular } from "./formulare";
import { eingabe, Formular, leererEntwurf, type Entwurf } from "./Schriftverkehr";
import { BESTANDTEILART, EREIGNISTYP, MERKMAL, STATUS } from "./texte";
import { NeueWiedervorlage } from "./Wiedervorlagen";

type Seite = Schemas["AkteSeite"];

/** Die Reiter der Aktenseite; jeder hat eine eigene Adresse. */
export const REITER = [
  "ueberblick",
  "verlauf",
  "wiedervorlagen",
  "forderung",
  "notizen",
  "dokumente",
  "einstellungen",
] as const;
export type Reiter = (typeof REITER)[number];

const REITERNAME: Record<Reiter, string> = {
  ueberblick: "Überblick",
  verlauf: "Verlauf",
  wiedervorlagen: "Wiedervorlagen",
  forderung: "Forderung",
  notizen: "Notizen",
  dokumente: "Dokumente",
  einstellungen: "Einstellungen",
};

export function istReiter(wert: string | null): wert is Reiter {
  return (REITER as readonly (string | null)[]).includes(wert);
}

/** Adresse eines Reiters; der Überblick hat die bisherige Adresse der Akte. */
export function reiterAdresse(akteId: string, reiter: Reiter, ziel?: string): string {
  const pfad = reiter === "ueberblick" ? `#/akten/${akteId}` : `#/akten/${akteId}/${reiter}`;
  return ziel ? `${pfad}?ziel=${encodeURIComponent(ziel)}` : pfad;
}

/** Was der Verjährung fehlt, als Teil eines Satzes. */
const FEHLT_KURZ: Record<Schemas["Fehlend"], string> = {
  aufteilung: "Aufteilung",
  faelligkeit: "Tag der Fälligkeit",
  entstehung: "Tag der Entstehung",
};

/** Anfangsbuchstaben der ersten beiden Wörter, nur als Zierde neben dem Namen. */
function monogramm(name: string): string {
  return name
    .split(/\s+/)
    .filter((w) => /^\p{L}/u.test(w))
    .slice(0, 2)
    .map((w) => w[0]!.toUpperCase())
    .join("");
}

function Etikett({ frist = false, children }: { frist?: boolean; children: ReactNode }) {
  return (
    <span className={frist ? "fm-etikett fm-etikett--frist" : "fm-etikett"}>
      {frist && <TriangleAlert aria-hidden="true" className="fm-symbol" />}
      {children}
    </span>
  );
}

function Kurzangabe({
  name,
  ziel,
  children,
}: {
  name: string;
  ziel: string;
  children: ReactNode;
}) {
  return (
    <a className="fm-kurz__feld" href={ziel}>
      <span className="fm-beschriftung">{name}</span>
      {children}
    </a>
  );
}

function WiedervorlagenKurz({ w }: { w: Schemas["KopfWiedervorlagen"] }) {
  if (w.ueberfaellig > 0) {
    return (
      <>
        <span>
          <span className="fm-etikett fm-etikett--frist">
            <Clock aria-hidden="true" className="fm-symbol" />
            {w.ueberfaellig} überfällig
          </span>
        </span>
        <span className="fm-kurz-1">Älteste: {w.erste_betreff}</span>
      </>
    );
  }
  if (w.offen > 0 && w.erste_faellig_am) {
    return (
      <>
        <span className="fm-kurz__wert">{w.offen} offen</span>
        <span className="fm-kurz-1 fm-klein">
          Nächste am {formatiereDatum(w.erste_faellig_am)}: {w.erste_betreff}
        </span>
      </>
    );
  }
  return <span className="fm-kurz__wert">Keine offenen</span>;
}

function VerjaehrungKurz({ v }: { v: Schemas["KopfVerjaehrung"] }) {
  const fehlt =
    v.fehlt !== null ? (
      <span className="fm-klein">
        {v.fehlt_art ? `${BESTANDTEILART[v.fehlt_art]}: ` : ""}
        {FEHLT_KURZ[v.fehlt]} fehlt. <span className="fm-link">Ergänzen</span>
      </span>
    ) : null;
  if ((v.stand === "berechnet" || v.stand === "ungeklaert") && v.ende) {
    return (
      <>
        <span className="fm-neben fm-neben--eng">
          {v.stand === "ungeklaert" && <Etikett frist>ungeklärt</Etikett>}
          <span className="fm-kurz__wert">
            {v.stand === "ungeklaert" ? "frühestens " : ""}
            {formatiereDatum(v.ende)}
          </span>
          {v.ampel && <Ampel ampel={v.ampel} />}
        </span>
        <span className="fm-klein">
          Frühestes Ende{v.art ? `, ${BESTANDTEILART[v.art]}` : ""}
          {v.tage_bis !== null ? `, ${restTage(v.tage_bis)}` : ""}
        </span>
        {fehlt}
      </>
    );
  }
  if (v.stand === "fehlt") {
    return (
      <>
        <span className="fm-kurz__wert">Nicht berechnet</span>
        {fehlt}
      </>
    );
  }
  if (v.stand === "nicht_berechnet") {
    return (
      <>
        <span className="fm-kurz__wert">Nicht berechnet</span>
        <span className="fm-klein">
          {v.oeffentlich_rechtlich ? "Öffentlich-rechtliche Forderung." : "Siehe die Hinweise."}
        </span>
      </>
    );
  }
  return <span className="fm-kurz__wert">Nichts zu berechnen</span>;
}

function WasFehltKurz({ anzahl }: { anzahl: number | null }) {
  if (anzahl === null) {
    return (
      <>
        <span className="fm-kurz__wert">Nichts</span>
        <span className="fm-klein">Die Akte ist nicht mit Stand übernommen.</span>
      </>
    );
  }
  return (
    <>
      <span className="fm-kurz__wert">{anzahl === 1 ? "1 Angabe" : `${anzahl} Angaben`}</span>
      <span className="fm-klein">
        Übernommen mit Stand, noch nicht vollständig. <span className="fm-link">Anzeigen</span>
      </span>
    </>
  );
}

/**
 * Schriftverkehr im Dialog erfassen. Nach dem Speichern bietet der Dialog an, ihn zusätzlich
 * als Anerkenntnis oder letzte Verfahrenshandlung zu erfassen; erfasst wird das nur auf Klick
 * (E-57).
 */
function NeuerSchriftverkehr({
  akteId,
  gespeichert,
  schliessen,
}: {
  akteId: string;
  gespeichert: () => void;
  schliessen: () => void;
}) {
  const [entwurf, setEntwurf] = useState<Entwurf>(leererEntwurf);
  const [fehler, setFehler] = useState<string | null>(null);
  const [angebot, setAngebot] = useState<{ datum: string; uhrzeit: string | null } | null>(null);
  const [erfasst, setErfasst] = useState<string | null>(null);

  async function speichere(ereignis: FormEvent) {
    ereignis.preventDefault();
    const body = eingabe(entwurf);
    const { error } = await api.POST("/api/verbindlichkeiten/akten/{akte_id}/schriftverkehr", {
      params: { path: { akte_id: akteId } },
      body,
    });
    if (error) {
      setFehler(fehlertext(error));
      return;
    }
    setFehler(null);
    setAngebot({ datum: body.datum, uhrzeit: body.uhrzeit });
    gespeichert();
  }

  async function erfasseZusatz(typ: "anerkenntnis" | "letzte_verfahrenshandlung") {
    if (angebot === null) return;
    const { error } = await api.POST("/api/verbindlichkeiten/akten/{akte_id}/ereignisse", {
      params: { path: { akte_id: akteId } },
      body: { typ, datum: angebot.datum, uhrzeit: angebot.uhrzeit },
    });
    if (error) {
      setFehler(fehlertext(error));
      return;
    }
    setFehler(null);
    setAngebot(null);
    setErfasst(`${EREIGNISTYP[typ]} vom ${formatiereDatum(angebot.datum)} erfasst.`);
    gespeichert();
  }

  if (angebot || erfasst) {
    return (
      <div className="kern-stack">
        {fehler && <Meldung art="danger">{fehler}</Meldung>}
        {angebot && (
          <Meldung art="success">
            Gespeichert. Schriftverkehr wirkt auf keine Berechnung, keine Frist und keine
            Verjährung. War er zugleich ein Anerkenntnis oder die letzte Verfahrenshandlung,
            gehört das als eigenes Ereignis zur Akte:
            <span className="fm-aktionen">
              <button
                type="button"
                className="kern-btn kern-btn--secondary kern-btn--small"
                onClick={() => void erfasseZusatz("anerkenntnis")}
              >
                <span className="kern-label">Als Anerkenntnis erfassen</span>
              </button>
              <button
                type="button"
                className="kern-btn kern-btn--secondary kern-btn--small"
                onClick={() => void erfasseZusatz("letzte_verfahrenshandlung")}
              >
                <span className="kern-label">Als letzte Verfahrenshandlung erfassen</span>
              </button>
            </span>
          </Meldung>
        )}
        {erfasst && <Meldung art="success">{erfasst}</Meldung>}
        <div>
          <button type="button" className="kern-btn kern-btn--primary" onClick={schliessen}>
            <span className="kern-label">Fertig</span>
          </button>
        </div>
      </div>
    );
  }
  return (
    <div className="kern-stack">
      {fehler && <Meldung art="danger">{fehler}</Meldung>}
      <Formular entwurf={entwurf} onEntwurf={setEntwurf} onSpeichern={(e) => void speichere(e)} />
    </div>
  );
}

/** Knöpfe zum Erfassen; jedes Formular öffnet erst auf Klick als Dialog. */
function Knopfleiste({ akte, lade }: { akte: Seite; lade: () => void }) {
  const id = akte.id;
  const geltend = akte.bestandteile.filter((t) => !t.aufgeteilt_am);
  const nachSpeichern = (schliessen: () => void) => () => {
    schliessen();
    lade();
  };
  return (
    <div className="fm-aktionsleiste" role="group" aria-label="Erfassen">
      <Dialogknopf text="Zahlung erfassen" Symbol={Banknote} haupt>
        {(schliessen) => <ZahlungFormular akteId={id} fertig={nachSpeichern(schliessen)} />}
      </Dialogknopf>
      <Dialogknopf text="Ereignis erfassen" Symbol={Flag}>
        {(schliessen) => (
          <EreignisFormular
            akteId={id}
            titel={akte.titel}
            bestandteile={geltend}
            fertig={nachSpeichern(schliessen)}
          />
        )}
      </Dialogknopf>
      <Dialogknopf text="Wiedervorlage anlegen" Symbol={CalendarClock}>
        {(schliessen) => <NeueWiedervorlage akteId={id} fertig={nachSpeichern(schliessen)} />}
      </Dialogknopf>
      <Dialogknopf text="Schriftverkehr eintragen" Symbol={Mail}>
        {(schliessen) => (
          <NeuerSchriftverkehr akteId={id} gespeichert={lade} schliessen={schliessen} />
        )}
      </Dialogknopf>
      <a className="kern-btn kern-btn--secondary" href={`#/akten/${id}/schreiben`}>
        <FilePen aria-hidden="true" className="fm-symbol" />
        <span className="kern-label">Schreiben entwerfen</span>
      </a>
      <Dialogknopf text="Dokument hochladen" Symbol={FileUp}>
        {(schliessen) => (
          <DokumentHochladen
            akteId={id}
            ereignisse={akte.ereignisse}
            fertig={nachSpeichern(schliessen)}
          />
        )}
      </Dialogknopf>
    </div>
  );
}

/** Feld für den Stichtag, erst nach „Anderen Stichtag wählen“. */
function Stichtag({ stichtag, setStichtag }: { stichtag: string; setStichtag: (t: string) => void }) {
  const [offen, setOffen] = useState(false);
  const feld = useRef<HTMLInputElement>(null);
  useEffect(() => {
    if (offen) feld.current?.focus();
  }, [offen]);
  if (!offen) {
    return (
      <button type="button" className="fm-textknopf" onClick={() => setOffen(true)}>
        Anderen Stichtag wählen
      </button>
    );
  }
  return (
    <div className="kern-form-input fm-feld-schmal">
      <label className="kern-label" htmlFor="stichtag">
        Stichtag
      </label>
      <input
        ref={feld}
        id="stichtag"
        type="date"
        className="kern-form-input__input"
        value={stichtag}
        onChange={(e) => e.target.value && setStichtag(e.target.value)}
      />
    </div>
  );
}

/**
 * Scrollt die Leiste nur waagerecht so weit, dass `eintrag` ganz darin liegt. Anders als
 * `scrollIntoView` bewegt das die Seite nicht. Liegt der Eintrag schon darin, bleibt alles.
 */
export function rueckeInSicht(leiste: HTMLElement, eintrag: HTMLElement) {
  const l = leiste.getBoundingClientRect();
  const e = eintrag.getBoundingClientRect();
  if (e.left < l.left) {
    leiste.scrollLeft += e.left - l.left;
  } else if (e.right > l.right) {
    leiste.scrollLeft += e.right - l.right;
  }
}

export function Aktenkopf({
  akte,
  reiter,
  stichtag,
  setStichtag,
  bearbeitbar,
  lade,
  chatknopf,
}: {
  akte: Seite;
  reiter: Reiter;
  stichtag: string;
  setStichtag: (tag: string) => void;
  /** Erfassen erlaubt: Stufe ab „bearbeiten“, Akte nicht irrtümlich geschlossen. */
  bearbeitbar: boolean;
  lade: () => void;
  /** Öffnet und schließt den Chat (Akte.tsx); auch mit „lesen“ da (E-66). */
  chatknopf: ReactNode;
}) {
  const s = akte.status;
  const k = akte.kopf;
  const id = akte.id;
  const behauptet = akte.titel.some((t) => t.nachweis === "behauptet");
  const leiste = useRef<HTMLElement>(null);
  // Beim Laden und bei jedem Wechsel: Der aktive Reiter liegt sichtbar in der Leiste, auch
  // wenn sie in schmalen Fenstern waagerecht scrollt.
  useEffect(() => {
    const aktiv = leiste.current?.querySelector<HTMLElement>("[aria-current='page']");
    if (leiste.current && aktiv) rueckeInSicht(leiste.current, aktiv);
  }, [reiter, id]);
  const hinweise = [...akte.hinweise, ...(s?.hinweise ?? []), ...(s?.warnungen ?? [])];
  const zahl: Partial<Record<Reiter, number>> = {
    verlauf: k.verlauf,
    wiedervorlagen: k.wiedervorlagen.offen,
    dokumente: k.dokumente,
  };
  return (
    <div className="kern-stack fm-aktenkopf-rahmen">
      <div className="fm-neben fm-zwischen fm-pfadzeile">
        <nav className="fm-pfad" aria-label="Pfad">
          <a className="kern-link" href="#/akten">
            Akten
          </a>
          <span aria-hidden="true">/</span>
          <span>{akte.glaeubiger_name}</span>
        </nav>
        {chatknopf}
      </div>
      <section className="fm-karte fm-aktenkopf" aria-labelledby="akte-titel">
        <div className="fm-aktenkopf__oben">
          <div className="fm-aktenkopf__name">
            <span className="fm-monogramm" aria-hidden="true">
              {monogramm(akte.glaeubiger_name)}
            </span>
            <div className="fm-stapel-eng">
              <h1 className="kern-heading-large" id="akte-titel">
                {akte.glaeubiger_name}
              </h1>
              <p className="fm-leise">
                Aktenzeichen des Gläubigers{" "}
                {akte.aktenzeichen.find((z) => z.stelle === "glaeubiger")?.aktenzeichen ?? "–"}
                {` · eröffnet am ${formatiereDatum(akte.eroeffnet_am)}`}
                {akte.verbraucherdarlehen ? " · Verbraucherdarlehen" : ""}
                {akte.oeffentlich_rechtlich ? " · öffentlich-rechtlich" : ""}
                {" · "}
                <a className="kern-link" href={`#/glaeubiger/${akte.glaeubiger_id}`}>
                  Angaben zum Gläubiger
                </a>
              </p>
              <ul className="fm-etiketten" aria-label="Status und Merkmale">
                <li>
                  <Etikett>{s ? STATUS[s.status] : "Status nicht berechenbar"}</Etikett>
                </li>
                {s?.merkmale.map((m) => (
                  <li key={m}>
                    <Etikett>{MERKMAL[m]}</Etikett>
                  </li>
                ))}
                {behauptet && (
                  <li>
                    <Etikett frist>Titel nur behauptet</Etikett>
                  </li>
                )}
              </ul>
            </div>
          </div>
          <div className="fm-aktenkopf__summe">
            <span className="fm-beschriftung">
              Restschuld zum {formatiereDatum(akte.stichtag)}
            </span>
            <span className="fm-kennzahl">
              {akte.berechnung ? formatiereBetrag(akte.berechnung.restschuld) : "nicht berechenbar"}
            </span>
            <Stichtag stichtag={stichtag} setStichtag={setStichtag} />
          </div>
        </div>
        <div className="fm-kurz">
          <Kurzangabe name="Wiedervorlagen" ziel={reiterAdresse(id, "wiedervorlagen")}>
            <WiedervorlagenKurz w={k.wiedervorlagen} />
          </Kurzangabe>
          <Kurzangabe name="Verjährung" ziel={reiterAdresse(id, "forderung", "verjaehrung")}>
            <VerjaehrungKurz v={k.verjaehrung} />
          </Kurzangabe>
          <Kurzangabe name="Was fehlt" ziel={reiterAdresse(id, "ueberblick", "was-fehlt")}>
            <WasFehltKurz anzahl={k.fehlende_angaben} />
          </Kurzangabe>
          {hinweise.length > 0 && (
            <div className="fm-kurz__feld fm-kurz__feld--ganz">
              <span className="fm-beschriftung">
                <TriangleAlert aria-hidden="true" className="fm-symbol fm-frist-farbe" />{" "}
                {hinweise.length === 1 ? "Hinweis" : "Hinweise"}
              </span>
              <ul className="fm-hinweisliste">
                {hinweise.map((h) => (
                  <li key={h}>{h}</li>
                ))}
              </ul>
            </div>
          )}
        </div>
        {bearbeitbar ? (
          <Knopfleiste akte={akte} lade={lade} />
        ) : (
          // Ohne Recht zum Bearbeiten keine Knöpfe; Schreiben als Entwurf gehen auch mit
          // „lesen“ (E-54).
          <p className="fm-klein">
            <a className="kern-link" href={`#/akten/${id}/schreiben`}>
              Schreiben entwerfen
            </a>
          </p>
        )}
      </section>
      <nav ref={leiste} className="fm-reiter" aria-label="Bereiche der Akte">
        {REITER.map((r) => (
          <a
            key={r}
            className="fm-reiter__eintrag"
            href={reiterAdresse(id, r)}
            aria-current={r === reiter ? "page" : undefined}
          >
            {REITERNAME[r]}
            {zahl[r] !== undefined && zahl[r] > 0 && (
              <span className="fm-reiter__zahl">
                {zahl[r]}
                <span className="kern-sr-only">
                  {r === "wiedervorlagen" ? " offen" : zahl[r] === 1 ? " Eintrag" : " Einträge"}
                </span>
              </span>
            )}
          </a>
        ))}
      </nav>
    </div>
  );
}
