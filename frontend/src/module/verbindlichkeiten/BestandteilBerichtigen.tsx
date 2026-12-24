// SPDX-License-Identifier: AGPL-3.0-or-later
// Falsch erfassten Bestandteil berichtigen oder stornieren (Fachkonzept Kap. 4.1). Das Programm
// storniert die Buchung des Betrags und bucht neu; keine Buchung wird geändert.
import { useEffect, useState } from "react";

import { api, fehlertext, type Schemas } from "../../kern/api/client";
import { Dialogknopf } from "../../kern/Dialogknopf";
import { Absenden, Textfeld } from "../../kern/formular";
import { betragAusEingabe } from "../../kern/geld";
import { Meldung } from "../../kern/Meldung";
import { Rueckfrage } from "../../kern/Rueckfrage";

type Teil = Schemas["BestandteilAusgabe"];

/** Betrag der Schnittstelle als Eingabe: "1000.00" → "1000,00". */
const alsEingabe = (betrag: string) => betrag.replace(".", ",");

function Formular({
  akteId,
  teil,
  betrag: vorschlag = teil.betrag,
  fertig,
}: {
  akteId: string;
  teil: Teil;
  betrag?: string;
  fertig: () => void;
}) {
  const [betrag, setBetrag] = useState(alsEingabe(vorschlag));
  const [entstanden, setEntstanden] = useState(teil.entstanden_am ?? "");
  const [faellig, setFaellig] = useState(teil.faellig_am ?? "");
  const [fehler, setFehler] = useState<string | null>(null);
  const [laeuft, setLaeuft] = useState(false);

  async function absenden() {
    const text = betragAusEingabe(betrag);
    if (text === null) {
      setFehler("Der Betrag ist ungültig, etwa 1.234,56.");
      return;
    }
    setLaeuft(true);
    const { error } = await api.POST(
      "/api/verbindlichkeiten/akten/{akte_id}/bestandteile/berichtigung",
      {
        params: { path: { akte_id: akteId } },
        body: {
          kennung: teil.kennung,
          betrag: text,
          entstanden_am: entstanden || null,
          faellig_am: faellig || null,
          kenntnis_am: teil.kenntnis_am,
        },
      },
    );
    setLaeuft(false);
    if (error) setFehler(fehlertext(error));
    else fertig();
  }

  return (
    <form
      className="kern-stack"
      aria-label="Bestandteil berichtigen"
      onSubmit={(e) => {
        e.preventDefault();
        void absenden();
      }}
    >
      <p className="kern-body">
        Nur, wenn er falsch erfasst ist. Die bisherige Buchung wird storniert und neu gebucht; beide
        bleiben sichtbar. Neue Kosten und neue Zinsen legst du als eigenen Bestandteil an.
      </p>
      {fehler && <Meldung art="danger">{fehler}</Meldung>}
      <div className="fm-formular">
        <Textfeld id="bb-betrag" label="Betrag in Euro" betrag wert={betrag} setWert={setBetrag} />
        <Textfeld
          id="bb-entstanden"
          label="Entstanden am"
          type="date"
          optional
          wert={entstanden}
          setWert={setEntstanden}
        />
        <Textfeld
          id="bb-faellig"
          label="Fällig am"
          type="date"
          optional
          wert={faellig}
          setWert={setFaellig}
        />
        <Absenden laeuft={laeuft}>Berichtigen</Absenden>
      </div>
    </form>
  );
}

/** „Berichtigen“ und „Stornieren“ an einem Bestandteil der Akte. */
export function BestandteilAktionen({
  akteId,
  teil,
  fertig,
}: {
  akteId: string;
  teil: Teil;
  fertig: () => void;
}) {
  const [fehler, setFehler] = useState<string | null>(null);
  return (
    <div className="fm-stapel-eng">
      {fehler && <Meldung art="danger">{fehler}</Meldung>}
      <div className="fm-aktionen">
        <Dialogknopf klein text="Berichtigen" titel={`${teil.kennung} berichtigen`}>
          {(schliessen) => (
            <Formular
              akteId={akteId}
              teil={teil}
              fertig={() => {
                schliessen();
                setFehler(null);
                fertig();
              }}
            />
          )}
        </Dialogknopf>
        <Rueckfrage
          text="Stornieren"
          frage="Nur, wenn es diesen Bestandteil nie gab. Er zählt danach nicht mehr, auch nicht mit seinen Zinsen, und das lässt sich nicht zurücknehmen."
          ja="Ja, stornieren"
          tue={async () => {
            const { error } = await api.POST(
              "/api/verbindlichkeiten/akten/{akte_id}/bestandteile/storno",
              { params: { path: { akte_id: akteId } }, body: { kennung: teil.kennung } },
            );
            setFehler(error ? fehlertext(error) : null);
            if (!error) fertig();
          }}
        />
      </div>
    </div>
  );
}

function AusSchreiben({
  akteId,
  kennung,
  betrag,
  fertig,
}: {
  akteId: string;
  kennung: string;
  betrag: string;
  fertig: () => void;
}) {
  const [teil, setTeil] = useState<Teil | null>(null);
  const [fehler, setFehler] = useState<string | null>(null);
  useEffect(() => {
    void api
      .GET("/api/verbindlichkeiten/akten/{akte_id}", { params: { path: { akte_id: akteId } } })
      .then(({ data, error }) => {
        const gefunden = data?.bestandteile.find((t) => t.kennung === kennung);
        if (gefunden) setTeil(gefunden);
        else setFehler(error ? fehlertext(error) : "Diesen Bestandteil gibt es nicht mehr.");
      });
  }, [akteId, kennung]);
  if (fehler) return <Meldung art="danger">{fehler}</Meldung>;
  if (teil === null) return <p className="kern-body">Lädt …</p>;
  return <Formular akteId={akteId} teil={teil} betrag={betrag} fertig={fertig} />;
}

/** Knopf in der Prüfansicht: den Bestandteil mit dem Betrag aus dem Schreiben berichtigen. */
export function BerichtigenAusSchreiben(werte: {
  akteId: string;
  kennung: string;
  betrag: string;
  fertig: () => void;
}) {
  return (
    <div className="fm-aktionen">
      <Dialogknopf
        klein
        text={`${werte.kennung} berichtigen`}
        titel={`${werte.kennung} berichtigen`}
      >
        {(schliessen) => (
          <AusSchreiben
            {...werte}
            fertig={() => {
              schliessen();
              werte.fertig();
            }}
          />
        )}
      </Dialogknopf>
    </div>
  );
}
