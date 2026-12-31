// SPDX-License-Identifier: AGPL-3.0-or-later
// Stände von Töpfen (Fachkonzept Kap. 5.10, Nummern 8 und 9, E-78). Nennt die Bank bei Entnahmen
// keinen Topf, wird „Noch nicht zugeordnet“ negativ. Dann zeigt ein Topf ohne Angabe keinen Stand,
// ein Hinweis nennt den Grund, und die Person gibt an, wie viel in jedem Topf liegt. Haben schon alle
// eine Angabe, kann auch das Konto überzogen sein; der Hinweis nennt dann beides.
import { useState, type FormEvent, type ReactNode } from "react";

import { Absenden, Textfeld } from "../../kern/formular";
import {
  betragMitVorzeichen,
  betragZurEingabe,
  formatiereBetrag,
  offenerRest,
  ohneVorzeichen,
} from "../../kern/geld";
import { Meldung } from "../../kern/Meldung";
import { inWaehrung } from "../../kern/waehrungen";
import { NICHT_ZUGEORDNET, STAND_UNKLAR } from "./texte";

/** Den Töpfen fehlen Entnahmen. */
export const fehltEntnahme = (rest: string) => rest.startsWith("-");

export function Topfhinweis({
  toepfe,
  name = null,
  rest,
  waehrung,
  standBekannt,
  aenderbar = true,
  children,
}: {
  /** Offene Töpfe des Kontos; ohne einen gibt es keinen Hinweis. */
  toepfe: readonly { stand_unklar: boolean }[];
  /** Name des Kontos, wo er nicht darüber steht. */
  name?: string | null;
  /** „Noch nicht zugeordnet“ des Kontos; ohne Minus gibt es keinen Hinweis. */
  rest: string;
  waehrung: string;
  /** Der Kontostand der Bank ist angegeben. */
  standBekannt: boolean;
  aenderbar?: boolean;
  /** Was die Person tun kann: Stände angeben, nicht zugeordnete Umsätze ansehen. */
  children?: ReactNode;
}) {
  if (!fehltEntnahme(rest) || toepfe.length === 0) return null;
  const alleAngegeben = !toepfe.some((t) => t.stand_unklar);
  const betrag = formatiereBetrag(ohneVorzeichen(rest), waehrung);
  return (
    <>
      <Meldung art="info">
        {name !== null && `Töpfe in „${name}“: `}
        {standBekannt && alleAngegeben ? (
          <>
            Die Töpfe enthalten zusammen {betrag} mehr als das Konto. Entweder ist das Konto
            überzogen, oder seit {aenderbar ? "deiner Angabe" : "der Angabe ihrer Stände"} kamen
            Entnahmen dazu, bei denen die Bank keinen Topf nennt.
            {aenderbar && " Dann ordne sie einem Topf zu oder gib die Stände neu an."}
          </>
        ) : standBekannt ? (
          <>
            Die Bank nennt bei Entnahmen nicht, aus welchem Topf sie kamen. Entnahmen über
            mindestens {betrag} sind noch keinem Topf zugeordnet.
            {aenderbar && " Gib an, wie viel in jedem Topf liegt."}
          </>
        ) : (
          <>
            Die Umsätze der Töpfe ergeben zusammen {betrag} mehr als die des ganzen Kontos. Der
            Kontostand ist noch nicht angegeben.
            {aenderbar && " Gib ihn zuerst beim Konto an, dann, wie viel in jedem Topf liegt."}
          </>
        )}
      </Meldung>
      {aenderbar && standBekannt && children && <div className="fm-aktionen">{children}</div>}
    </>
  );
}

/** Stand eines Topfs rechts in seiner Zeile; bei einem unvollständigen nie ein Betrag. */
export const Topfbetrag = ({
  stand,
  unklar,
  waehrung,
}: {
  stand: string;
  unklar: boolean;
  waehrung: string;
}) =>
  unklar ? (
    <span>{STAND_UNKLAR}</span>
  ) : (
    <span className="fm-betrag">{formatiereBetrag(stand, waehrung)}</span>
  );

/** Was die Umsätze eines unvollständigen Topfs ergeben. */
export const Umsatzsumme = ({ stand, waehrung }: { stand: string; waehrung: string }) => (
  <p className="fm-klein fm-leise">
    Eingezahlt abzüglich zugeordneter Entnahmen:{" "}
    <span className="fm-betrag">{formatiereBetrag(stand, waehrung)}</span>
  </p>
);

export interface Topffeld {
  id: string;
  name: string;
  stand: string;
  unklar: boolean;
  /** Stand, sobald die Person ihre Angabe löscht; `null`, wenn es keine gibt. */
  ohneAngabe: string | null;
}

/** Neuer Stand je Topf; `null` löscht die Angabe. Töpfe, die sich nicht ändern, fehlen. */
export type Angaben = { topf: string; stand: string | null }[];

type Gelesen = "gleich" | "ungueltig" | { stand: string | null };

export function Standformular({
  id,
  felder,
  gesamt,
  waehrung,
  einleitung,
  knopf,
  ueberschrift = true,
  sende,
}: {
  id: string;
  felder: Topffeld[];
  /** Kontostand der Bank ohne Töpfe, die hier fehlen. */
  gesamt: string;
  waehrung: string;
  einleitung: ReactNode;
  knopf: string;
  /** `false`, wenn der Dialog schon so heißt. */
  ueberschrift?: boolean;
  /** Liefert den Fehler, falls es nicht geht. */
  sende: (neu: Angaben) => Promise<string | null>;
}) {
  const anfang = (f: Topffeld) => (f.unklar ? "" : betragZurEingabe(f.stand, waehrung));
  const [eingaben, setEingaben] = useState<Record<string, string>>({});
  const [fehler, setFehler] = useState<string | null>(null);
  const [laeuft, setLaeuft] = useState(false);
  const eingabe = (f: Topffeld) => eingaben[f.id] ?? anfang(f);

  function lies(f: Topffeld): Gelesen {
    const text = eingabe(f);
    if (text === anfang(f)) return "gleich"; // nicht angefasst
    if (text.trim() === "") return f.ohneAngabe === null ? "gleich" : { stand: null };
    const stand = betragMitVorzeichen(text);
    return stand === null ? "ungueltig" : { stand };
  }

  const gelesen = felder.map((f) => [f, lies(f)] as const);
  const danach = gelesen.map(([f, wert]) =>
    wert === "gleich" ? f.stand : wert === "ungueltig" ? "" : (wert.stand ?? f.ohneAngabe ?? f.stand),
  );
  const rest = offenerRest(gesamt, danach);
  const offen = gelesen.some(([f, wert]) => f.unklar && wert === "gleich");

  async function absenden(ereignis: FormEvent) {
    ereignis.preventDefault();
    const falsch = gelesen.find(([, wert]) => wert === "ungueltig");
    if (falsch) return setFehler(`Der Stand von „${falsch[0].name}“ ist ungültig.`);
    const neu = gelesen.flatMap(([f, wert]) =>
      typeof wert === "string" ? [] : [{ topf: f.id, stand: wert.stand }],
    );
    if (neu.length === 0) return setFehler("Gib mindestens einen Stand neu an.");
    setLaeuft(true);
    const abgelehnt = await sende(neu);
    setLaeuft(false);
    setFehler(abgelehnt);
  }

  return (
    <form className="kern-stack" onSubmit={(e) => void absenden(e)} aria-label="Stände angeben">
      {ueberschrift && <h3 className="fm-titel-klein">Stände angeben</h3>}
      <p className="kern-body">{einleitung}</p>
      {fehler && <Meldung art="danger">{fehler}</Meldung>}
      {felder.map((f) => (
        <Textfeld
          key={f.id}
          id={`${id}-${f.id}`}
          label={`${f.name} in ${inWaehrung(waehrung)}`}
          {...(f.unklar
            ? {
                hinweis: `Eingezahlt abzüglich zugeordneter Entnahmen: ${formatiereBetrag(f.stand, waehrung)}`,
              }
            : {})}
          betrag
          optional
          wert={eingabe(f)}
          setWert={(wert) => setEingaben((alt) => ({ ...alt, [f.id]: wert }))}
        />
      ))}
      <div className="fm-stapel-eng" role="status">
        <p className="fm-umsatz fm-fett">
          <span>Danach {NICHT_ZUGEORDNET.toLowerCase()}</span>
          <span className="fm-betrag">{rest === null ? "–" : formatiereBetrag(rest, waehrung)}</span>
        </p>
        {rest !== null && fehltEntnahme(rest) && (
          <p className="fm-klein">
            {offen
              ? "Töpfe ohne Angabe bleiben unklar."
              : "Das ist zusammen mehr, als auf dem Konto liegt."}
          </p>
        )}
      </div>
      <p className="fm-klein fm-leise">
        Ein leeres Feld ändert nichts. Löschst du einen angegebenen Stand, gilt wieder nur, was die
        Umsätze des Topfs ergeben.
      </p>
      <Absenden laeuft={laeuft}>{knopf}</Absenden>
    </form>
  );
}
