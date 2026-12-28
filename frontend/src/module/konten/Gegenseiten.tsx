// SPDX-License-Identifier: AGPL-3.0-or-later
// Eigene Konten als Gegenseite auf den Seiten „Konten“ und „Zuordnen“ (Fachkonzept Kap. 5.10 und 8,
// E-80): Vorschläge zu schon eingelesenen Umsätzen, frühere Antworten und der eigene Name.
import { ChevronDown } from "lucide-react";
import { useRef, useState, type FormEvent } from "react";

import { api, fehlertext, type Schemas } from "../../kern/api/client";
import { Absenden, Knopf, Textfeld } from "../../kern/formular";
import { Meldung } from "../../kern/Meldung";
import { Rueckfrage } from "../../kern/Rueckfrage";
import type { Antwort, useGegenseiten } from "./gegenseitenantwort";
import { Gegenseitenliste } from "./Gegenseitenliste";
import { kontotitel, NICHT_LESBAR, umsatzzahl, type Konto } from "./texte";

type Stand = ReturnType<typeof useGegenseiten>;
type Beantwortet = Schemas["GegenseiteAusgabe"];

export const GEGENSEITEN_TITEL = "Vielleicht gehören dir auch diese Konten";
const ANTWORTEN_TITEL = "Deine Antworten zu eigenen Konten";

function ergebnistext({ antwort }: Antwort, e: Schemas["GegenseiteBeantwortet"]): string {
  const zurueck = `Unter „${ANTWORTEN_TITEL}“ auf der Seite „Konten“ kannst du das zurücknehmen.`;
  if (antwort === "fremd") return `Danach wirst du nicht mehr gefragt. ${zurueck}`;
  const eins = e.eingeordnet === 1;
  const gefunden =
    e.umgebucht > 0
      ? ` ${e.umgebucht === 1 ? "Eine davon ist" : `${e.umgebucht} davon sind`} gleich mit der anderen Seite verbunden.`
      : "";
  return `${umsatzzahl(e.eingeordnet)} ${eins ? "zählt" : "zählen"} jetzt als Umschichtung.${gefunden} ${zurueck}`;
}

/** Die Vorschläge; ohne einen steht hier nichts. */
export function Gegenseitenvorschlaege({
  stand: { daten, fehler, lade },
  konten,
  geaendert,
}: {
  stand: Stand;
  konten: Konto[];
  /** Konten und Umsätze sind jetzt anders. */
  geaendert: () => void;
}) {
  const [ergebnis, setErgebnis] = useState<string | null>(null);
  const kopf = useRef<HTMLHeadingElement>(null);
  const vorschlaege = daten?.vorschlaege ?? [];
  async function antworte(kennung: string, antwort: Antwort | null) {
    if (antwort === null) return null;
    const { data, error } = await api.POST("/api/konten/gegenseiten", {
      body: {
        kennung,
        antwort: antwort.antwort,
        mitnehmen: antwort.mitnehmen ?? false,
        ...(antwort.konto_id ? { konto_id: antwort.konto_id } : {}),
        ...(antwort.neu
          ? {
              neu: {
                name: antwort.neu.name,
                art: antwort.neu.art,
                waehrung: antwort.neu.waehrung,
                hauptkonto_id: antwort.neu.hauptkonto_id ?? null,
              },
            }
          : {}),
      },
    });
    if (error) return fehlertext(error);
    setErgebnis(ergebnistext(antwort, data));
    geaendert();
    // Der Vorschlag verschwindet mit seinem Knopf; der Fokus bleibt in diesem Abschnitt.
    void lade().then(() => kopf.current?.focus({ preventScroll: true }));
    return null;
  }
  if (fehler) return <Meldung art="danger">{fehler}</Meldung>;
  if (vorschlaege.length === 0 && ergebnis === null) return null;
  return (
    <section className="kern-stack" aria-labelledby="gegenseiten">
      <h2 className="kern-heading-medium" id="gegenseiten" ref={kopf} tabIndex={-1}>
        {GEGENSEITEN_TITEL}
      </h2>
      {ergebnis && <Meldung art="success">{ergebnis}</Meldung>}
      {vorschlaege.length === 0 ? (
        <p className="kern-body">Alle Vorschläge sind beantwortet.</p>
      ) : (
        <>
          <p className="kern-body">
            In deinen Umsätzen geht Geld zu Konten oder kommt von Konten, die hier fehlen. Ohne
            Antwort ändert sich nichts.
          </p>
          <Gegenseitenliste vorschlaege={vorschlaege} konten={konten} antworte={antworte} />
        </>
      )}
    </section>
  );
}

function antworttext(b: Beantwortet, konten: Konto[]): string {
  if (b.antwort === "fremd") return "Gehört dir nicht";
  const was =
    b.antwort === "umschichtung" ? "Nur Umschichtung" : `Konto: ${kontotitel(konten, b.bankkonto_id)}`;
  return `${was} · ${umsatzzahl(b.umsaetze)}`;
}

function rueckfrage(b: Beantwortet): string {
  if (b.antwort === "fremd") return "Das Programm fragt dich dann wieder danach.";
  const konto = b.konto_neu
    ? " Das Konto verschwindet, wenn es weder Stand noch Umsätze noch Unterkonten hat."
    : "";
  return `Für die Umsätze gilt dann wieder, was vorher galt, und das Programm fragt dich wieder.${konto}`;
}

/** Frühere Antworten, jede einzeln zurückzunehmen. */
export function Gegenseitenantworten({
  stand: { daten, lade },
  konten,
  geaendert,
}: {
  stand: Stand;
  konten: Konto[];
  geaendert: () => void;
}) {
  const [fehler, setFehler] = useState<string | null>(null);
  if (!daten || daten.beantwortet.length === 0) return null;
  async function nimmZurueck(id: string) {
    const { error } = await api.POST("/api/konten/gegenseiten/{gegenseite_id}/rueckgaengig", {
      params: { path: { gegenseite_id: id } },
    });
    setFehler(error ? fehlertext(error) : null);
    if (error) return;
    geaendert();
    await lade();
  }
  return (
    <details className="fm-aufklapper">
      <summary>
        <ChevronDown aria-hidden="true" className="fm-symbol" />
        {ANTWORTEN_TITEL} ({daten.beantwortet.length})
      </summary>
      {fehler && <Meldung art="danger">{fehler}</Meldung>}
      <ul className="fm-eintraege">
        {daten.beantwortet.map((b) => (
          <li className="fm-stapel-eng" key={b.id}>
            <p className="fm-fett fm-umbruch">{b.text ? `„${b.text}“` : NICHT_LESBAR}</p>
            <p className="fm-klein fm-leise">{antworttext(b, konten)}</p>
            <Rueckfrage
              text="Rückgängig machen"
              frage={rueckfrage(b)}
              ja="Ja, rückgängig machen"
              tue={() => nimmZurueck(b.id)}
            />
          </li>
        ))}
      </ul>
    </details>
  );
}

/** So viele nimmt der Server je Person von Hand an. */
const HOECHSTENS_NAMEN = 5;

interface Namensangaben {
  /** Neu laden, was vom Namen abhängt. */
  geaendert: () => Promise<void> | void;
  gesperrt?: boolean;
  /** Ob gerade gespeichert wird; solange darf sich sonst nichts ändern. */
  setArbeitet?: (arbeitet: boolean) => void;
}

function Namensfeld({ geaendert, gesperrt = false, setArbeitet }: Namensangaben) {
  const [wert, setWert] = useState("");
  const [fehler, setFehler] = useState<string | null>(null);
  const [gespeichert, setGespeichert] = useState(false);
  const [laeuft, setLaeuft] = useState(false);
  async function absenden(ereignis: FormEvent) {
    ereignis.preventDefault();
    setLaeuft(true);
    setArbeitet?.(true);
    const { error } = await api.POST("/api/konten/gegenseiten/namen", { body: { name: wert } });
    setLaeuft(false);
    setArbeitet?.(false);
    setFehler(error ? fehlertext(error) : null);
    setGespeichert(!error);
    if (error) return;
    setWert("");
    await geaendert();
  }
  return (
    <form className="kern-stack" onSubmit={(e) => void absenden(e)} aria-label="Eigener Name">
      {fehler && <Meldung art="danger">{fehler}</Meldung>}
      {gespeichert && <Meldung art="success">Gespeichert.</Meldung>}
      <Textfeld
        id="gs-name"
        label="Auf diesen Namen laufen meine Konten"
        hinweis="Der ganze Name, wie er in deinen Auszügen steht. Steht er dort verschieden, etwa mit und ohne zweiten Vornamen, gib jede Schreibweise einzeln an, höchstens fünf. Dann fragt das Programm bei Überweisungen an dich selbst, ob sie zu einem eigenen Konto gehen. Nur du siehst die Namen, und sie werden verschlüsselt."
        wert={wert}
        setWert={(neu) => {
          setWert(neu);
          setGespeichert(false);
        }}
        maxLength={200}
      />
      <Absenden laeuft={laeuft || gesperrt}>Name speichern</Absenden>
    </form>
  );
}

/** Die eigenen Namen von Hand und aus Kontoauszügen, jeder einzeln zu vergessen. */
export function EigeneNamen({
  namen,
  ...angaben
}: Namensangaben & { namen: Schemas["EigenerNameAusgabe"][] | null }) {
  const { geaendert, gesperrt = false, setArbeitet } = angaben;
  const [fehler, setFehler] = useState<string | null>(null);
  if (!namen) return null;
  const vonHand = namen.filter((n) => n.herkunft === "hand").length;
  async function vergiss(name_id: string) {
    setArbeitet?.(true);
    const { error } = await api.DELETE("/api/konten/gegenseiten/namen/{name_id}", {
      params: { path: { name_id } },
    });
    setArbeitet?.(false);
    setFehler(error ? fehlertext(error) : null);
    if (!error) await geaendert();
  }
  return (
    <details className="fm-aufklapper">
      <summary>
        <ChevronDown aria-hidden="true" className="fm-symbol" />
        Eigenen Namen angeben
      </summary>
      <div className="kern-stack">
        {fehler && <Meldung art="danger">{fehler}</Meldung>}
        {namen.length > 0 && (
          <>
            <p className="kern-body">Diese Namen kennt das Programm:</p>
            <ul className="fm-eintraege fm-eintraege--eng">
              {namen.map((n) => (
                <li className="fm-neben fm-zwischen" key={n.id}>
                  <span className="fm-umbruch">
                    {n.name}
                    {n.herkunft === "auszug" && (
                      <span className="fm-klein fm-leise"> aus einem Kontoauszug</span>
                    )}
                  </span>
                  <Knopf gesperrt={gesperrt} onClick={() => void vergiss(n.id)}>
                    Namen vergessen
                    <span className="kern-sr-only"> „{n.name}“</span>
                  </Knopf>
                </li>
              ))}
            </ul>
          </>
        )}
        {vonHand < HOECHSTENS_NAMEN ? (
          <Namensfeld {...angaben} />
        ) : (
          <p className="kern-body">
            Mehr als fünf Namen gehen nicht. Vergiss einen, um einen anderen anzugeben.
          </p>
        )}
      </div>
    </details>
  );
}
