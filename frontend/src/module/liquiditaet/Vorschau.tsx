// SPDX-License-Identifier: AGPL-3.0-or-later
// Vorschau über zwölf volle Monate und „Was wäre, wenn“ (Fachkonzept Kap. 5.6, E-69). Gerechnet
// wird im Backend; die Seite zeigt das Ergebnis und rät zu nichts (Kap. 1.2).
import { useCallback, useEffect, useState, type FormEvent } from "react";

import { api, fehlertext } from "../../kern/api/client";
import { formatiereDatum } from "../../kern/datum";
import { Dialogknopf } from "../../kern/Dialogknopf";
import { Absenden, Knopf, Mehrzeilig, Textfeld } from "../../kern/formular";
import { betragAusEingabe, formatiereBetrag, istNull } from "../../kern/geld";
import { Meldung } from "../../kern/Meldung";
import { Verlaufslinie } from "../../kern/Verlaufslinie";
import { Einstellungen } from "./Einstellungen";
import { Liquiditaetskopf } from "./Liquiditaetskopf";
import { PostenFormular } from "./PostenFormular";
import { STARTBESTAND_UNKLAR, type Vorschau as Ergebnis, type Zusatz } from "./texte";
import { UnklarerStand } from "./UnklarerStand";
import { useZahlung, Zahlungsfelder } from "./Zahlungsfelder";

const ZAHL = "kern-table__cell kern-table__cell--numeric fm-betrag";
const MONAT = new Intl.DateTimeFormat("de-DE", {
  month: "short",
  year: "numeric",
  timeZone: "UTC",
});
const MONAT_KURZ = new Intl.DateTimeFormat("de-DE", { month: "short", timeZone: "UTC" });
const NOTIZ_LAENGE = 20_000;

const monatsname = (m: Ergebnis["monate"][number]) =>
  `${m.voll ? "" : "Rest "}${MONAT.format(new Date(`${m.von}T00:00:00Z`))}`;
const negativ = (betrag: string) => betrag.startsWith("-");

/** Zeilen der Zusammenfassung: Name, Wert daraus. */
function zeilen(v: Ergebnis): [string, (x: Ergebnis) => string][] {
  return [
    ["Frei je Monat im Durchschnitt", (x) => formatiereBetrag(x.frei_je_monat)],
    ["Niedrigster Stand", (x) => formatiereBetrag(x.niedrigster.betrag)],
    ["Erreicht am", (x) => formatiereDatum(x.niedrigster.tag)],
    ...(istNull(v.puffer)
      ? []
      : [
          [
            `Niedrigster Stand abzüglich Puffer (${formatiereBetrag(v.puffer)})`,
            (x: Ergebnis) => formatiereBetrag(x.niedrigster_ohne_puffer),
          ] as [string, (x: Ergebnis) => string],
        ]),
  ];
}

function Zusammenfassung({ v, mit = null }: { v: Ergebnis; mit?: Ergebnis | null }) {
  return (
    <div className="kern-table-responsive">
      <table className="kern-table kern-table--small">
        <caption className="kern-sr-only">
          {mit ? "Ergebnis ohne und mit der Zahlung" : "Ergebnis der Vorschau"}
        </caption>
        {mit && (
          <thead className="kern-table__header">
            <tr>
              <td />
              <th scope="col" className="kern-table__header--numeric">
                Bisher
              </th>
              <th scope="col" className="kern-table__header--numeric">
                Mit der Zahlung
              </th>
            </tr>
          </thead>
        )}
        <tbody className="kern-table__body">
          {zeilen(v).map(([name, wert]) => (
            <tr key={name}>
              <th scope="row" className="kern-table__cell">
                {name}
              </th>
              <td className={ZAHL}>{wert(v)}</td>
              {mit && <td className={`${ZAHL} fm-fett`}>{wert(mit)}</td>}
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}

function reicht(v: Ergebnis): string {
  if (negativ(v.niedrigster.betrag))
    return `Das Geld reicht nach dieser Rechnung nicht durchgehend. Am ${formatiereDatum(
      v.niedrigster.tag,
    )} fehlt am meisten.`;
  if (negativ(v.niedrigster_ohne_puffer))
    return "Das Geld reicht nach dieser Rechnung nur, wenn du an den Puffer gehst.";
  return "Das Geld reicht nach dieser Rechnung in allen Monaten.";
}

function Hinweise({ v }: { v: Ergebnis }) {
  return (
    <>
      {v.ohne_startbestand && (
        <p className="kern-body">
          Ohne Startbestand rechnet die Vorschau ab 0 €. Wähle unter „Grundlagen“ deine Konten oder
          trage einen Betrag ein.
        </p>
      )}
      {v.startbestand_unklar && <UnklarerStand {...v.startbestand_unklar} />}
      {v.fehlende_bestaende > 0 && (
        <Meldung art="warning">
          Ein gewähltes Konto gibt es nicht mehr. Es fehlt im Startbestand. Prüfe die Grundlagen.
        </Meldung>
      )}
      {v.bestaende_ohne_kurs > 0 && (
        <Meldung art="warning">
          {v.bestaende_ohne_kurs === 1
            ? "Für ein gewähltes Konto in fremder Währung fehlt der Wechselkurs. Es fehlt"
            : `Für ${v.bestaende_ohne_kurs} gewählte Konten in fremder Währung fehlt der Wechselkurs. Sie fehlen`}{" "}
          im Startbestand. Unter „Konten“ kannst du einen Kurs eintragen.
        </Meldung>
      )}
      {v.doppelungen.length > 0 && (
        <Meldung art="info">
          Vielleicht zählt eine Zahlung doppelt, die Beträge sind gleich:{" "}
          {v.doppelungen.map((d) => `„${d.posten}“ und „${d.herkunft}“ (${d.quelle})`).join("; ")}.
          Ist es dieselbe, lösche den Posten oder schalte die Quelle unter „Grundlagen“ aus.
        </Meldung>
      )}
    </>
  );
}

function StandAusErgebnis({ v, fertig }: { v: Ergebnis; fertig: () => void }) {
  const [einmalsumme, setEinmalsumme] = useState("");
  const [notiz, setNotiz] = useState(
    `Aus der Vorschau vom ${formatiereDatum(v.stichtag)}:\n${zeilen(v)
      .map(([name, wert]) => `${name}: ${wert(v)}`)
      .join("\n")}${v.startbestand_unklar ? `\n${STARTBESTAND_UNKLAR}` : ""}`,
  );
  const [fehler, setFehler] = useState<string | null>(null);
  async function absenden(ereignis: FormEvent) {
    ereignis.preventDefault();
    const text = einmalsumme.trim() === "" ? null : betragAusEingabe(einmalsumme);
    if (text === null && einmalsumme.trim() !== "") {
      setFehler("Die Einmalsumme ist ungültig, etwa 1.500,00.");
      return;
    }
    const { error } = await api.POST("/api/liquiditaet/staende", {
      body: { stichtag: v.stichtag, einmalsumme: text, notiz },
    });
    if (error) setFehler(fehlertext(error));
    else fertig();
  }
  return (
    <form className="kern-stack" onSubmit={(e) => void absenden(e)} aria-label="Stand">
      {fehler && <Meldung art="danger">{fehler}</Meldung>}
      <p className="kern-body">
        Hält das Ergebnis als Stand zum {formatiereDatum(v.stichtag)} fest. Alle Angaben kannst du
        unter „Stände“ ändern.
      </p>
      <Textfeld
        id="se-summe"
        label="Verfügbare Einmalsumme in Euro"
        hinweis="Was du auf einmal zahlen könntest. Das legst du selbst fest."
        optional
        betrag
        wert={einmalsumme}
        setWert={setEinmalsumme}
      />
      <Mehrzeilig
        id="se-notiz"
        label="Notiz"
        wert={notiz}
        setWert={setNotiz}
        maxLength={NOTIZ_LAENGE}
      />
      <Absenden>Speichern</Absenden>
    </form>
  );
}

type Rechnung = { zusatz: Zusatz; mit: Ergebnis };

function WasWaereWenn({
  v,
  rechnung,
  setRechnung,
  uebernommen,
}: {
  v: Ergebnis;
  rechnung: Rechnung | null;
  setRechnung: (r: Rechnung | null) => void;
  uebernommen: () => void;
}) {
  const zahlung = useZahlung(null);
  const [fehler, setFehler] = useState<string | null>(null);
  async function absenden(ereignis: FormEvent) {
    ereignis.preventDefault();
    const zusatz = zahlung.lies();
    if (typeof zusatz === "string") {
      setFehler(zusatz);
      return;
    }
    const { data, error } = await api.POST("/api/liquiditaet/vorschau/was-waere-wenn", {
      body: zusatz,
    });
    setFehler(data ? null : fehlertext(error));
    if (data) setRechnung({ zusatz, mit: data });
  }
  return (
    <section aria-labelledby="v-wenn" className="kern-stack">
      <h2 className="kern-heading-medium" id="v-wenn">
        Was wäre, wenn
      </h2>
      <p className="kern-body">
        Gib eine zusätzliche Rate oder Einmalzahlung ein und sieh, was sie ändert. Gespeichert wird
        nichts.
      </p>
      <form className="kern-stack" onSubmit={(e) => void absenden(e)} aria-label="Was wäre, wenn">
        {fehler && <Meldung art="danger">{fehler}</Meldung>}
        <div className="fm-feldgruppe">
          <Zahlungsfelder id="w" felder={zahlung.felder} kurz />
        </div>
        <Absenden>Ausrechnen</Absenden>
      </form>
      {rechnung && (
        <div className="kern-stack" role="status">
          <Zusammenfassung v={v} mit={rechnung.mit} />
          <p className="kern-body">{reicht(rechnung.mit)}</p>
          {rechnung.mit.hinweis && <p className="kern-body">{rechnung.mit.hinweis}</p>}
          <div className="fm-aktionen">
            <Dialogknopf text="Als Posten speichern">
              {(schliessen) => (
                <PostenFormular
                  vorlage={rechnung.zusatz}
                  fertig={() => {
                    schliessen();
                    uebernommen();
                  }}
                />
              )}
            </Dialogknopf>
            <Knopf onClick={() => setRechnung(null)}>Verwerfen</Knopf>
          </div>
        </div>
      )}
    </section>
  );
}

function Monate({ v, mit }: { v: Ergebnis; mit: Ergebnis | null }) {
  return (
    <section aria-labelledby="v-monate" className="kern-stack">
      <h2 className="kern-heading-medium" id="v-monate">
        Monat für Monat
      </h2>
      <Verlaufslinie
        stellen={v.monate.map((m) => ({
          name: `Ende ${MONAT.format(new Date(`${m.von}T00:00:00Z`))}`,
          kurz: MONAT_KURZ.format(new Date(`${m.von}T00:00:00Z`)),
        }))}
        reihen={[
          { name: mit ? "Bisher" : "Stand", werte: v.monate.map((m) => m.stand) },
          ...(mit ? [{ name: "Mit der Zahlung", werte: mit.monate.map((m) => m.stand) }] : []),
        ]}
      />
      <p className="fm-klein fm-leise">
        Die Linie zeigt den Stand am Ende jedes Monats. Dazwischen kann er tiefer liegen; den
        niedrigsten nennt das Ergebnis oben.
      </p>
      <div className="kern-table-responsive">
        <table className="kern-table kern-table--small">
          <caption className="kern-sr-only">
            Einnahmen, Ausgaben und Stand am Ende jedes Monats
          </caption>
          <thead className="kern-table__header">
            <tr>
              <th scope="col">Monat</th>
              {["Einnahmen", "Ausgaben", "Übrig", "Stand am Ende"].map((name) => (
                <th key={name} scope="col" className="kern-table__header--numeric">
                  {name}
                </th>
              ))}
              {mit && (
                <th scope="col" className="kern-table__header--numeric">
                  Stand mit der Zahlung
                </th>
              )}
            </tr>
          </thead>
          <tbody className="kern-table__body">
            {v.monate.map((m, i) => (
              <tr key={m.von}>
                <th scope="row" className="kern-table__cell">
                  {monatsname(m)}
                </th>
                <td className={ZAHL}>{formatiereBetrag(m.einnahmen)}</td>
                <td className={ZAHL}>{formatiereBetrag(m.ausgaben)}</td>
                <td className={ZAHL}>{formatiereBetrag(m.ueberschuss)}</td>
                <td className={`${ZAHL} fm-fett`}>{formatiereBetrag(m.stand)}</td>
                {mit && (
                  <td className={`${ZAHL} fm-fett`}>
                    {formatiereBetrag(mit.monate[i]?.stand ?? "")}
                  </td>
                )}
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      <Rechenweg v={mit ?? v} />
    </section>
  );
}

function Rechenweg({ v }: { v: Ergebnis }) {
  return (
    <details className="fm-aufklapper">
      <summary>Rechenweg</summary>
      <div className="kern-stack">
        <p className="kern-body">
          Die Vorschau beginnt mit dem Startbestand am Ende des {formatiereDatum(v.stichtag)} und
          rechnet jede Zahlung an ihrem Tag. Am selben Tag gehen Ausgaben vor. Der Durchschnitt ist
          alles, was in den zwölf vollen Monaten kommt, minus alles, was geht, geteilt durch zwölf;
          der Rest des laufenden Monats zählt dafür nicht mit.
        </p>
        <p className="kern-body">
          Kommt eine Zahlung in einem Monat mehrmals vor, steht sie in einer Zeile mit Anzahl und
          Summe. Der Stand gilt nach der letzten; dazwischen können andere Zahlungen liegen.
        </p>
        <div className="kern-table-responsive">
          <table className="kern-table kern-table--small">
            <caption className="kern-sr-only">Zahlungen mit dem Stand danach</caption>
            <thead className="kern-table__header">
              <tr>
                <th scope="col">Tag</th>
                <th scope="col">Zahlung</th>
                <th scope="col" className="kern-table__header--numeric">
                  Betrag
                </th>
                <th scope="col" className="kern-table__header--numeric">
                  Stand danach
                </th>
              </tr>
            </thead>
            <tbody className="kern-table__body">
              <tr>
                <td className="kern-table__cell">{formatiereDatum(v.stichtag)}</td>
                <td className="kern-table__cell">Startbestand</td>
                <td className={ZAHL} />
                <td className={ZAHL}>{formatiereBetrag(v.startbestand)}</td>
              </tr>
              {v.schritte.map((s, i) => (
                <tr key={i}>
                  <td className="kern-table__cell">
                    {s.von !== s.bis && `${formatiereDatum(s.von)} bis `}
                    {formatiereDatum(s.bis)}
                  </td>
                  <td className="kern-table__cell">
                    {s.herkunft}
                    {s.anzahl > 1 && `, ${s.anzahl}-mal`}
                    {s.quelle && <span className="fm-klein fm-leise"> ({s.quelle})</span>}
                  </td>
                  <td className={ZAHL}>
                    {formatiereBetrag(s.richtung === "ausgabe" ? `-${s.betrag}` : s.betrag)}
                  </td>
                  <td className={ZAHL}>{formatiereBetrag(s.stand)}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </div>
    </details>
  );
}

export function Vorschau() {
  const [v, setV] = useState<Ergebnis | null>(null);
  const [rechnung, setRechnung] = useState<Rechnung | null>(null);
  const [fehler, setFehler] = useState<string | null>(null);
  const [gespeichert, setGespeichert] = useState(false);
  const lade = useCallback(() => {
    void api.GET("/api/liquiditaet/vorschau").then(({ data, error }) => {
      setFehler(data ? null : fehlertext(error));
      if (data) setV(data);
    });
  }, []);
  useEffect(lade, [lade]);
  /** Nach jeder Änderung gilt ein ausgerechnetes „Was wäre, wenn“ nicht mehr. */
  function neu() {
    setRechnung(null);
    setGespeichert(false);
    lade();
  }
  return (
    <article className="kern-stack fm-reiterinhalt">
      <Liquiditaetskopf aktiv="#/liquiditaet" />
      <div className="fm-aktionen">
        <Dialogknopf text="Grundlagen" titel="Grundlagen der Vorschau">
          {(schliessen) => (
            <Einstellungen
              fertig={() => {
                schliessen();
                neu();
              }}
            />
          )}
        </Dialogknopf>
        {v && !v.leer && (
          <Dialogknopf text="Als Stand festhalten">
            {(schliessen) => (
              <StandAusErgebnis
                v={v}
                fertig={() => {
                  schliessen();
                  setGespeichert(true);
                }}
              />
            )}
          </Dialogknopf>
        )}
      </div>
      {gespeichert && <Meldung art="success">Der Stand ist gespeichert.</Meldung>}
      {fehler && <Meldung art="danger">{fehler}</Meldung>}
      {v === null ? (
        !fehler && <p className="kern-body">Lädt …</p>
      ) : v.leer ? (
        <p className="kern-body">
          Trage zuerst{" "}
          <a className="kern-link" href="#/liquiditaet/posten">
            Einnahmen und Ausgaben
          </a>{" "}
          ein. Dann zeigt die Vorschau, was in den nächsten zwölf Monaten übrig bleibt.
        </p>
      ) : (
        <>
          <section aria-labelledby="v-ergebnis" className="kern-stack">
            <h2 className="kern-heading-medium" id="v-ergebnis">
              Die nächsten zwölf Monate
            </h2>
            <Zusammenfassung v={v} />
            <p className="kern-body">{reicht(v)} Gerechnet ist nur mit dem, was eingetragen ist.</p>
            <Hinweise v={v} />
          </section>
          <WasWaereWenn v={v} rechnung={rechnung} setRechnung={setRechnung} uebernommen={neu} />
          <Monate v={v} mit={rechnung?.mit ?? null} />
        </>
      )}
    </article>
  );
}
