// SPDX-License-Identifier: AGPL-3.0-or-later
// Kursabruf einrichten, Wertpapiere zuordnen, Kurse holen (Fachkonzept Kap. 5.7, 11.1; E-73,
// E-75, E-81).
// Standardmäßig aus; jede Person schaltet ihn nur für sich ein, mit ihrem Passwort und ihrem
// eigenen Zugang. Den API-Schlüssel gibt der Server nie zurück.
//
// Suche und „Kurs testen“ senden nur auf Knopfdruck etwas.
import { useCallback, useEffect, useRef, useState, type FormEvent } from "react";

import { api, fehlertext, type Schemas } from "../../kern/api/client";
import { formatiereDatum, formatiereZeitpunkt } from "../../kern/datum";
import { Dialogknopf } from "../../kern/Dialogknopf";
import { Absenden, Auswahl, Knopf, Textfeld } from "../../kern/formular";
import { formatiereBetrag, formatiereZahl } from "../../kern/geld";
import { Meldung } from "../../kern/Meldung";
import { Rueckfrage } from "../../kern/Rueckfrage";
import { useSenden } from "../../kern/senden";
import { Wechselkurshinweis } from "../../kern/Wechselkurshinweis";
import { abruffehler, ohneZustimmung, type Kursabrufstand } from "./abruf";
import { WertpapierAendern } from "./formulare";
import { Depotkopf } from "./Kopf";
import {
  abgerufeneKurse,
  ANZAHL_GEAENDERT,
  KANN_ABWEICHEN,
  NICHT_LESBAR,
  reihenfolge,
  trefferhinweis,
  umrechnungstext,
  vergleichswarnung,
  VORLAEUFIG_UMGERECHNET,
  waehrungstext,
  WECHSELKURSE_EINTRAGEN,
  ZU_WECHSELKURSEN,
} from "./texte";

type Quelle = Schemas["Quellenart"];
type Fundstellen = Schemas["KursFundstellen"];
type Papier = Schemas["KursabrufPapier"];
type Treffer = Schemas["KurstrefferAusgabe"];
type Probe = Schemas["KurstestAusgabe"];
type Ergebnis = Schemas["AbrufAusgabe"];
type Anlass = Schemas["Anlass"];

/** Ohne Vorauswahl: Das Programm bevorzugt keine Quelle. */
const QUELLEN: [Quelle, string][] = [
  ["eodhd", "EODHD"],
  ["eigene", "Eigene Adresse"],
];
const NAME = Object.fromEntries(QUELLEN) as Record<Quelle, string>;
const LEERE_FUNDSTELLEN: Fundstellen = { tag: "", kurs: "", waehrung: "" };

const ANLEIHEN =
  "Anleihen sind vorerst ausgenommen, weil dort Kurse in Prozent gelten. Trage sie von Hand ein oder lies sie aus einer CSV- oder Excel-Datei ein.";

const STAND: Record<Schemas["Abrufstand"], string> = {
  neu: "Neue Kurse",
  aktuell: "Schon aktuell",
  kein_kurs: "Die Quelle nennt keinen aktuellen Kurs",
  ohne_kennung: "Noch nicht zugeordnet",
  anleihe: "Anleihe, kein Abruf",
  fehler: "Nicht abgerufen",
  offen: "Fehlt noch",
  nicht_umgerechnet: "Noch nicht umgerechnet",
  ohne_zustimmung: "Zustimmung zu Wechselkursen fehlt",
  ohne_wechselkurs: "Kein Wechselkurs",
};

function Wechselkurslink() {
  return (
    <a className="kern-link" href={ZU_WECHSELKURSEN}>
      {WECHSELKURSE_EINTRAGEN}
    </a>
  );
}

function Angabe({ name, wert }: { name: string; wert: string }) {
  return (
    <div className="kern-description-list-item">
      <dt className="kern-description-list-item__key">{name}</dt>
      <dd className="kern-description-list-item__value fm-adresse">{wert}</dd>
    </div>
  );
}

// --- Einschalten --------------------------------------------------------------------------------

function Fundstellenfelder({
  wert,
  setWert,
}: {
  wert: Fundstellen;
  setWert: (wert: Fundstellen) => void;
}) {
  return (
    <>
      <p className="kern-body">
        Sag dem Programm, wo die Angaben in der JSON-Antwort stehen. Trenne verschachtelte Felder
        mit einem Punkt; ein Sternchen steht für jeden Eintrag einer Liste.
      </p>
      <Textfeld
        id="k-tag"
        label="Fundstelle des Datums"
        hinweis="Zum Beispiel kurse.*.datum. Das Datum steht dort als JJJJ-MM-TT oder als Unix-Zeit in Sekunden."
        wert={wert.tag}
        setWert={(tag) => setWert({ ...wert, tag })}
        maxLength={200}
      />
      <Textfeld
        id="k-kurs"
        label="Fundstelle des Kurses"
        hinweis="Der Schlusskurs des Tages, nicht um Teilungen oder Ausschüttungen bereinigt. Steht dort null, überspringt das Programm den Tag."
        wert={wert.kurs}
        setWert={(kurs) => setWert({ ...wert, kurs })}
        maxLength={200}
      />
      <Textfeld
        id="k-waehrung"
        label="Fundstelle der Währung"
        hinweis="Dort steht das Kürzel aus drei Buchstaben, etwa EUR oder USD. Kurse in fremder Währung rechnet das Programm in Euro um."
        wert={wert.waehrung}
        setWert={(waehrung) => setWert({ ...wert, waehrung })}
        maxLength={200}
      />
    </>
  );
}

function WasGesendetWird({ ziel, ezb }: { ziel: string | null; ezb: string }) {
  // Kein Live-Bereich: Sonst läse ein Screenreader jede Änderung der Adresse vor.
  return (
    <div className="kern-alert kern-alert--info" role="note" aria-labelledby="k-daten">
      <div className="kern-alert__header">
        <span className="kern-title" id="k-daten">
          Welche Daten wohin gehen
        </span>
      </div>
      <div className="kern-alert__body">
        <p className="kern-body">
          Die Abfrage geht{" "}
          {ziel ? (
            <>
              an <strong className="fm-adresse">{ziel}</strong>
            </>
          ) : (
            "an die Quelle, die du wählst"
          )}
          .
        </p>
        <p className="kern-body">
          Der Anbieter erfährt die Kennung oder die ISIN deiner Wertpapiere, den abgefragten
          Zeitraum und deine IP-Adresse. Stückzahlen und Beträge werden nie gesendet, ein Kürzel
          oder Name nur, wenn du selbst danach suchst.
        </p>
        <p className="kern-body">
          Hast du Wertpapiere mit Kursen in fremder Währung, lädt das Programm Wechselkurse der
          Europäischen Zentralbank (EZB) von <strong className="fm-adresse">{ezb}</strong>. Sie
          erfährt nur deine IP-Adresse, keine Wertpapiere und keine Währung. Vor dem ersten Mal
          fragt dich das Programm.
        </p>
        <p className="kern-body">
          Es gelten die Bedingungen des Anbieters, auch dafür, wie oft du abfragen darfst, was du
          mit den Kursen tun darfst und was er dir berechnet.
        </p>
      </div>
    </div>
  );
}

function Einschalten({
  stand,
  eingeschaltet,
}: {
  stand: Kursabrufstand;
  eingeschaltet: (stand: Kursabrufstand) => void;
}) {
  const [quelle, setQuelle] = useState<Quelle | "">(stand.quelle ?? "");
  const [adresse, setAdresse] = useState(stand.adresse ?? "");
  const [stellen, setStellen] = useState(stand.fundstellen ?? LEERE_FUNDSTELLEN);
  const [schluessel, setSchluessel] = useState("");
  const [passwort, setPasswort] = useState("");
  const [fehler, setFehler] = useState<string | null>(null);
  const [sendet, setSendet] = useState(false);
  const eigene = quelle === "eigene";
  const ziel = eigene
    ? adresse.trim() || null
    : (stand.feste_adressen.find((a) => a.quelle === quelle)?.adresse ?? null);

  async function absenden(ereignis: FormEvent) {
    ereignis.preventDefault();
    if (quelle === "") {
      setFehler("Bitte eine Quelle wählen.");
      return;
    }
    setSendet(true);
    const { data, error } = await api.PUT("/api/depot/kursabruf", {
      body: {
        passwort,
        quelle,
        adresse: eigene ? adresse : null,
        schluessel: schluessel || null,
        fundstellen: eigene ? stellen : null,
      },
    });
    setSendet(false);
    setPasswort("");
    if (!data) {
      setFehler(fehlertext(error));
      return;
    }
    setSchluessel("");
    setFehler(null);
    eingeschaltet(data);
  }

  return (
    <form onSubmit={(e) => void absenden(e)} className="kern-stack">
      <Auswahl
        id="k-quelle"
        label="Quelle"
        werte={QUELLEN}
        wert={quelle}
        setWert={setQuelle}
        leer="Bitte wählen"
      />
      {eigene && (
        <>
          <Textfeld
            id="k-adresse"
            label="Adresse mit Platzhaltern"
            hinweis="Für {isin} und {kennung} setzt das Programm die Angaben des Wertpapiers ein; mindestens eines davon muss vorkommen. Verlangt der Dienst einen Zeitraum, gibt es dafür {von} und {bis} als JJJJ-MM-TT oder {von_unix} und {bis_unix} als Unix-Zeit in Sekunden. Adressen mit http:// gehen nur im eigenen Netz. Einen Dienst auf dem Rechner, auf dem der Finanzmanager läuft, erreichst du über host.docker.internal."
            wert={adresse}
            setWert={setAdresse}
            maxLength={1000}
          />
          <Fundstellenfelder wert={stellen} setWert={setStellen} />
        </>
      )}
      {quelle !== "" && (
        <Textfeld
          id="k-schluessel"
          type="password"
          label="API-Schlüssel"
          optional={eigene}
          hinweis={
            eigene
              ? "Er wird verschlüsselt gespeichert und nie wieder angezeigt. Das Programm sendet ihn im Kopf der Anfrage (Authorization: Bearer) oder dort, wo in der Adresse {schluessel} steht."
              : "Du bekommst ihn beim Anbieter. Er wird verschlüsselt gespeichert und nie wieder angezeigt."
          }
          wert={schluessel}
          setWert={setSchluessel}
          maxLength={4000}
        />
      )}
      <WasGesendetWird ziel={ziel} ezb={stand.ezb_adresse} />
      <div className="kern-form-input">
        <label className="kern-label" htmlFor="k-passwort">
          Dein Passwort für den Finanzmanager
        </label>
        <input
          id="k-passwort"
          type="password"
          className="kern-form-input__input"
          autoComplete="current-password"
          required
          value={passwort}
          onChange={(e) => setPasswort(e.target.value)}
        />
      </div>
      {fehler && <Meldung art="danger">{fehler}</Meldung>}
      <Absenden laeuft={sendet}>
        {stand.eingeschaltet ? "Änderung speichern" : "Kursabruf einschalten"}
      </Absenden>
    </form>
  );
}

function FundstellenFormular({ stand, fertig }: { stand: Kursabrufstand; fertig: () => void }) {
  const [stellen, setStellen] = useState(stand.fundstellen ?? LEERE_FUNDSTELLEN);
  const { fehler, laeuft, sende } = useSenden(fertig);
  return (
    <form
      className="kern-stack"
      onSubmit={(e) => {
        e.preventDefault();
        void sende(api.PUT("/api/depot/kursabruf/fundstellen", { body: stellen }));
      }}
    >
      {fehler && <Meldung art="danger">{fehler}</Meldung>}
      <Fundstellenfelder wert={stellen} setWert={setStellen} />
      <Absenden laeuft={laeuft}>Speichern</Absenden>
    </form>
  );
}

// --- Zuordnung ----------------------------------------------------------------------------------

function Trefferliste({
  treffer,
  waehle,
}: {
  treffer: Treffer[];
  waehle: (kennung: string) => void;
}) {
  if (treffer.length === 0) {
    return (
      <p className="kern-body" role="status">
        Kein Treffer. Suche anders oder gib die Kennung selbst ein.
      </p>
    );
  }
  return (
    <section aria-label="Treffer" className="kern-stack">
      <p className="kern-body" role="status">
        {treffer.length === 1 ? "Ein Treffer." : `${treffer.length} Treffer.`} Wähle den Börsenplatz,
        dessen Kurse du haben willst. {reihenfolge(treffer)}; Kurse in anderen Währungen rechnet das
        Programm um.
      </p>
      <ul className="fm-eintraege">
        {treffer.map((t) => (
          <li key={t.kennung} className="fm-stapel-eng">
            <span className="fm-fett fm-umbruch">{t.name ?? t.kennung}</span>
            <p className="fm-klein fm-leise fm-umbruch">
              {[
                t.kennung,
                t.boersenplatz && `Börsenplatz ${t.boersenplatz}`,
                t.waehrung && waehrungstext(t.waehrung),
                t.isin,
              ]
                .filter(Boolean)
                .join(" · ")}
            </p>
            {trefferhinweis(t) && <p className="kern-body">{trefferhinweis(t)}</p>}
            <div>
              <Knopf onClick={() => waehle(t.kennung)}>{`${t.kennung} wählen`}</Knopf>
            </div>
          </li>
        ))}
      </ul>
    </section>
  );
}

function Probeanzeige({ probe }: { probe: Probe }) {
  const { umrechnung } = probe;
  return (
    <section aria-label="Ergebnis des Tests" className="kern-stack" role="status">
      <dl className="kern-description-list">
        <Angabe name="Name" wert={probe.name ?? "nennt die Quelle nicht"} />
        <Angabe name="Börsenplatz" wert={probe.boersenplatz ?? "nennt die Quelle nicht"} />
        <Angabe name="Währung" wert={waehrungstext(probe.waehrung)} />
        {probe.tag !== null && <Angabe name="Datum" wert={formatiereDatum(probe.tag)} />}
        {probe.kurs !== null && (
          <Angabe
            name="Kurs"
            wert={[formatiereBetrag(probe.kurs), umrechnung && umrechnungstext(umrechnung)]
              .filter(Boolean)
              .join(" · ")}
          />
        )}
        {umrechnung && (
          <Angabe
            name="Wechselkurs"
            wert={`1 € = ${formatiereZahl(umrechnung.referenzkurs)} ${umrechnung.waehrung === "GBX" ? "GBP" : umrechnung.waehrung}`}
          />
        )}
      </dl>
      {umrechnung && (
        <p className="kern-body">
          {umrechnung.vorlaeufig && `${VORLAEUFIG_UMGERECHNET} `}
          {KANN_ABWEICHEN}
        </p>
      )}
      {umrechnung?.waehrung === "GBP" && (
        <p className="kern-body">
          Kurse aus London stehen oft in Pence. Ist dieser Kurs rund hundertmal so hoch wie in der
          App deiner Bank, nimm eine andere Kennung.
        </p>
      )}
    </section>
  );
}

type AbgerufeneKurse = Schemas["AbgerufeneKurseAusgabe"];

/** Mit einer anderen Zuordnung fragt der Server, was mit den abgerufenen Kursen geschieht (E-81). */
function Kursfrage({
  abgerufen,
  geaendert,
  gesperrt,
  antworte,
  zurueck,
}: {
  abgerufen: AbgerufeneKurse;
  /** Seit der letzten Frage hat sich ihre Zahl geändert. */
  geaendert: boolean;
  gesperrt: boolean;
  antworte: (entfernen: boolean) => void;
  zurueck: () => void;
}) {
  const feld = useRef<HTMLDivElement>(null);
  useEffect(() => feld.current?.focus(), [abgerufen]);
  return (
    <div
      ref={feld}
      tabIndex={-1}
      className="kern-stack"
      role="group"
      aria-label="Andere Zuordnung"
    >
      {geaendert && <Meldung art="warning">{ANZAHL_GEAENDERT}</Meldung>}
      <p className="kern-body">
        Eine andere Kennung, Währung oder Quelle kann heißen: ein anderes Papier. Zur bisherigen
        Zuordnung {abgerufen.kurse === 1 ? "gehört" : "gehören"} {abgerufeneKurse(abgerufen)}. Soll
        das Programm sie entfernen? Kurse von Hand und aus Dateien bleiben immer, ebenso Vorgänge,
        Sparpläne und Kürzel.
      </p>
      <div className="fm-aktionen">
        <Knopf art="secondary" gesperrt={gesperrt} onClick={() => antworte(true)}>
          Entfernen und speichern
        </Knopf>
        <Knopf art="secondary" gesperrt={gesperrt} onClick={() => antworte(false)}>
          Behalten und speichern
        </Knopf>
        <Knopf gesperrt={gesperrt} onClick={zurueck}>
          Abbrechen
        </Knopf>
      </div>
    </div>
  );
}

function Zuordnung({
  papier,
  stand,
  lade,
  fertig,
}: {
  papier: Papier;
  stand: Kursabrufstand;
  lade: () => Promise<void>;
  fertig: () => void;
}) {
  const [kennung, setKennung] = useState(papier.kennung ?? "");
  const [treffer, setTreffer] = useState<Treffer[] | null>(null);
  const [getestet, setGetestet] = useState<{ kennung: string; probe: Probe } | null>(null);
  const [laeuft, setLaeuft] = useState<"suche" | "test" | "speichern" | null>(null);
  const [fehler, setFehler] = useState<string | null>(null);
  const [frage, setFrage] = useState<{ abgerufen: AbgerufeneKurse; geaendert: boolean } | null>(
    null,
  );
  const [begriff, setBegriff] = useState("");
  const [aendern, setAendern] = useState(false);
  const fenster = useRef<HTMLDivElement>(null);
  const gewechselt = useRef(false);
  useEffect(() => {
    // Der gedrückte Knopf ist nach dem Wechsel weg; der Fokus bleibt im Fenster.
    if (gewechselt.current) fenster.current?.focus();
    gewechselt.current = true;
  }, [aendern, frage === null]);
  const gesperrt = laeuft !== null;
  const passt = getestet?.kennung === kennung.trim() ? getestet : null;
  const erfolgreich = passt !== null && passt.probe.kurs !== null;
  // Ohne Kennung gibt es nur etwas zu speichern, wenn die Quelle eine andere Währung nennt.
  const kannSpeichern =
    stand.braucht_kennung ||
    (passt !== null && passt.probe.waehrung !== (papier.waehrung ?? "EUR"));

  async function suche(gesucht: string) {
    setLaeuft("suche");
    const { data, error } = await api.POST("/api/depot/kursabruf/suche", {
      body: { begriff: gesucht, wertpapier_id: papier.wertpapier_id },
    });
    setLaeuft(null);
    setTreffer(data ?? null);
    setFehler(data ? null : fehlertext(error));
  }

  async function teste() {
    const gefragt = kennung.trim();
    setLaeuft("test");
    const { data, error } = await api.POST("/api/depot/kursabruf/test", {
      body: { wertpapier_id: papier.wertpapier_id, kennung: gefragt || null },
    });
    setLaeuft(null);
    setGetestet(data ? { kennung: gefragt, probe: data } : null);
    setFehler(data ? null : fehlertext(error));
  }

  async function speichere(entfernen: boolean | null) {
    if (!passt) return;
    const { name, boersenplatz, waehrung } = passt.probe;
    const body = { kennung: passt.kennung || null, waehrung, name, boersenplatz };
    const abgerufene =
      frage !== null && entfernen !== null ? { entfernen, kurse: frage.abgerufen.kurse } : null;
    setLaeuft("speichern");
    const { data, error } = await api.PUT("/api/depot/kursabruf/kennungen/{wertpapier_id}", {
      params: { path: { wertpapier_id: papier.wertpapier_id } },
      body: abgerufene ? { ...body, abgerufene } : body,
    });
    setLaeuft(null);
    setFehler(data ? null : fehlertext(error));
    if (data?.abgerufen) setFrage({ abgerufen: data.abgerufen, geaendert: abgerufene !== null });
    else setFrage(null);
    if (data?.gespeichert) fertig();
  }

  if (frage) {
    return (
      <Kursfrage
        {...frage}
        gesperrt={gesperrt}
        antworte={(entfernen) => void speichere(entfernen)}
        zurueck={() => setFrage(null)}
      />
    );
  }
  if (aendern) {
    return (
      <div ref={fenster} tabIndex={-1} className="kern-stack">
        <WertpapierAendern
          wertpapierId={papier.wertpapier_id}
          fertig={(entfernt) => {
            // Treffer und Test gehören zur bisherigen ISIN, eine entfernte Kennung auch.
            setTreffer(null);
            setGetestet(null);
            setFehler(null);
            if (entfernt && kennung.trim() === papier.kennung) setKennung("");
            void lade().then(() => setAendern(false));
          }}
        />
        <div>
          <Knopf onClick={() => setAendern(false)}>Nicht ändern</Knopf>
        </div>
      </div>
    );
  }
  const aendereWertpapier = (
    <div>
      <Knopf gesperrt={gesperrt} onClick={() => setAendern(true)}>
        Wertpapier ändern
      </Knopf>
    </div>
  );
  const vergleich = passt && vergleichswarnung(passt.probe);

  return (
    <div ref={fenster} tabIndex={-1} className="kern-stack">
      {!passt?.probe.andere_isin && aendereWertpapier}
      {stand.kann_suchen && (
        <form
          className="kern-stack"
          aria-label="Bei der Quelle suchen"
          onSubmit={(e) => {
            e.preventDefault();
            void suche(begriff);
          }}
        >
          <p className="kern-body">
            Die Suche sendet entweder die ISIN {papier.isin} oder genau das, was du ins Suchfeld
            schreibst, an deine Quelle. Jede Suche und jeder Test zählt dort als Abfrage.
          </p>
          <div>
            <Knopf art="secondary" gesperrt={gesperrt} onClick={() => void suche(papier.isin)}>
              {laeuft === "suche" ? "Wird gesucht …" : "Über die ISIN suchen"}
            </Knopf>
          </div>
          <Textfeld
            id="k-begriff"
            label="Kürzel oder Name"
            wert={begriff}
            setWert={setBegriff}
            maxLength={100}
          />
          <div>
            <button type="submit" className="kern-btn kern-btn--secondary" disabled={gesperrt}>
              <span className="kern-label">Nach Kürzel oder Namen suchen</span>
            </button>
          </div>
          {treffer && (
            <Trefferliste
              treffer={treffer}
              waehle={(gewaehlt) => {
                setKennung(gewaehlt);
                setGetestet(null);
              }}
            />
          )}
        </form>
      )}
      <form
        className="kern-stack"
        aria-label="Kurs testen"
        onSubmit={(e) => {
          e.preventDefault();
          void teste();
        }}
      >
        {stand.braucht_kennung ? (
          <Textfeld
            id="k-kennung"
            label="Kennung bei der Quelle"
            hinweis={
              stand.quelle === "eodhd"
                ? "Kürzel und Börse mit einem Punkt dazwischen, etwa ABCD.XY."
                : "Sie steht in der Adresse an der Stelle von {kennung}."
            }
            wert={kennung}
            setWert={setKennung}
            maxLength={100}
          />
        ) : (
          <p className="kern-body">
            Deine Adresse findet das Wertpapier über die ISIN {papier.isin}. Eine Zuordnung braucht es
            nur bei Kursen in fremder Währung: Dann speicherst du nach dem Test die Währung.
          </p>
        )}
        {fehler && <Meldung art="danger">{fehler}</Meldung>}
        {passt && <Probeanzeige probe={passt.probe} />}
        {passt?.probe.andere_isin && (
          <>
            <Meldung art="warning">
              Die Quelle nennt zu dieser Kennung eine andere ISIN. Prüfe, ob es dasselbe Wertpapier
              ist. Stimmt die ISIN im Programm nicht, ändere hier das Wertpapier.
            </Meldung>
            {aendereWertpapier}
          </>
        )}
        {vergleich && <Meldung art="warning">{vergleich}</Meldung>}
        {passt?.probe.ohne_wechselkurs && (
          <Meldung art="warning">
            {passt.probe.ohne_wechselkurs} <Wechselkurslink />
          </Meldung>
        )}
        {passt?.probe.zustimmung_noetig && (
          <Wechselkurshinweis adresse={stand.ezb_adresse} zugestimmt={() => void teste()} />
        )}
        <div className="fm-aktionen">
          <button type="submit" className="kern-btn kern-btn--secondary" disabled={gesperrt}>
            <span className="kern-label">
              {laeuft === "test" ? "Kurs wird getestet …" : "Kurs testen"}
            </span>
          </button>
          {kannSpeichern && (
            <button
              type="button"
              className="kern-btn kern-btn--primary"
              disabled={gesperrt || !erfolgreich}
              onClick={() => void speichere(null)}
            >
              <span className="kern-label">
                {vergleich
                  ? "Trotzdem speichern"
                  : stand.braucht_kennung
                    ? "Zuordnung speichern"
                    : "Währung speichern"}
              </span>
            </button>
          )}
        </div>
        {kannSpeichern && !erfolgreich && (
          <p className="fm-klein fm-leise">Speichern geht nach einem erfolgreichen Test.</p>
        )}
      </form>
    </div>
  );
}

function Zuordnungen({
  stand,
  lade,
  melde,
}: {
  stand: Kursabrufstand;
  lade: () => Promise<void>;
  melde: (fehler: string | null) => void;
}) {
  return (
    <section className="kern-stack" aria-labelledby="k-zuordnung">
      <h2 className="kern-heading-medium" id="k-zuordnung">
        Deine Wertpapiere
      </h2>
      <p className="kern-body">
        {stand.papiere.length === 0
          ? "Noch kein Wertpapier mit Bestand. Abgerufen wird nur, was in einem Depot liegt."
          : stand.braucht_kennung
            ? "Ordne jedem Wertpapier seine Kennung bei der Quelle zu. Abgerufen wird nur, was in einem Depot liegt."
            : "Deine Adresse findet die Wertpapiere über ihre ISIN. Abgerufen wird nur, was in einem Depot liegt."}
      </p>
      {stand.papiere.some((p) => p.anleihe) && <p className="kern-body">{ANLEIHEN}</p>}
      <ul className="fm-eintraege">
        {stand.papiere.map((p) => {
          const name = p.name ?? NICHT_LESBAR;
          const zuordnung = p.anleihe
            ? "Anleihe, kein Abruf"
            : p.kennung !== null
              ? `Kennung ${p.kennung}`
              : stand.braucht_kennung && "Noch nicht zugeordnet";
          return (
            <li key={p.wertpapier_id} className="fm-stapel-eng">
              <span className="fm-fett fm-umbruch">{name}</span>
              <p className="fm-klein fm-leise fm-umbruch">
                {[
                  p.isin,
                  zuordnung,
                  p.kennung !== null && p.kennung_name,
                  p.kennung !== null && p.boersenplatz && `Börsenplatz ${p.boersenplatz}`,
                  p.waehrung !== null &&
                    p.waehrung !== "EUR" &&
                    `Kurse in ${waehrungstext(p.waehrung)}`,
                ]
                  .filter(Boolean)
                  .join(" · ")}
              </p>
              {!p.anleihe && !stand.nicht_lesbar && (
                <div className="fm-aktionen">
                  <Dialogknopf
                    text={
                      !stand.braucht_kennung
                        ? "Kurs testen"
                        : p.kennung === null
                          ? "Zuordnen"
                          : "Zuordnung ändern"
                    }
                    titel={`${stand.braucht_kennung ? "Zuordnen" : "Kurs testen"}: ${name}`}
                    klein
                  >
                    {(schliessen) => (
                      <Zuordnung
                        papier={p}
                        stand={stand}
                        lade={lade}
                        fertig={() => {
                          schliessen();
                          void lade();
                        }}
                      />
                    )}
                  </Dialogknopf>
                  {p.waehrung !== null && (
                    <Rueckfrage
                      text="Zuordnung löschen"
                      frage={
                        stand.braucht_kennung
                          ? "Für dieses Wertpapier wird danach nichts mehr abgerufen. Seine Kurse bleiben."
                          : "Danach erwartet das Programm für dieses Wertpapier Kurse in Euro. Seine Kurse bleiben."
                      }
                      ja="Ja, löschen"
                      tue={async () => {
                        const { error } = await api.DELETE(
                          "/api/depot/kursabruf/kennungen/{wertpapier_id}",
                          { params: { path: { wertpapier_id: p.wertpapier_id } } },
                        );
                        melde(error ? fehlertext(error) : null);
                        await lade();
                      }}
                    />
                  )}
                </div>
              )}
            </li>
          );
        })}
      </ul>
    </section>
  );
}

// --- Abrufen ------------------------------------------------------------------------------------

function Abrufergebnis({ ergebnis }: { ergebnis: Ergebnis }) {
  const { neue_kurse: neu, verworfen, unlesbar, papiere, meldung, ezb_meldung } = ergebnis;
  const wartet = papiere.some((p) => p.stand === "nicht_umgerechnet");
  const fehlt = papiere.filter((p) => ["offen", "fehler", "ohne_wechselkurs"].includes(p.stand)).length;
  const kurse = neu === 0 ? "Keine neuen Kurse." : neu === 1 ? "Ein neuer Kurs." : `${neu} neue Kurse.`;
  return (
    <section aria-label="Ergebnis des Abrufs" className="kern-stack">
      <Meldung art={meldung !== null || wartet || fehlt > 0 ? "warning" : "success"}>
        {meldung !== null && `${meldung} Der Abruf hat angehalten. `}
        {kurse}
        {fehlt > 0 &&
          ` ${fehlt === 1 ? "Für ein Wertpapier fehlen" : `Für ${fehlt} Wertpapiere fehlen`} neue Kurse; der letzte Kurs bleibt mit seinem Datum stehen.`}
        {ezb_meldung !== null && ` ${ezb_meldung}`}
        {wartet &&
          " Geholte Kurse in fremder Währung sind gespeichert; der nächste Abruf rechnet sie um."}
        {verworfen > 0 &&
          ` Verworfen: ${verworfen === 1 ? "ein Kurs" : `${verworfen} Kurse`} aus der Zukunft oder nicht größer als null.`}
        {unlesbar > 0 &&
          ` Übersprungen: ${unlesbar === 1 ? "ein Eintrag" : `${unlesbar} Einträge`} ohne lesbares Datum oder Kurs.`}
      </Meldung>
      <ul className="fm-eintraege">
        {papiere.map((p) => (
          <li key={p.wertpapier_id} className="fm-stapel-eng">
            <div className="fm-neben fm-zwischen">
              <span className="fm-umbruch">{p.name}</span>
              <span className="fm-fett">{STAND[p.stand]}</span>
            </div>
            {p.meldung && (
              <p className="kern-body">
                {p.meldung} {p.stand === "ohne_wechselkurs" && <Wechselkurslink />}
              </p>
            )}
          </li>
        ))}
      </ul>
    </section>
  );
}

function Abrufen({ stand, lade }: { stand: Kursabrufstand; lade: () => Promise<void> }) {
  const [laeuft, setLaeuft] = useState(false);
  const [fehler, setFehler] = useState<string | null>(null);
  const [ergebnis, setErgebnis] = useState<Ergebnis | null>(null);
  const letzterFehler = abruffehler(stand);

  async function rufeAb(anlass: Anlass) {
    setLaeuft(true);
    setErgebnis(null);
    const { data, error } = await api.POST("/api/depot/kursabruf", { body: { anlass } });
    setLaeuft(false);
    setErgebnis(data ?? null);
    setFehler(data ? null : fehlertext(error));
    await lade();
  }

  return (
    <section className="kern-stack" aria-labelledby="k-abruf">
      <h2 className="kern-heading-medium" id="k-abruf">
        Kurse abrufen
      </h2>
      <p className="kern-body">
        Das Programm holt Tagesschlusskurse, wenn du das Depot an einem Tag zum ersten Mal öffnest.
        Ein Kurs von Hand oder aus einer Datei wird dabei nie überschrieben. Ein Kurs vom Tag des
        Abrufs ist vorläufig; der nächste Abruf fragt ihn noch einmal ab.
      </p>
      {stand.papiere.some((p) => p.waehrung !== null && p.waehrung !== "EUR") && (
        <p className="kern-body">
          Kurse in fremder Währung rechnet das Programm mit den Referenzkursen der Europäischen
          Zentralbank (EZB) in Euro um. {KANN_ABWEICHEN}
        </p>
      )}
      <p className="fm-klein fm-leise">
        {stand.letzter
          ? `Zuletzt abgerufen: ${formatiereZeitpunkt(stand.letzter.am)}.`
          : "Noch nicht abgerufen."}
      </p>
      {!ergebnis && !laeuft && letzterFehler && <Meldung art="warning">{letzterFehler}</Meldung>}
      <div className="fm-aktionsleiste">
        <button
          type="button"
          className="kern-btn kern-btn--primary"
          disabled={laeuft}
          onClick={() => void rufeAb("knopf")}
        >
          <span className="kern-label">
            {laeuft ? "Kurse werden abgerufen …" : "Kurse jetzt abrufen"}
          </span>
        </button>
        {!laeuft && (
          <Rueckfrage
            text="Ältere Kurse nachladen"
            frage="Das holt einmalig die Kurse seit dem ersten Vorgang, soweit dein Tarif es hergibt. Es kostet je Wertpapier mindestens eine Abfrage."
            ja="Ja, nachladen"
            tue={() => rufeAb("nachladen")}
          />
        )}
      </div>
      {fehler && <Meldung art="danger">{fehler}</Meldung>}
      {ergebnis && <Abrufergebnis ergebnis={ergebnis} />}
    </section>
  );
}

// --- Seite --------------------------------------------------------------------------------------

export function Kursabruf() {
  const [stand, setStand] = useState<Kursabrufstand | null>(null);
  const [aendern, setAendern] = useState(false);
  const [fehler, setFehler] = useState<string | null>(null);
  const [erfolg, setErfolg] = useState<string | null>(null);
  const lade = useCallback(async () => {
    const { data, error } = await api.GET("/api/depot/kursabruf");
    if (data) setStand(data);
    else setFehler(fehlertext(error));
  }, []);
  useEffect(() => void lade(), [lade]);

  async function entferne() {
    const { error, response } = await api.DELETE("/api/depot/kursabruf");
    if (error || !response.ok) {
      setFehler(fehlertext(error));
      return;
    }
    setAendern(false);
    setFehler(null);
    setErfolg("Der Kursabruf ist aus. Schlüssel und Einstellungen sind gelöscht, Kurse bleiben.");
    await lade();
  }

  const an = stand?.eingeschaltet === true && stand.quelle != null;
  return (
    <article className="kern-stack fm-reiterinhalt">
      <Depotkopf aktiv="#/depot/kursabruf" />
      {fehler && <Meldung art="danger">{fehler}</Meldung>}
      {erfolg && <Meldung art="success">{erfolg}</Meldung>}
      {stand === null && !fehler && <p className="kern-body">Lädt …</p>}
      {an && ohneZustimmung(stand) > 0 && (
        <Wechselkurshinweis adresse={stand.ezb_adresse} zugestimmt={() => void lade()} />
      )}
      {an && !stand.nicht_lesbar && <Abrufen stand={stand} lade={lade} />}
      {an && <Zuordnungen stand={stand} lade={lade} melde={setFehler} />}
      {stand && (
        <section className="kern-stack" aria-labelledby="k-einrichtung">
          <h2 className="kern-heading-medium" id="k-einrichtung">
            Einrichtung
          </h2>
          {!an && (
            <>
              <p className="kern-body">
                Der Kursabruf ist aus. Du kannst ihn für dich einschalten und Tagesschlusskurse bei
                einer Quelle deiner Wahl holen, über deinen eigenen Zugang. Kurse von Hand und aus
                einer CSV- oder Excel-Datei gehen weiterhin ohne ihn.
              </p>
              <p className="kern-body">{ANLEIHEN}</p>
            </>
          )}
          {an && stand.quelle && (
            <>
              {stand.nicht_lesbar && (
                <Meldung art="warning">
                  Der gespeicherte Zugang ist nicht lesbar. Schalte den Kursabruf aus und richte ihn
                  neu ein.
                </Meldung>
              )}
              <dl className="kern-description-list">
                <Angabe name="Quelle" wert={NAME[stand.quelle]} />
                <Angabe
                  name="Adresse"
                  wert={
                    stand.adresse ??
                    stand.feste_adressen.find((a) => a.quelle === stand.quelle)?.adresse ??
                    NICHT_LESBAR
                  }
                />
                <Angabe
                  name="API-Schlüssel"
                  wert={stand.schluessel_gespeichert ? "gespeichert" : "keiner"}
                />
                {stand.seit && (
                  <Angabe name="Eingeschaltet seit" wert={formatiereZeitpunkt(stand.seit)} />
                )}
              </dl>
              <div className="fm-aktionen">
                {stand.fundstellen && (
                  <Dialogknopf text="Fundstellen ändern" klein>
                    {(schliessen) => (
                      <FundstellenFormular
                        stand={stand}
                        fertig={() => {
                          schliessen();
                          void lade();
                        }}
                      />
                    )}
                  </Dialogknopf>
                )}
                <Knopf onClick={() => setAendern(!aendern)}>
                  {aendern ? "Nicht ändern" : "Quelle oder Schlüssel ändern"}
                </Knopf>
                <Rueckfrage
                  text="Kursabruf ausschalten"
                  frage="Schlüssel und Einstellungen werden gelöscht. Kurse und Zuordnungen bleiben."
                  ja="Ja, ausschalten"
                  tue={entferne}
                />
              </div>
            </>
          )}
          {(!an || aendern) && (
            <Einschalten
              stand={stand}
              eingeschaltet={(neu) => {
                setErfolg(
                  stand.eingeschaltet
                    ? "Die Änderung ist gespeichert."
                    : neu.braucht_kennung
                      ? "Der Kursabruf ist eingeschaltet. Ordne jetzt deine Wertpapiere zu."
                      : "Der Kursabruf ist eingeschaltet.",
                );
                setFehler(null);
                setStand(neu);
                setAendern(false);
              }}
            />
          )}
        </section>
      )}
    </article>
  );
}
