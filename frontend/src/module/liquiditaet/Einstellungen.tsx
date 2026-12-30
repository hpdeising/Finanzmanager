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
} from "../../kern/geld";
import { Meldung } from "../../kern/Meldung";
import { UnklarerStand } from "./UnklarerStand";

type Einstellung = Schemas["EinstellungAusgabe"];
type Start = "konten" | "hand" | "ohne";

/** Der Schalter mit dieser Kennung steht auf `an`. */
const mit = (kennungen: string[], kennung: string, an: boolean) =>
  an ? [...kennungen, kennung] : kennungen.filter((k) => k !== kennung);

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
          geldbestaende: start === "konten" ? bestaende : [],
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
            {e.geldbestaende.map((b) =>
              // Ohne Wechselkurs lässt sich ein Konto nur noch abwählen (Fachkonzept Kap. 5.9).
              b.betrag === null && !bestaende.includes(b.kennung) ? (
                <p key={b.kennung} className="fm-klein fm-leise">
                  {b.bezeichnung}: nicht wählbar, weil ein Wechselkurs fehlt. Unter „Konten“ kannst
                  du einen eintragen.
                </p>
              ) : (
                <Fragment key={b.kennung}>
                  <Haken
                    id={`g-${b.kennung}`}
                    label={`${b.bezeichnung}, ${b.unklar ? "Stand unklar" : b.betrag === null ? "Wechselkurs fehlt" : `heute ${formatiereBetrag(b.betrag)}`}`}
                    wert={bestaende.includes(b.kennung)}
                    setWert={(x) => setBestaende(mit(bestaende, b.kennung, x))}
                  />
                  {b.unklar && b.betrag !== null && bestaende.includes(b.kennung) && (
                    <UnklarerStand namen={[b.bezeichnung]} betrag={b.betrag} />
                  )}
                </Fragment>
              ),
            )}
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
