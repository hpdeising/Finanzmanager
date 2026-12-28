// SPDX-License-Identifier: AGPL-3.0-or-later
// „Vielleicht gehören dir auch diese Konten“ (Fachkonzept Kap. 5.10 und 8, E-80): je Vorschlag, woran
// das Programm ihn erkennt, und fünf Antworten. Nichts ist vorausgewählt.
import { useId, useState, type FormEvent } from "react";

import type { Schemas } from "../../kern/api/client";
import { formatiereDatum } from "../../kern/datum";
import { Dialogknopf } from "../../kern/Dialogknopf";
import { Absenden, Auswahl, Haken, Knopf, Textfeld } from "../../kern/formular";
import { Meldung } from "../../kern/Meldung";
import { inWaehrung, WAEHRUNGSWAHL } from "../../kern/waehrungen";
import type { Vorschau } from "./auszug";
import {
  darueber,
  flusstext,
  unbekannteSeite,
  vermutetesHauptkonto,
  ziele,
  type Antwort,
  type Antworten,
  type Vorschlag,
  type Ziel,
} from "./gegenseitenantwort";
import { kontotitel, KONTOTYP, paare, umsatzzahl, type Konto } from "./texte";

/** Liefert den Grund, wenn die Antwort nicht gilt. */
type Antworte = (antwort: Antwort) => Promise<string | null>;

const genannt = (v: Vorschlag) => v.texte.map((t) => `„${t}“`).join(", ");

/** Senden mit Fehlermeldung im Formular; geschlossen wird es von außen. */
function useAntwort(antworte: Antworte) {
  const [fehler, setFehler] = useState<string | null>(null);
  const [laeuft, setLaeuft] = useState(false);
  async function sende(antwort: Antwort) {
    setLaeuft(true);
    const grund = await antworte(antwort);
    setLaeuft(false);
    setFehler(grund);
  }
  return { fehler, setFehler, laeuft, sende };
}

/** Wie viele Umsätze schon eine Kategorie oder Zahlung haben, und ob sie mitkommen. */
function Mitnehmen({
  id,
  anzahl,
  wert,
  setWert,
}: {
  id: string;
  anzahl: number;
  wert: boolean;
  setWert: (wert: boolean) => void;
}) {
  if (anzahl === 0) return null;
  return (
    <>
      <p className="kern-body">
        {anzahl === 1
          ? "1 Umsatz hat schon eine Kategorie oder gehört zu einer Zahlung in einem anderen Bereich. Er bleibt, wie er ist."
          : `${umsatzzahl(anzahl)} haben schon eine Kategorie oder gehören zu einer Zahlung in einem anderen Bereich. Sie bleiben, wie sie sind.`}
      </p>
      <Haken
        id={id}
        label={
          anzahl === 1
            ? "Diesen Umsatz mitnehmen; er verliert Kategorie oder Zuordnung"
            : "Diese Umsätze mitnehmen; sie verlieren Kategorie oder Zuordnung"
        }
        wert={wert}
        setWert={setWert}
      />
    </>
  );
}

function Anlegen({
  v,
  oben,
  antworte,
}: {
  v: Vorschlag;
  /** Konten, unter denen das neue stehen kann. */
  oben: Ziel[];
  antworte: Antworte;
}) {
  const id = useId();
  const [name, setName] = useState(v.name);
  const [art, setArt] = useState<Schemas["Kontotyp"]>(v.art);
  const [waehrung, setWaehrung] = useState(v.waehrung ?? "");
  const [haupt, setHaupt] = useState(() => vermutetesHauptkonto(v, oben));
  const [mitnehmen, setMitnehmen] = useState(false);
  const { fehler, setFehler, laeuft, sende } = useAntwort(antworte);
  function absenden(ereignis: FormEvent) {
    ereignis.preventDefault();
    if (name.trim() === "") return setFehler("Gib dem Konto einen Namen.");
    if (waehrung === "") return setFehler("Wähle die Währung des Kontos.");
    const angabe = oben.find((z) => z.wert === haupt)?.angabe;
    void sende({
      antwort: "konto",
      neu: {
        name: name.trim(),
        art,
        waehrung,
        hauptkonto_id: angabe?.konto_id ?? null,
        hauptkonto_nummer: angabe?.konto_nummer ?? null,
      },
      mitnehmen,
    });
  }
  return (
    <form className="kern-stack" onSubmit={absenden}>
      {fehler && <Meldung art="danger">{fehler}</Meldung>}
      <Textfeld id={`${id}-name`} label="Name" wert={name} setWert={setName} maxLength={200} />
      <Auswahl
        id={`${id}-art`}
        label="Art"
        werte={paare(KONTOTYP)}
        wert={art}
        setWert={setArt}
      />
      <Auswahl
        id={`${id}-waehrung`}
        label="Währung"
        hinweis={
          v.waehrung === null
            ? "Der Text nennt sie nicht. Nach dem Anlegen lässt sie sich nicht mehr ändern."
            : "Nach dem Anlegen lässt sie sich nicht mehr ändern."
        }
        {...(v.waehrung === null ? { leer: "Bitte wählen" } : {})}
        werte={WAEHRUNGSWAHL}
        wert={waehrung}
        setWert={setWaehrung}
      />
      {oben.length > 0 && (
        <Auswahl
          id={`${id}-haupt`}
          label="Gehört zu"
          hinweis="Ein Unterkonto steht in der Übersicht unter seinem Hauptkonto."
          optional
          leer="Keinem anderen Konto"
          werte={oben.map((z) => [z.wert, z.name] as const)}
          wert={haupt}
          setWert={setHaupt}
        />
      )}
      <Mitnehmen
        id={`${id}-mit`}
        anzahl={v.zugeordnet}
        wert={mitnehmen}
        setWert={setMitnehmen}
      />
      <Meldung art="info">
        Das Programm bucht auf dem neuen Konto nichts, denn Kurs, Zinsen und Gebühren kennt es nicht.
        Der Stand bleibt unbekannt, bis du ihn einträgst oder einen Auszug einliest.
      </Meldung>
      <Absenden laeuft={laeuft}>Konto anlegen</Absenden>
    </form>
  );
}

function Waehlen({ v, wahl, antworte }: { v: Vorschlag; wahl: Ziel[]; antworte: Antworte }) {
  const id = useId();
  const [ziel, setZiel] = useState("");
  const [mitnehmen, setMitnehmen] = useState(false);
  const { fehler, setFehler, laeuft, sende } = useAntwort(antworte);
  function absenden(ereignis: FormEvent) {
    ereignis.preventDefault();
    const gewaehlt = wahl.find((z) => z.wert === ziel);
    if (!gewaehlt) return setFehler("Wähle ein Konto.");
    void sende({ antwort: "konto", ...gewaehlt.angabe, mitnehmen });
  }
  return (
    <form className="kern-stack" onSubmit={absenden}>
      {fehler && <Meldung art="danger">{fehler}</Meldung>}
      <Auswahl
        id={`${id}-ziel`}
        label="Konto"
        hinweis="Sein Kontostand ändert sich dadurch nicht."
        leer="Bitte wählen"
        werte={wahl.map((z) => [z.wert, z.name] as const)}
        wert={ziel}
        setWert={setZiel}
      />
      <Mitnehmen
        id={`${id}-mit`}
        anzahl={v.zugeordnet}
        wert={mitnehmen}
        setWert={setMitnehmen}
      />
      <Absenden laeuft={laeuft}>Konto wählen</Absenden>
    </form>
  );
}

function Umschichten({ v, antworte }: { v: Vorschlag; antworte: Antworte }) {
  const id = useId();
  const [mitnehmen, setMitnehmen] = useState(false);
  const { fehler, laeuft, sende } = useAntwort(antworte);
  return (
    <form
      className="kern-stack"
      onSubmit={(e) => {
        e.preventDefault();
        void sende({ antwort: "umschichtung", mitnehmen });
      }}
    >
      {fehler && <Meldung art="danger">{fehler}</Meldung>}
      <Mitnehmen
        id={`${id}-mit`}
        anzahl={v.zugeordnet}
        wert={mitnehmen}
        setWert={setMitnehmen}
      />
      <Absenden laeuft={laeuft}>Als Umschichtung zählen</Absenden>
    </form>
  );
}

const UMSCHICHTEN = "Nur als Umschichtung zählen";

function antworttext(a: Antwort, konten: Konto[], wahl: Ziel[]): string {
  if (a.antwort === "fremd") return "Gehört dir nicht.";
  const mit = a.mitnehmen ? " Umsätze mit Kategorie oder Zuordnung kommen mit." : "";
  if (a.antwort === "umschichtung") return `Zählt nur als Umschichtung.${mit}`;
  if (a.neu) return `Das Konto „${a.neu.name}“ wird angelegt.${mit}`;
  const ziel = a.konto_id
    ? kontotitel(konten, a.konto_id)
    : wahl.find((z) => (a.wie ? z.angabe.wie === a.wie : z.angabe.konto_nummer === a.konto_nummer))
        ?.name;
  return `Gehört zum Konto „${ziel ?? ""}“.${mit}`;
}

function Eintrag({
  v,
  konten,
  vorschau,
  antworten,
  antworte,
  gesperrt,
}: {
  v: Vorschlag;
  konten: Konto[];
  vorschau: Vorschau | null;
  antworten: Antworten;
  antworte: (kennung: string, antwort: Antwort | null) => Promise<string | null>;
  gesperrt: boolean;
}) {
  const [spaeter, setSpaeter] = useState(false);
  const { fehler, laeuft, sende } = useAntwort((a) => antworte(v.kennung, a));
  const wahl = ziele(konten, vorschau, antworten, v.kennung);
  const antwort = antworten.get(v.kennung);
  const titel = genannt(v);
  const schonDa = v.passende_konten.map((id) => kontotitel(konten, id));
  const zu = gesperrt || laeuft;
  const zeitraum =
    v.von === v.bis
      ? `am ${formatiereDatum(v.von)}`
      : `vom ${formatiereDatum(v.von)} bis ${formatiereDatum(v.bis)}`;
  /** Bei Erfolg schließen: Danach ist der Vorschlag beantwortet. */
  const dann = (schliessen: () => void): Antworte => async (a) => {
    const grund = await antworte(v.kennung, a);
    if (grund === null) schliessen();
    return grund;
  };
  return (
    <li className="fm-stapel-eng">
      <p className="fm-fett fm-umbruch">{titel}</p>
      {v.grund === "name" && <p className="fm-klein">Als Gegenüber steht dein eigener Name da.</p>}
      <p className="fm-klein fm-leise">
        {umsatzzahl(v.anzahl)} {zeitraum} · {flusstext(v.fluesse)}
      </p>
      <p className="fm-klein fm-leise">
        {v.waehrung
          ? `Vermutlich ${KONTOTYP[v.art]} in ${inWaehrung(v.waehrung)}`
          : unbekannteSeite(v)}
      </p>
      {schonDa.length > 0 && (
        <p className="fm-klein fm-umbruch">
          {schonDa.length === 1 ? "Ein passendes Konto gibt es schon" : "Passende Konten gibt es schon"}:{" "}
          {schonDa.join(", ")}.
        </p>
      )}
      {fehler && <Meldung art="danger">{fehler}</Meldung>}
      {antwort ? (
        <div className="fm-aktionen">
          <span>{antworttext(antwort, konten, wahl)}</span>
          <Knopf gesperrt={zu} onClick={() => void antworte(v.kennung, null)}>
            Antwort ändern
          </Knopf>
        </div>
      ) : spaeter ? (
        <div className="fm-aktionen">
          <span>Später. Bis dahin ändert sich nichts.</span>
          <Knopf gesperrt={zu} onClick={() => setSpaeter(false)}>
            Jetzt antworten
          </Knopf>
        </div>
      ) : (
        <fieldset className="kern-fieldset fm-neben fm-neben--eng" aria-label={`Antwort zu ${titel}`} disabled={zu}>
          <Dialogknopf text={`Konto anlegen: ${titel}`} titel="Konto anlegen" kurz="Konto anlegen" klein>
            {(schliessen) => (
              <Anlegen v={v} oben={darueber(konten, vorschau)} antworte={dann(schliessen)} />
            )}
          </Dialogknopf>
          {wahl.length > 0 && (
            <Dialogknopf
              text={`Vorhandenes Konto wählen: ${titel}`}
              titel="Vorhandenes Konto wählen"
              kurz="Vorhandenes Konto wählen"
              klein
            >
              {(schliessen) => <Waehlen v={v} wahl={wahl} antworte={dann(schliessen)} />}
            </Dialogknopf>
          )}
          {v.zugeordnet > 0 ? (
            <Dialogknopf text={`${UMSCHICHTEN}: ${titel}`} titel={UMSCHICHTEN} kurz={UMSCHICHTEN} klein>
              {(schliessen) => <Umschichten v={v} antworte={dann(schliessen)} />}
            </Dialogknopf>
          ) : (
            <Knopf onClick={() => void sende({ antwort: "umschichtung" })}>{UMSCHICHTEN}</Knopf>
          )}
          <Knopf onClick={() => void sende({ antwort: "fremd" })}>Gehört mir nicht</Knopf>
          <Knopf onClick={() => setSpaeter(true)}>Später</Knopf>
        </fieldset>
      )}
    </li>
  );
}

const KEINE_ANTWORTEN: Antworten = new Map();

export function Gegenseitenliste({
  vorschlaege,
  konten,
  vorschau = null,
  antworten = KEINE_ANTWORTEN,
  antworte,
  gesperrt = false,
}: {
  vorschlaege: Vorschlag[];
  konten: Konto[];
  /** Beim Einlesen: Auch die Konten der Datei stehen zur Wahl. */
  vorschau?: Vorschau | null;
  /** Beim Einlesen: Antworten, die erst mit der Datei gelten. */
  antworten?: Antworten;
  /** Liefert den Grund, wenn die Antwort nicht gilt; `null` als Antwort nimmt sie zurück. */
  antworte: (kennung: string, antwort: Antwort | null) => Promise<string | null>;
  gesperrt?: boolean;
}) {
  return (
    <ul className="fm-eintraege">
      {vorschlaege.map((v) => (
        <Eintrag
          key={v.kennung}
          v={v}
          konten={konten}
          vorschau={vorschau}
          antworten={antworten}
          antworte={antworte}
          gesperrt={gesperrt}
        />
      ))}
    </ul>
  );
}
