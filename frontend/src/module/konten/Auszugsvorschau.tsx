// SPDX-License-Identifier: AGPL-3.0-or-later
// Was das Einlesen eines Kontoauszugs ändern würde (Fachkonzept Kap. 8, E-78): je Konto der Datei
// die Zuordnung, die neuen Umsätze und der Stand, dazu alles, was nicht übernommen wird.
import { useState, type FormEvent } from "react";

import type { Schemas } from "../../kern/api/client";
import { Arbeitsstand } from "../../kern/Arbeitsstand";
import { Absenden, Haken, Knopf } from "../../kern/formular";
import { Meldung } from "../../kern/Meldung";
import {
  esFehlt,
  mitEntscheidung,
  ohneTopfstaende,
  ungeklaert,
  type Entscheidung,
  type Entscheidungen,
  type Topfziel,
  type Vorschau,
} from "./auszug";
import { mitAntwort, useEigeneNamen } from "./gegenseitenantwort";
import { EigeneNamen, GEGENSEITEN_TITEL } from "./Gegenseiten";
import { Gegenseitenliste } from "./Gegenseitenliste";
import { Kontovorschau } from "./Kontovorschau";
import { umsatzzahl, type Konto } from "./texte";

const zeilenzahl = (n: number) => (n === 1 ? "1 Zeile" : `${n.toLocaleString("de-DE")} Zeilen`);

const UEBERGANGEN: Record<Schemas["Auslassungsgrund"], string> = {
  ausstehend: "noch nicht abgeschlossen",
  storniert: "von der Bank storniert",
  ohne_betrag: "ohne Betrag",
  unbekanntes_produkt: "mit unbekanntem Produkt",
  unbekannter_status: "mit unbekanntem Status",
  unbekannter_text: "mit unbekanntem Text",
  wiederanlage: "mit wieder angelegtem Ertrag, der im Stand schon enthalten ist",
};

function Uebergangen({ v }: { v: Vorschau }) {
  if (v.uebergangen.length === 0) return null;
  const unbekannt = v.uebergangen.some((u) => u.name !== null);
  return (
    <Meldung art={unbekannt ? "warning" : "info"}>
      Nicht übernommen:{" "}
      {v.uebergangen
        .map(
          (u) =>
            `${zeilenzahl(u.zeilen)} ${UEBERGANGEN[u.grund]}${u.name === null ? "" : ` „${u.name}“`}`,
        )
        .join(", ")}
      .
    </Meldung>
  );
}

/** So viele unlesbare Zeilen stehen einzeln da. */
const FEHLER_HOECHSTENS = 10;

function Luecken({
  v,
  entschieden,
  entscheide,
  gesperrt,
}: {
  v: Vorschau;
  entschieden: Entscheidungen;
  entscheide: (neu: Entscheidungen) => void;
  gesperrt: boolean;
}) {
  if (v.luecken.length === 0 && v.fehler.length === 0) return null;
  return (
    <div className="kern-stack">
      <Meldung art="warning">
        {v.luecken.length > 0 && (
          <>
            Vor Zeile {v.luecken.slice(0, FEHLER_HOECHSTENS).join(", ")} passen die Kontostände der
            Datei nicht zusammen. Wahrscheinlich fehlen dort Zeilen.{" "}
          </>
        )}
        {v.fehler.length > 0 && (
          <>
            {zeilenzahl(v.fehler.length)}{" "}
            {v.fehler.length === 1
              ? "lässt sich nicht lesen und würde fehlen."
              : "lassen sich nicht lesen und würden fehlen."}{" "}
          </>
        )}
        Lade den Auszug am besten noch einmal vollständig herunter.
      </Meldung>
      {v.fehler.length > 0 && (
        <ul className="kern-list">
          {v.fehler.slice(0, FEHLER_HOECHSTENS).map((f) => (
            <li key={f.nummer}>
              Zeile {f.nummer}: {f.fehler}
            </li>
          ))}
        </ul>
      )}
      <Haken
        id="v-luecken"
        label="Trotzdem einlesen"
        wert={entschieden.trotzLuecken}
        setWert={(trotzLuecken) => entscheide({ ...entschieden, trotzLuecken })}
        gesperrt={gesperrt}
      />
    </div>
  );
}

const zahl = (n: number, eins: string, viele: string) => (n === 1 ? eins : `${n} ${viele}`);

/** "Dabei entstehen 2 Konten und 3 Töpfe." */
function neues(v: Vorschau, { gegenseiten }: Entscheidungen): string | null {
  const konten =
    v.konten.filter((k) => k.wahl === "neu" && k.weg !== "offen" && !ungeklaert(k)).length +
    [...gegenseiten.values()].filter((a) => a.neu).length;
  const toepfe = v.konten
    .flatMap((k) => k.plan?.toepfe ?? [])
    .filter((t) => t.wahl === "neu").length;
  const teile = [
    konten > 0 && zahl(konten, "ein Konto", "Konten"),
    toepfe > 0 && zahl(toepfe, "ein Topf", "Töpfe"),
  ].filter(Boolean);
  if (teile.length === 0) return null;
  return `Dabei ${konten + toepfe === 1 ? "entsteht" : "entstehen"} ${teile.join(" und ")}.`;
}

function verbunden(v: Vorschau): string | null {
  const teile = [
    v.umbuchungen > 0 && zahl(v.umbuchungen, "eine Umbuchung", "Umbuchungen"),
    v.umtausche > 0 && zahl(v.umtausche, "ein Umtausch", "Umtausche"),
  ].filter(Boolean);
  if (teile.length === 0) return null;
  const eins = v.umbuchungen + v.umtausche === 1;
  return `Zwischen deinen Konten ${eins ? "wird" : "werden"} ${teile.join(" und ")} gleich verbunden. ${eins ? "Das zählt" : "Sie zählen"} weder als Einnahme noch als Ausgabe.`;
}

export function Auszugsvorschau({
  vorschau: v,
  konten,
  entschieden,
  entscheide,
  arbeit,
  abbrechen,
  einlesen,
  melde,
}: {
  vorschau: Vorschau;
  konten: Konto[];
  entschieden: Entscheidungen;
  /** Mit diesen Entscheidungen neu rechnen. */
  entscheide: (neu: Entscheidungen) => void;
  /** Was der Server gerade tut; solange ist alles gesperrt. */
  arbeit: string | null;
  abbrechen: () => void;
  einlesen: () => void;
  melde: (fehler: string) => void;
}) {
  const plaene = v.konten.flatMap((k) => k.plan ?? []);
  const nichts = plaene.every(
    (p) => p.neu === 0 && p.nachgetragen === 0 && p.wiederanlagen_storniert === 0,
  );
  const storniert = plaene.reduce((n, p) => n + p.storniert, 0);
  const entsteht = neues(v, entschieden);
  const verbindet = verbunden(v);
  const { namen, lade: ladeNamen } = useEigeneNamen();
  const [nameLaeuft, setNameLaeuft] = useState(false);
  // Solange ein Name gespeichert wird, bleiben die Entscheidungen, mit denen danach gerechnet wird.
  const gesperrt = arbeit !== null || nameLaeuft;
  function absenden(ereignis: FormEvent) {
    ereignis.preventDefault();
    const fehlt = esFehlt(v, entschieden);
    if (fehlt) melde(fehlt);
    else einlesen();
  }
  /** Ein Topf, der wegfällt, und die Töpfe eines Kontos, das wechselt, verlieren ihre Angabe. */
  function entscheideOrt(nummer: number, neu: Entscheidung) {
    const konto = v.konten.find((k) => k.nummer === nummer);
    const topf = v.konten.flatMap((k) => k.plan?.toepfe ?? []).find((t) => t.nummer === nummer);
    const bleibt = !neu.wahl || (neu.wahl === "neu" && (konto ?? topf)?.wahl === "neu");
    const weg = bleibt ? [] : (konto?.plan?.toepfe ?? (topf ? [topf] : []));
    entscheide(mitEntscheidung(ohneTopfstaende(entschieden, weg), nummer, neu));
  }
  function ordneZu(zeilen: number[], ziel: Topfziel | null) {
    const neu = new Map(entschieden.zeilen);
    for (const zeile of zeilen) {
      if (ziel) neu.set(zeile, ziel);
      else neu.delete(zeile);
    }
    entscheide({ ...entschieden, zeilen: neu });
  }
  return (
    <div className="kern-stack">
      <h3 className="kern-heading-small" id="vorschau">
        Vorschau
      </h3>
      <p className="kern-body">
        Noch ist nichts gespeichert. So ist es nach dem Einlesen.
        {v.konten.length > 1 && ` Die Datei enthält ${v.konten.length} Konten.`}
      </p>
      {nichts && v.konten.every((k) => k.weg !== "offen") && (
        <Meldung art="info">Alles aus dieser Datei ist schon eingelesen.</Meldung>
      )}
      <Uebergangen v={v} />
      <Luecken v={v} entschieden={entschieden} entscheide={entscheide} gesperrt={gesperrt} />
      {v.konten.map((k) => (
        <Kontovorschau
          key={k.nummer}
          k={k}
          vorschau={v}
          konten={konten}
          entscheidung={entschieden.orte.get(k.nummer)}
          entscheide={entscheideOrt}
          zugeordnet={entschieden.zeilen}
          ordneZu={ordneZu}
          topfstaende={entschieden.topfstaende}
          setTopfstaende={(topfstaende) => entscheide({ ...entschieden, topfstaende })}
          gesperrt={gesperrt}
        />
      ))}
      {v.gegenseiten.length > 0 && (
        <section className="kern-stack" aria-labelledby="gegenseiten">
          <h3 className="kern-heading-small" id="gegenseiten">
            {GEGENSEITEN_TITEL}
          </h3>
          <p className="kern-body">
            Hierhin geht Geld aus dieser Datei, oder von hier kommt es. Deine Antwort gilt mit dem
            Einlesen, auch für schon eingelesene Umsätze. Ohne Antwort ändert sich nichts.
          </p>
          <Gegenseitenliste
            vorschlaege={v.gegenseiten}
            konten={konten}
            vorschau={v}
            antworten={entschieden.gegenseiten}
            antworte={(kennung, antwort) => {
              entscheide({
                ...entschieden,
                gegenseiten: mitAntwort(entschieden.gegenseiten, kennung, antwort),
              });
              return Promise.resolve(null);
            }}
            gesperrt={gesperrt}
          />
        </section>
      )}
      <EigeneNamen
        namen={namen}
        gesperrt={gesperrt}
        setArbeitet={setNameLaeuft}
        geaendert={async () => {
          entscheide(entschieden);
          await ladeNamen();
        }}
      />
      <form className="kern-stack" onSubmit={absenden} aria-labelledby="vorschau" noValidate>
        {verbindet && <p className="kern-body">{verbindet}</p>}
        {v.eingeordnet > 0 && (
          <p className="kern-body">
            {umsatzzahl(v.eingeordnet)} {v.eingeordnet === 1 ? "gehört" : "gehören"} zu einem Konto,
            nach dem du schon gefragt wurdest, und {v.eingeordnet === 1 ? "wird" : "werden"} gleich
            Umschichtung.
          </p>
        )}
        {(storniert > 0 || entschieden.nochmal) && (
          <Haken
            id="v-nochmal"
            label="Auch Umsätze wieder einlesen, die du storniert hast"
            wert={entschieden.nochmal}
            setWert={(nochmal) => entscheide({ ...entschieden, nochmal })}
            gesperrt={gesperrt}
          />
        )}
        {entsteht && <p className="kern-body fm-fett">{entsteht}</p>}
        {arbeit && <Arbeitsstand text={arbeit} />}
        <Absenden laeuft={gesperrt}>Einlesen</Absenden>
        <div className="fm-aktionen">
          <Knopf onClick={abbrechen} gesperrt={gesperrt}>
            Andere Datei wählen
          </Knopf>
        </div>
      </form>
    </div>
  );
}
