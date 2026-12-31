// SPDX-License-Identifier: AGPL-3.0-or-later
// Womit die Vorschau rechnet: Startbestand, Puffer und Quellen (Fachkonzept E-69).
import { Fragment, useEffect, useState, type FormEvent } from "react";

import { api, fehlertext, type Schemas } from "../../kern/api/client";
import { heute } from "../../kern/datum";
import { Absenden, Auswahl, Haken, Textfeld } from "../../kern/formular";
import {
  betragAusEingabe,
  betragMitVorzeichen,
  betragZurEingabe,
  formatiereBetrag,
  istNull,
  offenerRest,
} from "../../kern/geld";
import { Meldung } from "../../kern/Meldung";
import { UnklarerStand } from "./UnklarerStand";

type Einstellung = Schemas["EinstellungAusgabe"];
type Bestand = Schemas["GeldbestandAusgabe"];
type Start = "konten" | "hand" | "ohne";

/** Der Schalter mit dieser Kennung steht auf `an`. */
const mit = (kennungen: string[], kennung: string, an: boolean) =>
  an ? [...kennungen, kennung] : kennungen.filter((k) => k !== kennung);

const standtext = (b: Bestand) =>
  b.unklar
    ? "Stand unklar"
    : b.betrag === null
      ? "Wechselkurs fehlt"
      : `heute ${formatiereBetrag(b.betrag)}`;

/** Alle Teile sind gewählt und ergeben zusammen das Konto; wie viel in jedem steckt, ist dann egal. */
const ganzInTeilen = (konto: Bestand, teile: Bestand[], gewaehlt: string[]) =>
  konto.betrag !== null &&
  teile.every((t) => gewaehlt.includes(t.kennung)) &&
  istNull(offenerRest(konto.betrag, teile.map((t) => t.betrag ?? "")) ?? "");

/** Ein Konto zum Anhaken, darunter eingerückt seine Teile. Mit dem Konto sind sie schon enthalten. */
function Konto({
  konto,
  teile,
  gewaehlt,
  setGewaehlt,
}: {
  konto: Bestand;
  teile: Bestand[];
  gewaehlt: string[];
  setGewaehlt: (kennungen: string[]) => void;
}) {
  const ganz = gewaehlt.includes(konto.kennung);
  const zeile = (b: Bestand, enthalten: boolean) => {
    const an = enthalten || gewaehlt.includes(b.kennung);
    // Ohne Wechselkurs lässt sich ein Konto nur noch abwählen (Fachkonzept Kap. 5.9).
    if (b.betrag === null && !an)
      return (
        <p className="fm-klein fm-leise">
          {b.bezeichnung}: nicht wählbar, weil ein Wechselkurs fehlt. Unter „Konten“ kannst du einen
          eintragen.
        </p>
      );
    return (
      <Haken
        id={`g-${b.kennung}`}
        label={`${b.bezeichnung}, ${standtext(b)}${enthalten ? ", im Konto enthalten" : ""}`}
        wert={an}
        gesperrt={enthalten}
        setWert={(x) => setGewaehlt(mit(gewaehlt, b.kennung, x))}
      />
    );
  };
  return (
    <>
      {zeile(konto, false)}
      {teile.length > 0 && (
        <div
          className="fm-unterkonten fm-stapel-eng"
          role="group"
          aria-label={`Teile von ${konto.bezeichnung}`}
        >
          {teile.map((t) => (
            <Fragment key={t.kennung}>
              {zeile(t, ganz)}
              {t.unklar &&
                t.betrag !== null &&
                !ganz &&
                gewaehlt.includes(t.kennung) &&
                !ganzInTeilen(konto, teile, gewaehlt) && (
                  <UnklarerStand namen={[t.bezeichnung]} betrag={t.betrag} />
                )}
            </Fragment>
          ))}
        </div>
      )}
    </>
  );
}

function Formular({ e, fertig }: { e: Einstellung; fertig: () => void }) {
  const gewaehlt = e.geldbestaende.filter((b) => b.gewaehlt).map((b) => b.kennung);
  const [start, setStart] = useState<Start>(
    e.startbestand !== null ? "hand" : gewaehlt.length > 0 ? "konten" : "ohne",
  );
  const [bestaende, setBestaende] = useState(gewaehlt);
  const [betrag, setBetrag] = useState(e.startbestand ? betragZurEingabe(e.startbestand) : "");
  const [am, setAm] = useState(e.startbestand_am ?? heute());
  const [puffer, setPuffer] = useState(betragZurEingabe(e.puffer));
  const [an, setAn] = useState(e.quellen.filter((q) => q.eingeschaltet).map((q) => q.kennung));
  const [fehler, setFehler] = useState<string | null>(null);

  async function absenden(ereignis: FormEvent) {
    ereignis.preventDefault();
    const pufferText = betragAusEingabe(puffer);
    const startbestand = start === "hand" ? betragMitVorzeichen(betrag) : null;
    if (pufferText === null) setFehler("Der Puffer ist ungültig, etwa 200,00.");
    else if (start === "hand" && startbestand === null)
      setFehler("Der Startbestand ist ungültig, etwa 1.250,00.");
    else if (start === "konten" && bestaende.length === 0) setFehler("Wähle mindestens ein Konto.");
    else {
      const { error } = await api.PUT("/api/liquiditaet/einstellung", {
        body: {
          puffer: pufferText,
          startbestand,
          startbestand_am: start === "hand" ? am : null,
          // Teile eines gewählten Kontos zählen mit ihm.
          geldbestaende:
            start === "konten"
              ? e.geldbestaende
                  .filter((b) => bestaende.includes(b.kennung) && !bestaende.includes(b.teil_von ?? ""))
                  .map((b) => b.kennung)
              : [],
          quellen_ein: an,
          quellen_aus: e.quellen.map((q) => q.kennung).filter((k) => !an.includes(k)),
        },
      });
      if (error) setFehler(fehlertext(error));
      else fertig();
    }
  }
  return (
    <form className="kern-stack" onSubmit={(x) => void absenden(x)} aria-label="Grundlagen">
      {fehler && <Meldung art="danger">{fehler}</Meldung>}
      <Auswahl
        id="g-start"
        label="Startbestand"
        werte={[
          ...(e.geldbestaende.length > 0 ? [["konten", "aus meinen Konten"] as const] : []),
          ["hand", "von Hand"] as const,
          ["ohne", "keiner, ab 0 € rechnen"] as const,
        ]}
        wert={start}
        setWert={setStart}
      />
      {start === "konten" && (
        <fieldset className="kern-fieldset">
          <legend className="kern-label">Konten</legend>
          <div className="kern-fieldset__body">
            {e.geldbestaende
              .filter((b) => b.teil_von === null)
              .map((b) => (
                <Konto
                  key={b.kennung}
                  konto={b}
                  teile={e.geldbestaende.filter((t) => t.teil_von === b.kennung)}
                  gewaehlt={bestaende}
                  setGewaehlt={setBestaende}
                />
              ))}
          </div>
        </fieldset>
      )}
      {start === "hand" && (
        <>
          <Textfeld
            id="g-betrag"
            label="Betrag in Euro"
            hinweis="Mit Minus davor, wenn das Konto überzogen ist."
            betrag
            wert={betrag}
            setWert={setBetrag}
          />
          <Textfeld
            id="g-am"
            label="Stand vom"
            hinweis="Die Vorschau rechnet ab heute mit diesem Betrag, auch wenn der Tag früher liegt."
            type="date"
            bisHeute
            wert={am}
            setWert={setAm}
          />
        </>
      )}
      <Textfeld
        id="g-puffer"
        label="Puffer in Euro"
        hinweis="So viel soll immer übrig bleiben. 0, wenn du keinen willst."
        betrag
        wert={puffer}
        setWert={setPuffer}
      />
      {e.quellen.length > 0 && (
        <fieldset className="kern-fieldset">
          <legend className="kern-label">Außerdem einrechnen</legend>
          <div className="kern-fieldset__body">
            {e.quellen.map((q) => (
              <Haken
                key={q.kennung}
                id={`g-${q.kennung}`}
                label={q.name}
                wert={an.includes(q.kennung)}
                setWert={(x) => setAn(mit(an, q.kennung, x))}
              />
            ))}
          </div>
        </fieldset>
      )}
      <Absenden>Speichern</Absenden>
    </form>
  );
}

export function Einstellungen({ fertig }: { fertig: () => void }) {
  const [e, setE] = useState<Einstellung | null>(null);
  const [fehler, setFehler] = useState<string | null>(null);
  useEffect(() => {
    void api.GET("/api/liquiditaet/einstellung").then(({ data, error }) => {
      if (data) setE(data);
      else setFehler(fehlertext(error));
    });
  }, []);
  if (fehler) return <Meldung art="danger">{fehler}</Meldung>;
  return e ? <Formular e={e} fertig={fertig} /> : <p className="kern-body">Lädt …</p>;
}
